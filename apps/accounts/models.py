from uuid import uuid4

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from PIL import Image, UnidentifiedImageError


class User(AbstractUser):
    username = models.CharField(
        "имя пользователя", max_length=150, unique=True, db_collation="und-x-icu",
        validators=[AbstractUser.username_validator],
        help_text="До 150 символов. Допустимы буквы, цифры и символы @/./+/-/_.",
        error_messages={"unique": "Это имя уже занято."},
    )
    email = models.EmailField("электронная почта", unique=True)
    phone = models.CharField("телефон", max_length=16, blank=True, validators=[
        RegexValidator(r"^\+[1-9][0-9]{7,14}$", "Введите телефон в международном формате."),
    ])
    email_verified_at = models.DateTimeField(null=True, blank=True)
    google_subject = models.CharField(max_length=255, null=True, blank=True, unique=True, editable=False)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    REQUIRED_FIELDS = ["email"]

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci"),
            models.UniqueConstraint(Lower("username"), name="accounts_user_username_ci"),
            models.UniqueConstraint(fields=["phone"], condition=~Q(phone=""), name="accounts_user_phone_unique"),
        ]

    @classmethod
    def matching_username(cls, username):
        return cls.objects.alias(username_lower=Lower("username")).filter(
            username_lower=username.lower(),
        )


def avatar_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower()
    return f"avatars/{instance.user_id}/{uuid4().hex}.{suffix}"


def validate_avatar(file):
    if file.size > 2 * 1024 * 1024:
        raise ValidationError("Максимальный размер аватара — 2 МБ.")
    file.seek(0)
    try:
        with Image.open(file) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValidationError("Используйте JPEG, PNG или WebP.")
            if max(image.size) > 4096:
                raise ValidationError("Размер изображения не должен превышать 4096 × 4096 пикселей.")
            image.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise ValidationError("Файл не удалось прочитать как изображение.") from error
    finally:
        file.seek(0)


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField("отображаемое имя", max_length=80, blank=True)
    bio = models.TextField("о себе", max_length=500, blank=True)
    avatar = models.ImageField("аватар", upload_to=avatar_path, blank=True, validators=[
        FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validate_avatar,
    ])
    country = models.CharField("страна", max_length=80, blank=True)
    public = models.BooleanField("открытый профиль", default=True)
    show_join_date = models.BooleanField("Отображать дату регистрации в публичном профиле", default=True)
    show_online = models.BooleanField("Показывать статус онлайн", default=False)
    favorite_genres = models.ManyToManyField("anime.Genre", verbose_name="любимые жанры", blank=True)
    totp_secret = models.CharField(max_length=64, blank=True, editable=False)
    totp_last_counter = models.BigIntegerField(default=-1, editable=False)

    @property
    def name(self):
        return self.display_name or self.user.username

    def __str__(self):
        return self.name


class UserSettings(models.Model):
    class Language(models.TextChoices):
        RUSSIAN = "ru", "Русский (RU)"
        ENGLISH = "en", "English (EN)"

    class DateFormat(models.TextChoices):
        EUROPEAN = "d.m.Y", "DD.MM.YYYY"
        ISO = "Y-m-d", "YYYY-MM-DD"
        AMERICAN = "m/d/Y", "MM/DD/YYYY"

    class TimeZone(models.TextChoices):
        BISHKEK = "Asia/Bishkek", "Бишкек (UTC+6)"
        MOSCOW = "Europe/Moscow", "Москва (UTC+3)"
        UTC = "UTC", "UTC"

    class VideoQuality(models.TextChoices):
        AUTO = "auto", "Автоматически"
        SD = "360", "360p"
        HD = "720", "HD 720p"
        FULL_HD = "1080", "Full HD 1080p"

    class AudioTrack(models.TextChoices):
        DUB = "1", "Дубляж"
        SUB = "2", "Субтитры"
        ORIGINAL = "3", "Оригинал"

    class PreferredFormat(models.TextChoices):
        TV = "tv", "ТВ-сериалы"
        MOVIE = "movie", "Полнометражные фильмы"
        EXTRA = "extra", "Спешлы, OVA и ONA"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="preferences")
    language = models.CharField("язык интерфейса", max_length=2, choices=Language, default=Language.RUSSIAN)
    date_format = models.CharField("формат даты", max_length=5, choices=DateFormat, default=DateFormat.EUROPEAN)
    timezone = models.CharField("часовой пояс", max_length=40, choices=TimeZone, default=TimeZone.BISHKEK)
    autoplay = models.BooleanField("автовоспроизведение следующей серии", default=True)
    video_quality = models.CharField("качество видео по умолчанию", max_length=4, choices=VideoQuality, default=VideoQuality.AUTO)
    audio_track = models.CharField("звуковая дорожка по умолчанию", max_length=1, choices=AudioTrack, default=AudioTrack.DUB)
    skip_segments = models.BooleanField("пропускать опенинги и эндинги", default=False)
    resume_playback = models.BooleanField("продолжать просмотр с сохранённого момента", default=True)
    default_speed = models.CharField("скорость воспроизведения", max_length=4, choices=[
        ("0.75", "0.75×"), ("1", "1×"), ("1.25", "1.25×"), ("1.5", "1.5×"), ("2", "2×"),
    ], default="1")
    show_spoilers = models.BooleanField("показывать спойлеры в отзывах", default=False)
    show_favorites = models.BooleanField("отображать избранное в профиле", default=True)
    show_watch_history = models.BooleanField("отображать историю просмотров", default=False)
    show_reviews = models.BooleanField("отображать мои отзывы и оценки", default=True)
    preferred_formats = models.JSONField("интересующие форматы", default=list, blank=True)
    notify_anime = models.BooleanField("новые серии и аниме", default=True)
    notify_reviews = models.BooleanField("ответы и реакции на отзывы", default=True)
    notify_subscriptions = models.BooleanField("события подписки T+", default=True)
    notify_security = models.BooleanField("входы в аккаунт", default=True)


class LoginHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="login_history")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]


class UserSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tracked_sessions")
    session = models.OneToOneField("sessions.Session", on_delete=models.CASCADE, related_name="tracked_session")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "last_seen_at"])]


class LoginThrottle(models.Model):
    key = models.CharField(max_length=64, unique=True)
    window_started = models.DateTimeField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)


class EmailChallenge(models.Model):
    class Purpose(models.TextChoices):
        REGISTER = "register", "Подтверждение регистрации"
        RESET = "reset", "Восстановление пароля"
        CHANGE = "change", "Изменение почты"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    recipient = models.EmailField()
    purpose = models.CharField(max_length=10, choices=Purpose)
    code_hash = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
