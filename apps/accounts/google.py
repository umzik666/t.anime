import base64
import hashlib
import json
import secrets
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_GET, require_POST

from .auth_views import begin_login
from .models import User
from .services import safe_next


def callback_url(request):
    return request.build_absolute_uri(reverse("accounts:google_callback"))


@require_POST
def google_start(request):
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise Http404
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    request.session.cycle_key()
    request.session["google_oauth"] = {
        "verifier": verifier, "state": state, "started": timezone.now().timestamp(),
        "next_url": safe_next(request, request.POST.get("next")),
        "signup": request.POST.get("signup") == "1",
    }
    query = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID, "redirect_uri": callback_url(request),
        "response_type": "code", "scope": "openid email profile", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{query}")


def fetch_json(req):
    with urlopen(req, timeout=8) as response:
        return json.loads(response.read(65536))


def google_identity(request, code, verifier):
    token = fetch_json(Request(
        "https://oauth2.googleapis.com/token",
        data=urlencode({
            "code": code, "client_id": settings.GOOGLE_CLIENT_ID, "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": callback_url(request), "code_verifier": verifier, "grant_type": "authorization_code",
        }).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    ))
    data = fetch_json(Request("https://openidconnect.googleapis.com/v1/userinfo", headers={
        "Authorization": f"Bearer {token['access_token']}",
    }))
    subject = str(data["sub"])
    email = str(data["email"]).lower()
    validate_email(email)
    if not subject or len(subject) > 255 or data.get("email_verified") is not True or len(email) > 254:
        raise ValueError("Missing verified Google identity")
    return subject, email, str(data.get("name") or "")[:80]


@require_GET
def google_callback(request):
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise Http404
    pending = request.session.pop("google_oauth", None)
    code = request.GET.get("code", "")
    received_state = request.GET.get("state", "")
    if (
        request.user.is_authenticated or not pending or not code or len(code) > 4096
        or timezone.now().timestamp() - pending["started"] > 600
        or not constant_time_compare(pending["state"], received_state)
    ):
        messages.error(request, "Вход через Google не завершён. Попробуйте снова.")
        return redirect("accounts:login")
    try:
        subject, email, name = google_identity(request, code, pending["verifier"])
    except (URLError, OSError, ValueError, KeyError, TypeError, ValidationError):
        messages.error(request, "Не удалось подтвердить данные Google.")
        return redirect("accounts:login")
    user = User.objects.filter(google_subject=subject, is_active=True).first()
    if user:
        return begin_login(request, user, False, safe_next(request, pending["next_url"]))
    if not pending["signup"]:
        messages.info(request, "Для нового аккаунта выберите «Регистрация через Google».")
        return redirect("accounts:register")
    if User.objects.filter(email__iexact=email).exists():
        messages.error(request, "Адрес уже принадлежит существующему аккаунту. Войдите с его паролем.")
        return redirect("accounts:login")
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=f"google_{secrets.token_hex(8)}", email=email,
                google_subject=subject, email_verified_at=timezone.now(),
            )
            user.profile.display_name = name
            user.profile.save(update_fields=["display_name"])
    except IntegrityError:
        messages.error(request, "Аккаунт создан в другом сеансе. Повторите вход.")
        return redirect("accounts:login")
    return begin_login(request, user, False, "accounts:registered")
