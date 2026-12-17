import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .forms import AccountSetPasswordForm, CodeForm, EmailForm, LoginForm, RegisterForm
from .models import EmailChallenge, User
from .services import issue_challenge, request_ip, reserve_attempt, safe_next, verify_challenge, verify_totp

EMAIL_SENT = "Если на этот адрес зарегистрирован аккаунт, мы отправили код восстановления."
PASSWORD_BACKEND = "django.contrib.auth.backends.ModelBackend"
SESSION_LOGIN = "pending_account_login"
DUMMY_PASSWORD = make_password(secrets.token_urlsafe(32))


def auth_page(request, *, title, mode, form=None, **context):
    if form:
        form.label_suffix = ""
    return render(request, "pages/accounts/auth.html", {
        "title": title, "form": form, "mode": mode,
        "google_enabled": bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
        **context,
    })


def finish_login(request, user, remember=False, next_url=""):
    auth_login(request, user, backend=PASSWORD_BACKEND)
    request.session.set_expiry(None if remember else 0)
    return redirect(next_url or "accounts:dashboard")


def begin_login(request, user, remember, next_url):
    if user.profile.totp_secret:
        request.session.cycle_key()
        request.session[SESSION_LOGIN] = {
            "user_id": user.pk,
            "started": timezone.now().timestamp(),
            "remember": remember,
            "next_url": next_url,
        }
        return redirect("accounts:login_otp")
    return finish_login(request, user, remember, next_url)


@require_http_methods(["GET", "HEAD", "POST"])
def login_view(request):
    next_url = safe_next(request, request.POST.get("next") or request.GET.get("next"))
    if request.user.is_authenticated:
        return redirect(next_url or "accounts:dashboard")
    form = LoginForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        identifier = form.cleaned_data["identifier"].lower()
        ip = request_ip(request)
        if not reserve_attempt("login-ip", ip, limit=30, minutes=15) or not reserve_attempt(
            "login-identifier", identifier, limit=6, minutes=15
        ):
            form.add_error(None, "Слишком много попыток. Повторите через 15 минут.")
        else:
            if "@" in identifier:
                user = User.objects.filter(email__iexact=identifier).first()
            elif identifier.startswith("+"):
                user = User.objects.filter(phone=identifier).first()
            else:
                user = User.matching_username(identifier).first()
            password = form.cleaned_data["password"]
            valid = user.check_password(password) if user else check_password(password, DUMMY_PASSWORD)
            if valid and user:
                if user.is_active:
                    return begin_login(request, user, form.cleaned_data["remember"], next_url)
                if not user.email_verified_at and EmailChallenge.objects.filter(
                    user=user, purpose=EmailChallenge.Purpose.REGISTER
                ).exists() and reserve_attempt("register-email", user.pk, limit=3, minutes=15):
                    saved_challenge = EmailChallenge.objects.filter(
                        user=user, purpose=EmailChallenge.Purpose.REGISTER
                    ).order_by("-created_at").first()
                    if saved_challenge and timezone.now() - saved_challenge.created_at >= timedelta(seconds=45):
                        issue_challenge(request, EmailChallenge.Purpose.REGISTER, user, user.email)
                    elif saved_challenge:
                        request.session["email_code_register"] = str(saved_challenge.pk)
                        request.session["email_sent_register"] = saved_challenge.created_at.timestamp()
                    return redirect("accounts:verify_email")
            form.add_error(None, "Проверьте логин и пароль.")
    return auth_page(request, title="Добро пожаловать", form=form, mode="login", next_url=next_url,
                     subtitle="Войдите в свой аккаунт для доступа к избранному и истории")

#пасхалка ;)
@require_http_methods(["GET", "HEAD", "POST"])
def login_otp(request):
    pending = request.session.get(SESSION_LOGIN)
    now = timezone.now().timestamp()
    if not pending or now - pending["started"] > 300:
        request.session.pop(SESSION_LOGIN, None)
        return redirect("accounts:login")
    user = User.objects.filter(pk=pending["user_id"], is_active=True).first()
    if not user:
        request.session.pop(SESSION_LOGIN, None)
        return redirect("accounts:login")
    form = CodeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        if reserve_attempt("login-otp", user.pk, limit=6, minutes=5) and verify_totp(user, form.cleaned_data["code"]):
            request.session.pop(SESSION_LOGIN, None)
            return finish_login(request, user, pending["remember"], safe_next(request, pending["next_url"]))
        form.add_error("code", "Код недействителен или уже использован.")
    return auth_page(request, title="Двухфакторная защита", form=form, mode="code",
                     subtitle="Введите код из приложения-аутентификатора")


@require_POST
def logout_view(request):
    auth_logout(request)
    return redirect("core:home")


@require_http_methods(["GET", "HEAD", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    form = RegisterForm(request.POST if request.method == "POST" else None)
    challenge_id = request.session.get("email_code_register")
    if form.is_valid():
        if not reserve_attempt("register", request_ip(request), limit=6, minutes=15):
            form.add_error(None, "Повторите попытку через 15 минут.")
        else:
            try:
                with transaction.atomic():
                    user = form.save(commit=False)
                    user.is_active = False
                    user.save()
                    issue_challenge(request, EmailChallenge.Purpose.REGISTER, user, user.email)
            except IntegrityError:
                form.add_error(None, "Имя пользователя или адрес уже используются.")
            else:
                return redirect("accounts:verify_email")
    return auth_page(request, title="Создать аккаунт", subtitle="Заполните данные для мгновенной регистрации",
                     form=form, mode="register", has_pending_registration=bool(challenge_id))


def anonymous_code_context(request, purpose, challenge, form, **context):
    recover = purpose == EmailChallenge.Purpose.RESET
    sent_at = request.session.get(f"email_sent_{purpose}", 0)
    delay = max(0, math.ceil(sent_at + 45 - timezone.now().timestamp()))
    return auth_page(
        request, title="Код восстановления" if recover else "Подтвердите почту", form=form, mode="code",
        recipient=challenge.recipient if challenge else request.session.get("recovery_email", ""),
        allow_resend=True, back_url="accounts:password_reset" if recover else "accounts:register",
        recover=recover, resend_after=delay,
        subtitle=(
            "Введите шестизначный код из письма, чтобы восстановить доступ к аккаунту."
            if recover else "Мы отправили 6-значный код подтверждения на ваш адрес электронной почты:"
        ), **context,
    )


def resend_if_allowed(request, purpose, challenge):
    last_sent = request.session.get(f"email_sent_{purpose}", 0)
    if timezone.now().timestamp() - last_sent < 45:
        messages.info(request, "Повторная отправка доступна через 45 секунд после последнего запроса.")
    elif not reserve_attempt("email-resend", request_ip(request), limit=8, minutes=15):
        messages.error(request, "Лимит отправки исчерпан. Повторите через 15 минут.")
    elif challenge and not challenge.verified_at:
        issue_challenge(request, purpose, challenge.user, challenge.recipient)
        messages.success(request, "Код запрошен повторно.")
    else:
        request.session[f"email_sent_{purpose}"] = timezone.now().timestamp()
        messages.info(request, EMAIL_SENT)


@require_http_methods(["GET", "HEAD", "POST"])
def verify_email(request):
    purpose = EmailChallenge.Purpose.REGISTER
    challenge = EmailChallenge.objects.select_related("user").filter(
        pk=request.session.get("email_code_register"), purpose=purpose
    ).first()
    if not challenge:
        return redirect("accounts:register")
    if request.method == "POST" and "resend" in request.POST:
        resend_if_allowed(request, purpose, challenge)
        return redirect("accounts:verify_email")
    form = CodeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        def activate(pending):
            changed = User.objects.filter(
                pk=pending.user_id, email__iexact=pending.recipient,
                is_active=False, email_verified_at__isnull=True,
            ).update(
                is_active=True, email_verified_at=timezone.now()
            )
            if not changed:
                raise ValidationError("Запрос подтверждения устарел.")

        try:
            verified = verify_challenge(request, purpose, form.cleaned_data["code"], apply=activate)
        except ValidationError:
            request.session.pop("email_code_register", None)
            messages.info(request, "Запрос подтверждения устарел. Войдите в аккаунт.")
            return redirect("accounts:login")
        if verified:
            request.session.pop("email_code_register", None)
            challenge.user.refresh_from_db()
            if challenge.user.is_active:
                return begin_login(request, challenge.user, False, "accounts:registered")
            return redirect("accounts:login")
        form.add_error("code", "Код недействителен. Проверьте цифры или запросите новый код.")
    return anonymous_code_context(request, purpose, challenge, form)


@require_http_methods(["GET", "HEAD", "POST"])
def registered(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    return auth_page(
        request, title="Аккаунт успешно создан!", mode="registered",
        subtitle="Добро пожаловать в сообщество T.Anime! Ваш профиль активирован, теперь вам доступны "
                 "просмотр в высоком качестве, списки избранного и участие в мини-играх.",
    )


@require_http_methods(["GET", "HEAD", "POST"])
def password_reset(request):
    form = EmailForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        email = form.cleaned_data["email"].lower()
        if not reserve_attempt("email-reset-ip", request_ip(request), limit=10, minutes=15):
            form.add_error(None, "Лимит отправки исчерпан. Повторите через 15 минут.")
        else:
            allowed = reserve_attempt("email-reset-address", email, limit=4, minutes=15)
            old_id = request.session.pop("email_code_reset", None)
            if old_id:
                EmailChallenge.objects.filter(pk=old_id, purpose=EmailChallenge.Purpose.RESET).delete()
            request.session["recovery_email"] = email
            request.session["email_sent_reset"] = timezone.now().timestamp()
            user = User.objects.filter(email__iexact=email, is_active=True, email_verified_at__isnull=False).first()
            if allowed and user:
                issue_challenge(request, EmailChallenge.Purpose.RESET, user, user.email)
            return redirect("accounts:password_reset_code")
    return auth_page(request, title="Забыли пароль?", form=form, mode="reset",
                     subtitle="Укажите Email, привязанный к вашему аккаунту T.Anime. Мы отправим "
                              "одноразовый шестизначный код для восстановления доступа.")


@require_http_methods(["GET", "HEAD", "POST"])
def password_reset_code(request):
    purpose = EmailChallenge.Purpose.RESET
    if not request.session.get("recovery_email"):
        return redirect("accounts:password_reset")
    challenge = EmailChallenge.objects.select_related("user").filter(
        pk=request.session.get("email_code_reset"), purpose=purpose
    ).first()
    if request.method == "POST" and "resend" in request.POST:
        resend_if_allowed(request, purpose, challenge)
        return redirect("accounts:password_reset_code")
    form = CodeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        if verify_challenge(request, purpose, form.cleaned_data["code"]):
            request.session.cycle_key()
            return redirect("accounts:password_reset_new")
        form.add_error("code", "Код недействителен. Проверьте цифры или запросите новый код.")
    return anonymous_code_context(request, purpose, challenge, form)


@require_http_methods(["GET", "HEAD", "POST"])
def password_reset_new(request):
    now = timezone.now()
    challenge_query = EmailChallenge.objects.filter(
        pk=request.session.get("email_code_reset"), purpose=EmailChallenge.Purpose.RESET,
        verified_at__gte=now - timedelta(minutes=10), user__is_active=True,
    ).select_related("user")
    challenge = challenge_query.first()
    if not challenge:
        return redirect("accounts:password_reset")
    form = AccountSetPasswordForm(challenge.user, request.POST if request.method == "POST" else None)
    if form.is_valid():
        with transaction.atomic():
            locked = challenge_query.select_for_update().first()
            if not locked or locked.user.email.casefold() != locked.recipient.casefold():
                return redirect("accounts:password_reset")
            user = form.save(commit=False)
            user.password_changed_at = now
            user.save(update_fields=["password", "password_changed_at"])
            locked.delete()
        request.session.pop("email_code_reset", None)
        request.session.pop("recovery_email", None)
        messages.success(request, "Пароль сохранён. Войдите снова.")
        return redirect("accounts:login")
    return auth_page(request, title="Новый пароль", form=form, mode="new-password",
                     subtitle="Используйте не менее 8 символов. После сохранения войдите в аккаунт с новым паролем.")
