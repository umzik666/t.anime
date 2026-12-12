from django.conf import settings
from django.db import models

from apps.anime.models import Episode


class WatchProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="watch_progress")
    episode = models.ForeignKey(Episode, on_delete=models.CASCADE, related_name="watch_progress")
    position = models.PositiveIntegerField(default=0)
    duration = models.PositiveIntegerField(default=0)
    completed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        constraints = [
            models.UniqueConstraint(fields=("user", "episode"), name="unique_episode_user_progress"),
            models.CheckConstraint(condition=models.Q(position__lte=models.F("duration")), name="watch_position_within_duration"),
        ]
        indexes = [models.Index(fields=("user", "-updated_at"))]


# A progress row also represents a user's latest history entry for that episode.
WatchHistory = WatchProgress
