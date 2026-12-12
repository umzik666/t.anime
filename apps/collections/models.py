from django.conf import settings
from django.db import models


class AnimeList(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="anime_lists")
    name = models.CharField("название", max_length=100)
    description = models.TextField("описание", max_length=500, blank=True)
    is_public = models.BooleanField("публичный список", default=False)
    anime = models.ManyToManyField("anime.Anime", through="AnimeListItem", related_name="collections")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self):
        return self.name


class AnimeListItem(models.Model):
    anime_list = models.ForeignKey(AnimeList, on_delete=models.CASCADE, related_name="items")
    anime = models.ForeignKey("anime.Anime", on_delete=models.CASCADE, related_name="collection_memberships")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["anime_list", "anime"], name="collections_unique_list_anime"),
        ]
