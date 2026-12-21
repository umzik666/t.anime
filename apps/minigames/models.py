from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models


ANSWER_MAX_LENGTH = 200


class Difficulty(models.TextChoices):
    EASY = "easy", "Лёгкий"
    STANDARD = "standard", "Стандарт"
    HARD = "hard", "Хардкор"


class GameQuestion(models.Model):
    prompt = models.CharField("вопрос", max_length=300)
    answer = models.CharField("правильное название", max_length=ANSWER_MAX_LENGTH)
    difficulty = models.CharField("сложность", max_length=12, choices=Difficulty, default=Difficulty.STANDARD)
    anime = models.ForeignKey("anime.Anime", on_delete=models.SET_NULL, blank=True, null=True)
    clip = models.FileField("фрагмент опенинга", upload_to="quiz/", blank=True, validators=[
        FileExtensionValidator(["mp4", "webm", "mp3", "ogg", "m4a"]),
    ])
    active = models.BooleanField(default=True)

    def clean(self):
        if not self.answer or not any(character.isalnum() for character in self.answer):
            raise ValidationError({"answer": "Укажите название аниме."})

    def __str__(self):
        return self.prompt

    @property
    def has_video(self):
        return bool(self.clip and self.clip.name.lower().endswith((".mp4", ".webm")))

    @property
    def demo_track(self):
        tracks = {
            "demon-slayer": 1, "delicious-in-dungeon": 2, "apothecary-diaries": 3,
            "bocchi": 4, "kaiju-8": 5, "blue-box": 6, "steins-gate": 7,
            "fullmetal-alchemist": 8, "hunter-x-hunter-2011": 9, "vinland-saga-2": 10,
        }
        track = tracks.get(self.anime.slug if self.anime_id else "", (self.pk - 1) % 10 + 1)
        return f"media/quiz/theme-{track:02}.mp3"


class DuelQueue(models.Model):
    difficulty = models.CharField(max_length=12, choices=Difficulty, primary_key=True)


class GameDuel(models.Model):
    difficulty = models.CharField(max_length=12, choices=Difficulty)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=["difficulty", "started_at", "created_at"])]


class GameRoom(models.Model):
    code = models.CharField(max_length=6, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    next_round_at = models.DateTimeField(null=True)
    rematch = models.OneToOneField("self", null=True, on_delete=models.SET_NULL, related_name="+")


class GameRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_key = models.CharField(max_length=64, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    duel = models.ForeignKey(GameDuel, null=True, on_delete=models.CASCADE, related_name="runs")
    room = models.ForeignKey(GameRoom, null=True, on_delete=models.CASCADE, related_name="runs")
    guest_number = models.PositiveSmallIntegerField(null=True)
    difficulty = models.CharField(max_length=12, choices=Difficulty)
    question_ids = models.JSONField(default=list)
    round_number = models.PositiveSmallIntegerField(default=0)
    score = models.PositiveIntegerField(default=0)
    correct = models.PositiveSmallIntegerField(default=0)
    combo = models.PositiveSmallIntegerField(default=0)
    round_started_at = models.DateTimeField()
    answered = models.BooleanField(default=False)
    answer_correct = models.BooleanField(null=True)
    answer_seconds = models.PositiveSmallIntegerField(null=True)
    previous_place = models.PositiveSmallIntegerField(null=True)
    replay_cost = models.PositiveIntegerField(default=0)
    completed = models.BooleanField(default=False)
    abandoned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "owner_key"], condition=models.Q(abandoned=False),
                                    name="unique_room_session"),
            models.UniqueConstraint(fields=["room", "user"], condition=models.Q(abandoned=False),
                                    name="unique_room_user"),
        ]

    @property
    def player_name(self):
        if self.user_id:
            return self.user.username
        return f"Гость #{self.guest_number}" if self.guest_number else "Гость"


class GameScore(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="game_scores")
    run = models.OneToOneField(GameRun, on_delete=models.CASCADE, null=True, blank=True)
    score = models.PositiveIntegerField()
    correct = models.PositiveSmallIntegerField()
    rounds = models.PositiveSmallIntegerField()
    difficulty = models.CharField(max_length=12, choices=Difficulty)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-score", "-created_at"]
        indexes = [models.Index(fields=["difficulty", "-score"])]
