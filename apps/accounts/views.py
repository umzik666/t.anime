import base64
import csv
import io
from datetime import timedelta

import pyotp
import qrcode
from django.contrib import messages
from django.contrib.auth import logout as auth_logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.anime.models import Anime, Favorite
from apps.core.query import contains_text
from apps.player.models import WatchProgress
from apps.reviews.models import ReviewLike
from apps.subscriptions.models import DemoPaymentMethod, Subscription

from .forms import (
    AccountPasswordChangeForm, ChangeEmailForm, CodeForm, ConfirmPasswordForm, PrivacySettingsForm, ProfileForm,
    SettingsForm,
)
from .models import EmailChallenge, LoginHistory, Profile, User, UserSession
from .services import issue_challenge, request_ip, reserve_attempt, verify_challenge, verify_totp


def account_page(request, template, *, title, nav, **context):
    filters = request.GET.copy()
    filters.pop("page", None)
    return render(request, f"pages/accounts/{template}.html", {
        "title": title, "account_nav": nav, "pagination_query": filters.urlencode(), **context,
    })


def progress_query(user):
    return WatchProgress.objects.filter(user=user).select_related("episode__season__anime")


def stats_for(user, progress):
    completed = progress.filter(completed=True)
    return {
        "completed_anime": completed.values("episode__season__anime_id").distinct().count(),
        "completed_episodes": completed.count(),
        "favorites": Favorite.objects.filter(user=user).count(),
        "reviews": user.reviews.count(),
    }


@login_required
@require_GET
def dashboard(request):
    progress = progress_query(request.user)
    subscription = Subscription.objects.filter(
        user=request.user, ends_at__gt=timezone.now()
    ).select_related("plan").first()
    payment_method = DemoPaymentMethod.objects.filter(user=request.user, primary=True).first() if subscription else None
    latest_review = request.user.reviews.select_related("anime").first()
    review_likes = latest_review.likes.filter(value=ReviewLike.Value.LIKE).count() if latest_review else 0
    return account_page(request, "dashboard", title="Обзор", nav="dashboard", stats=stats_for(request.user, progress),
                        recent=progress.filter(completed=False).order_by("-updated_at").first(),
                        history_items=progress.order_by("-updated_at")[:4], latest_review=latest_review,
                        review_likes=review_likes, subscription=subscription, payment_method=payment_method)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def profile(request):
    own_profile = request.user.profile
    existing_avatar = own_profile.avatar.name
    form = ProfileForm(
        request.user, request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None, instance=own_profile,
    )
    if form.is_valid():
        try:
            with transaction.atomic():
                updated_profile = form.save()
                User.objects.filter(pk=request.user.pk).update(
                    phone=form.cleaned_data["phone"], username=form.cleaned_data["username"],
                )
                if existing_avatar and existing_avatar != updated_profile.avatar.name:
                    transaction.on_commit(lambda: updated_profile.avatar.storage.delete(existing_avatar))
        except IntegrityError:
            form.add_error(None, "Это имя пользователя или телефон уже используются.")
            if own_profile.avatar.name and own_profile.avatar.name != existing_avatar:
                own_profile.avatar.storage.delete(own_profile.avatar.name)
                own_profile.avatar.name = existing_avatar
        else:
            messages.success(request, "Изменения сохранены.")
            return redirect("accounts:profile")
    return account_page(request, "profile", title="Редактирование профиля", nav="profile", form=form)


@login_required
@require_POST
def remove_avatar(request):
    with transaction.atomic():
        own_profile = Profile.objects.select_for_update().get(user=request.user)
        avatar_name = own_profile.avatar.name
        own_profile.avatar = ""
        own_profile.save(update_fields=["avatar"])
        if avatar_name:
            storage = own_profile.avatar.storage
            transaction.on_commit(lambda: storage.delete(avatar_name))
    return redirect("accounts:profile")


@require_GET
def public_profile(request, username):
    owner = get_object_or_404(User.matching_username(username).select_related("profile", "preferences"), is_active=True)
    is_owner = request.user.pk == owner.pk
    if not owner.profile.public and not is_owner:
        return render(request, "pages/accounts/private.html", status=404)
    preferences = owner.preferences
    lists = owner.anime_lists.filter(is_public=True)
    favorites = owner.favorites.select_related("anime").prefetch_related("anime__genres")
    reviews = owner.reviews.select_related("anime")
    if not preferences.show_favorites:
        favorites = favorites.none()
    if not preferences.show_reviews:
        reviews = reviews.none()
    tabs = {"lists": ("Публичные списки", lists.order_by("-updated_at"))}
    if preferences.show_favorites:
        tabs["favorites"] = ("Избранное аниме", favorites.order_by("-created_at"))
    if preferences.show_reviews:
        tabs["reviews"] = ("Рецензии и отзывы", reviews.order_by("-created_at"))
    if request.GET.get("sort") == "title":
        tabs["lists"] = ("Публичные списки", lists.order_by("name"))
        if preferences.show_favorites:
            tabs["favorites"] = ("Избранное аниме", favorites.order_by("anime__title"))
        if preferences.show_reviews:
            tabs["reviews"] = ("Рецензии и отзывы", reviews.order_by("anime__title"))
    tab = request.GET.get("tab")
    if tab not in tabs:
        tab = "lists"
    paginator = Paginator(tabs[tab][1], 6)
    counts = {key: query.count() for key, (_, query) in tabs.items() if key != tab}
    counts[tab] = paginator.count
    now = timezone.now()
    online = owner.profile.show_online and owner.tracked_sessions.filter(
        last_seen_at__gte=now - timedelta(minutes=5), session__expire_date__gt=now,
    ).exists()
    public_history = progress_query(owner)[:4] if preferences.show_watch_history else None
    return account_page(request, "public", title=owner.profile.name, nav="profile", owner=owner, is_owner=is_owner,
                        online=online, public_history=public_history, tab=tab,
                        counts=counts,
                        tabs=[{"key": key, "label": label, "count": counts[key]}
                              for key, (label, _) in tabs.items()],
                        page_obj=paginator.get_page(request.GET.get("page")),
                        reviews=reviews.order_by("-created_at")[:2])


@login_required
@require_GET
def favorites(request):
    favorites_qs = Favorite.objects.filter(user=request.user).select_related("anime").prefetch_related("anime__genres")
    q = request.GET.get("q", "").strip()[:100]
    kind = request.GET.get("type", "")
    sort = request.GET.get("sort", "recent")
    order = {"recent": ["-created_at"], "title": ["anime__title"], "rating": ["-anime__rating", "-created_at"]}
    if q:
        favorites_qs = favorites_qs.filter(contains_text(q, "anime__title"))
    if kind in Anime.Kind.values:
        favorites_qs = favorites_qs.filter(anime__kind=kind)
    page = Paginator(favorites_qs.order_by(*order.get(sort, order["recent"])), 12).get_page(request.GET.get("page"))
    return account_page(request, "favorites", title="Избранное", nav="favorites", page_obj=page, q=q, sort=sort,
                        kind=kind, types=Anime.Kind.choices)


@login_required
@require_GET
def export_favorites(request):
    response = HttpResponse("\ufeff", content_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="tanime-favorites.csv"',
    })
    writer = csv.writer(response)
    writer.writerow(["Название", "Год", "Тип", "Рейтинг"])
    for favorite in request.user.favorites.select_related("anime").iterator():
        anime = favorite.anime
        title = anime.title
        if title.lstrip().startswith(("=", "+", "-", "@")):
            title = "'" + title
        writer.writerow([title, anime.year, anime.get_kind_display(), anime.rating])
    return response


@login_required
@require_GET
def history(request, mode="history"):
    all_progress = progress_query(request.user)
    progress = all_progress
    q = request.GET.get("q", "").strip()[:100]
    period = request.GET.get("period", "")
    state = request.GET.get("state", "")
    if mode == "continue":
        progress = progress.filter(completed=False, position__gt=0)
    elif state in {"done", "active"}:
        progress = progress.filter(completed=state == "done")
    if q:
        progress = progress.filter(contains_text(q, "episode__title", "episode__season__anime__title"))
    if period in {"7", "30", "90"}:
        progress = progress.filter(updated_at__gte=timezone.now() - timedelta(days=int(period)))
    page = Paginator(progress.order_by("-updated_at"), 12).get_page(request.GET.get("page"))
    summary = {
        "count": all_progress.count(),
        "completed": all_progress.filter(completed=True).count(),
        "active": all_progress.filter(completed=False).count(),
        "minutes": int((all_progress.aggregate(seconds=Sum("position"))["seconds"] or 0) // 60),
    }
    return account_page(request, "history", title="Продолжить просмотр" if mode == "continue" else "История просмотров",
                        nav=mode, page_obj=page, q=q, period=period, state=state, summary=summary)


@login_required
@require_POST
def remove_history(request, pk=None):
    progress = WatchProgress.objects.filter(user=request.user)
    if pk is not None:
        progress = progress.filter(pk=pk)
    progress.delete()
    return redirect("accounts:history")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def settings(request):
    data = request.POST if request.method == "POST" else None
    form = SettingsForm(data, instance=request.user.preferences)
    privacy_form = PrivacySettingsForm(data, instance=request.user.profile)
    if form.is_valid() and privacy_form.is_valid():
        with transaction.atomic():
            form.save()
            privacy_form.save()
        messages.success(request, "Настройки успешно сохранены.")
        return redirect("accounts:settings")
    return account_page(request, "settings", title="Настройки", nav="settings", form=form, privacy_form=privacy_form)


def render_security(request, title="Безопасность", **extra):
    return account_page(request, "security", title=title, nav="security",
                        sessions=request.user.tracked_sessions.filter(session__expire_date__gt=timezone.now())[:20],
                        logins=LoginHistory.objects.filter(user=request.user)[:20], **extra)


@login_required
@require_GET
def security(request, devices=False):
    return render_security(request, devices=devices)


@login_required
@require_POST
def revoke_session(request, pk=None):
    others = UserSession.objects.filter(user=request.user).exclude(session_id=request.session.session_key)
    if pk is not None:
        others = others.filter(pk=pk)
    Session.objects.filter(pk__in=others.values("session_id")).delete()
    messages.success(request, "Выбранные сеансы завершены.")
    return redirect("accounts:devices")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def password_change(request):
    form = AccountPasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and not reserve_attempt("password-change", request.user.pk, limit=6, minutes=15):
        form = AccountPasswordChangeForm(request.user)
        messages.error(request, "Слишком много попыток. Повторите через 15 минут.")
    elif form.is_valid():
        current_user = form.save(commit=False)
        current_user.password_changed_at = timezone.now()
        current_user.save(update_fields=["password", "password_changed_at"])
        update_session_auth_hash(request, current_user)
        UserSession.objects.update_or_create(session_id=request.session.session_key, defaults={
            "user": current_user, "ip_address": request_ip(request),
            "user_agent": request.headers.get("User-Agent", "")[:250],
        })
        others = UserSession.objects.filter(user=current_user).exclude(session_id=request.session.session_key)
        Session.objects.filter(pk__in=others.values("session_id")).delete()
        messages.success(request, "Пароль изменён.")
        return redirect("accounts:security")
    return render_security(request, modal=True, form=form, modal_title="Сменить пароль")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def email_change(request):
    purpose = EmailChallenge.Purpose.CHANGE
    form = ChangeEmailForm(request.user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and not reserve_attempt("email-change", request.user.pk, limit=5, minutes=15):
        form = ChangeEmailForm(request.user)
        messages.error(request, "Лимит попыток исчерпан. Повторите через 15 минут.")
    elif form.is_valid():
        issue_challenge(request, purpose, request.user, form.cleaned_data["email"])
        messages.info(request, "Код отправлен на новый адрес.")
        return redirect("accounts:email_change_code")
    return render_security(request, modal=True, form=form, modal_title="Изменить адрес электронной почты")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def email_change_code(request):
    purpose = EmailChallenge.Purpose.CHANGE
    challenge = EmailChallenge.objects.filter(
        pk=request.session.get("email_code_change"), user=request.user, purpose=purpose
    ).first()
    if not challenge:
        return redirect("accounts:email_change")
    form = CodeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        def apply(pending):
            User.objects.filter(pk=pending.user_id).update(email=pending.recipient, email_verified_at=timezone.now())

        try:
            verified = verify_challenge(request, purpose, form.cleaned_data["code"], user=request.user, apply=apply)
        except IntegrityError:
            form.add_error(None, "Адрес уже используется.")
        else:
            if verified:
                request.session.pop("email_code_change", None)
                messages.success(request, "Адрес обновлён.")
                return redirect("accounts:security")
            form.add_error("code", "Код недействителен или просрочен.")
    return render_security(request, modal=True, form=form, modal_title="Подтвердите новый адрес",
                           modal_description=challenge.recipient)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def setup_otp(request):
    if request.user.profile.totp_secret:
        return redirect("accounts:security")
    pending = request.session.get("totp_setup")
    now = timezone.now().timestamp()
    if not pending or now - pending["created"] > 600:
        pending = {"secret": pyotp.random_base32(), "created": now}
        request.session["totp_setup"] = pending
    secret = pending["secret"]
    form = CodeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        if reserve_attempt("2fa-setup", request.user.pk, limit=8, minutes=10) and verify_totp(
            request.user, form.cleaned_data["code"], setup_secret=secret
        ):
            request.session.pop("totp_setup", None)
            messages.success(request, "Двухфакторная защита подключена.")
            return redirect("accounts:security")
        form.add_error("code", "Код недействителен или истекло время подтверждения.")
    link = pyotp.TOTP(secret).provisioning_uri(name=request.user.email, issuer_name="T.Anime")
    qr = io.BytesIO()
    qrcode.make(link).save(qr, format="PNG")
    response = render_security(request, modal=True, form=form, modal_title="Настройка двухфакторной защиты",
                               qr_code=base64.b64encode(qr.getvalue()).decode(), secret=secret)
    response["Cache-Control"] = "no-store"
    return response


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def disable_otp(request):
    if not request.user.profile.totp_secret:
        return redirect("accounts:security")
    form = CodeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        with transaction.atomic():
            profile = Profile.objects.select_for_update().get(user=request.user)
            if reserve_attempt("2fa-disable", request.user.pk, limit=6, minutes=10) and verify_totp(
                request.user, form.cleaned_data["code"]
            ):
                profile.totp_secret = ""
                profile.totp_last_counter = -1
                profile.save(update_fields=["totp_secret", "totp_last_counter"])
                messages.success(request, "Двухфакторная защита отключена.")
                return redirect("accounts:security")
        form.add_error("code", "Код недействителен или уже использован.")
    return render_security(request, modal=True, form=form, modal_title="Отключение двухфакторной защиты")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def delete_account(request):
    if request.user.has_usable_password():
        form = ConfirmPasswordForm(request.user, request.POST if request.method == "POST" else None)
    else:
        messages.info(request, "Перед удалением установите пароль через восстановление доступа.")
        return redirect("accounts:password_reset")
    if request.method == "POST" and not reserve_attempt("account-delete", request.user.pk, limit=5, minutes=15):
        form = ConfirmPasswordForm(request.user)
        messages.error(request, "Слишком много попыток. Повторите через 15 минут.")
    elif form.is_valid():
        with transaction.atomic():
            user = request.user
            Session.objects.filter(pk__in=user.tracked_sessions.values("session_id")).delete()
            user.delete()
            auth_logout(request)
        request.session["account_just_deleted"] = True
        return redirect("accounts:deleted")
    return render_security(request, modal=True, form=form, modal_title="Удалить аккаунт",
                           modal_description="Профиль, списки, отзывы и история будут удалены.", danger=True)


@require_GET
def deleted(request):
    if not request.session.pop("account_just_deleted", False):
        return redirect("core:home")
    return render(request, "pages/account_deleted.html", {"title": "Аккаунт удалён"})
