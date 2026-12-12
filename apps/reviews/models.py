from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class Review(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews")
    anime = models.ForeignKey("anime.Anime", on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField("оценка", validators=[MinValueValidator(1), MaxValueValidator(10)])
    text = models.TextField("текст отзыва", max_length=3000)
    spoiler = models.BooleanField("содержит спойлеры", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "anime"], name="reviews_one_per_user_anime"),
            models.CheckConstraint(condition=Q(rating__range=(1, 10)), name="reviews_rating_1_to_10"),
        ]
        indexes = [models.Index(fields=["anime", "-created_at"])]

    def __str__(self):
        return f"{self.anime} · {self.rating}/10"


class Comment(models.Model):
    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_comments")
    text = models.TextField("комментарий", max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ReviewLike(models.Model):
    class Value(models.IntegerChoices):
        LIKE = 1, "Да"
        DISLIKE = -1, "Нет"

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_votes")
    value = models.SmallIntegerField(choices=Value, default=Value.LIKE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["review", "user"], name="reviews_one_vote_per_user"),
            models.CheckConstraint(condition=Q(value__in=[-1, 1]), name="reviews_vote_valid"),
        ]
