from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.urls import reverse

from apps.notifications.models import Notification

from .models import LoginHistory, Profile, User, UserSession, UserSettings
from .services import request_ip


@receiver(post_save, sender=User)
def create_user_defaults(sender, instance, created, raw, **kwargs):
    if created and not raw:
        Profile.objects.get_or_create(user=instance)
        UserSettings.objects.get_or_create(user=instance)


@receiver(user_logged_in)
def track_login(sender, request, user, **kwargs):
    if request is None or not request.session.session_key:
        return
    metadata = {
        "ip_address": request_ip(request),
        "user_agent": request.headers.get("User-Agent", "")[:250],
    }
    LoginHistory.objects.create(user=user, **metadata)
    UserSession.objects.update_or_create(
        session_id=request.session.session_key,
        defaults={"user": user, **metadata},
    )
    preferences = getattr(user, "preferences", None)
    if preferences and preferences.notify_security:
        Notification.objects.create(
            user=user, category=Notification.Category.SECURITY,
            title="Вход в аккаунт", body="Проверьте активные сеансы, если этот вход вам незнаком.",
            link=reverse("accounts:devices"), important=True,
        )


@receiver(post_delete, sender=Profile)
def remove_avatar_file(sender, instance, **kwargs):
    if instance.avatar:
        transaction.on_commit(lambda: instance.avatar.storage.delete(instance.avatar.name))
