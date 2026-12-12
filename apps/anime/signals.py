from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.notifications.models import Notification

from .models import Episode, Favorite


@receiver(post_save, sender=Episode)
def notify_followers(sender, instance, created, raw, **kwargs):
    if not created or raw:
        return
    anime = instance.season.anime
    followers = Favorite.objects.filter(
        anime=anime, user__is_active=True, user__preferences__notify_anime=True,
    ).values_list("user_id", flat=True)
    link = instance.get_absolute_url()
    Notification.objects.bulk_create([
        Notification(
            user_id=user_id, category=Notification.Category.ANIME,
            title=f"Новая серия: {anime.title}"[:120], body=instance.title, link=link,
        )
        for user_id in followers
    ])
