import ipaddress
import secrets
from datetime import timedelta

import pyotp
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.http import url_has_allowed_host_and_scheme

from .models import EmailChallenge, LoginThrottle, Profile


def request_ip(request):
    addr = request.META.get("REMOTE_ADDR")
    try:
        return str(ipaddress.ip_address(addr))
    except ValueError:
        return None


def safe_next(request, target):
    if target and url_has_allowed_host_and_scheme(
        target, {request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return ""


def reserve_attempt(scope, identifier, *, limit, minutes):
    key = salted_hmac("accounts-throttle", f"{scope}:{identifier}", algorithm="sha256").hexdigest()
    now = timezone.now()
    with transaction.atomic():
        row, _ = LoginThrottle.objects.select_for_update().get_or_create(
            key=key, defaults={"window_started": now}
        )
        if now - row.window_started >= timedelta(minutes=minutes):
            row.attempts = 0
            row.window_started = now
        if row.attempts >= limit:
            return False
        row.attempts += 1
        row.save(update_fields=["attempts", "window_started"])
        return True


def code_hash(challenge, code):
    return salted_hmac(
        "accounts-email-code", f"{challenge.pk}:{challenge.purpose}:{code}", algorithm="sha256"
    ).hexdigest()


def issue_challenge(request, purpose, user, recipient):
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = timezone.now()
    challenge = EmailChallenge(
        user=user,
        recipient=recipient,
        purpose=purpose,
        created_at=now,
        expires_at=now + timedelta(minutes=10),
    )
    challenge.code_hash = code_hash(challenge, code)
    with transaction.atomic():
        challenge.save()
        send_mail(
            f"T.Anime — {challenge.get_purpose_display().lower()}",
            f"Ваш код T.Anime: {code}. Он действует 10 минут. Никому не сообщайте этот код.",
            None,
            [recipient],
        )
        old_id = request.session.get(f"email_code_{purpose}")
        if old_id:
            EmailChallenge.objects.filter(pk=old_id, purpose=purpose).delete()
    request.session[f"email_code_{purpose}"] = str(challenge.pk)
    request.session[f"email_sent_{purpose}"] = now.timestamp()


def verify_challenge(request, purpose, code, *, user=None, apply=None):
    challenge_id = request.session.get(f"email_code_{purpose}")
    if not challenge_id:
        return False
    with transaction.atomic():
        query = EmailChallenge.objects.select_for_update().filter(pk=challenge_id, purpose=purpose)
        if user is not None:
            query = query.filter(user=user)
        challenge = query.first()
        if not challenge or challenge.verified_at or challenge.attempts >= 5 or challenge.expires_at <= timezone.now():
            return False
        challenge.attempts += 1
        if not constant_time_compare(challenge.code_hash, code_hash(challenge, code)):
            challenge.save(update_fields=["attempts"])
            return False
        challenge.verified_at = timezone.now()
        challenge.save(update_fields=["attempts", "verified_at"])
        if apply:
            apply(challenge)
    return True


def verify_totp(user, code, *, setup_secret=None):
    if not code or len(code) != 6 or not code.isascii() or not code.isdecimal():
        return False
    with transaction.atomic():
        profile = Profile.objects.select_for_update().get(user=user)
        secret = setup_secret or profile.totp_secret
        if not secret or setup_secret and profile.totp_secret:
            return False
        totp = pyotp.TOTP(secret)
        current = int(timezone.now().timestamp() // totp.interval)
        for counter in (current, current - 1, current + 1):
            if counter <= profile.totp_last_counter:
                continue
            if constant_time_compare(totp.generate_otp(counter), code):
                profile.totp_last_counter = counter
                if setup_secret:
                    profile.totp_secret = setup_secret
                profile.save(update_fields=["totp_last_counter", "totp_secret"])
                return True
    return False
