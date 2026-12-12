from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models


class Notification(models.Model):
    class Category(models.TextChoices):
        ANIME = "anime", "Аниме"
        REVIEW = "review", "Отзывы"
        SUBSCRIPTION = "subscription", "Подписка"
        SECURITY = "security", "Безопасность"
        SYSTEM = "system", "Системные"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    category = models.CharField(max_length=16, choices=Category, default=Category.SYSTEM)
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=1000)
    link = models.CharField(max_length=240, blank=True, validators=[
        RegexValidator(r"^/(?![/\\])[^\\]*$", "Укажите внутренний адрес сайта."),
    ])
    important = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at", "-created_at"])]

    def __str__(self):
        return self.title
