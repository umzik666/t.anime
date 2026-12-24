from functools import lru_cache

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.templatetags.static import static
from django.urls import reverse


@lru_cache(maxsize=128)
def web_asset(asset):
    """Use a smaller copy when one ships with the demo catalog."""
    if asset.startswith("images/anime/") and finders.find(f"{asset}.webp"):
        return f"{asset}.webp"
    return asset


def media_or_static(upload, asset):
    if upload:
        return upload.url
    return static(web_asset(asset)) if asset else ""


class Genre(models.Model):
    DEFAULT_COVERS = {
        "shounen": "one-piece-wide.png",
        "historical": "dororo.jpeg",
        "demons": "demon-slayer-wide.png",
        "supernatural": "jujutsu-kaisen-wide.jpeg",
        "thriller": "chainsaw-man.jpeg",
        "military": "attack-on-titan-final.jpeg",
        "parody": "gintama-the-final.png",
        "music": "bocchi.png",
    }

    title = models.CharField("Название", max_length=60, unique=True)
    english_title = models.CharField("Название на английском", max_length=60, blank=True)
    directory_order = models.PositiveSmallIntegerField(
        "Порядок в каталоге жанров", default=100, null=True, blank=True,
        help_text="Оставьте пустым для тегов, которые видны только у аниме и в поиске.",
    )
    slug = models.SlugField(unique=True)
    description = models.TextField("Описание", blank=True)
    cover_asset = models.CharField(max_length=255, blank=True)
    featured = models.BooleanField(default=False)

    class Meta:
        ordering = ("title",)

    def __str__(self):
        return self.title

    @property
    def name(self):
        return self.title

    @property
    def cover_path(self):
        filename = self.DEFAULT_COVERS.get(self.slug, "action.png")
        return self.cover_asset or f"images/anime/{filename}"

    @property
    def cover_url(self):
        return static(self.cover_path)

    @property
    def cover_srcset(self):
        asset = web_asset(self.cover_path)
        return static(asset) if asset != self.cover_path else ""


class Studio(models.Model):
    name = models.CharField("Название студии", max_length=100, unique=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Anime(models.Model):
    class Kind(models.TextChoices):
        TV = "tv", "ТВ-сериал"
        MOVIE = "movie", "Фильм"
        OVA = "ova", "OVA"
        ONA = "ona", "ONA"
        SPECIAL = "special", "Спешл"

    class Status(models.TextChoices):
        AIRING = "airing", "Онгоинг"
        FINISHED = "finished", "Завершён"
        ANNOUNCED = "announced", "Анонс"

    class Translation(models.TextChoices):
        BOTH = "both", "Дубляж и субтитры"
        DUB = "dub", "Дубляж"
        SUB = "sub", "Субтитры"

    title = models.CharField("Название", max_length=200)
    short_title = models.CharField("Название на карточке", max_length=100, blank=True)
    original_title = models.CharField("Оригинальное название", max_length=200, blank=True)
    slug = models.SlugField(unique=True)
    description = models.TextField("Описание")
    teaser = models.CharField(max_length=280, blank=True)
    year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1900), MaxValueValidator(2100)], db_index=True)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.TV, db_index=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.FINISHED, db_index=True)
    translation = models.CharField(max_length=6, choices=Translation.choices, default=Translation.BOTH)
    rating = models.DecimalField(max_digits=4, decimal_places=2, validators=[MinValueValidator(0), MaxValueValidator(10)], db_index=True)
    rating_count = models.PositiveIntegerField(default=0)
    popularity_rank = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    age_rating = models.CharField(max_length=8, default="16+")
    episodes_count = models.PositiveSmallIntegerField(default=0)
    episode_runtime = models.PositiveSmallIntegerField(default=0, help_text="Типичный хронометраж в минутах")
    director = models.CharField(max_length=100, blank=True)
    original_author = models.CharField(max_length=100, blank=True)
    composer = models.CharField(max_length=150, blank=True)
    release_period = models.CharField(max_length=120, blank=True)
    license_name = models.CharField(max_length=150, blank=True)
    studio = models.ForeignKey(Studio, on_delete=models.PROTECT, related_name="anime", null=True, blank=True)
    genres = models.ManyToManyField(Genre, related_name="anime", blank=True)
    genre_order = models.CharField(
        "Порядок жанров на карточке", max_length=255, blank=True,
        help_text="Коды жанров через запятую. Остальные жанры идут по алфавиту.",
    )
    poster = models.ImageField(upload_to="posters/", blank=True)
    backdrop = models.ImageField(upload_to="backdrops/", blank=True)
    poster_asset = models.CharField(max_length=255, blank=True)
    backdrop_asset = models.CharField(max_length=255, blank=True)
    home_popular = models.PositiveSmallIntegerField(null=True, blank=True, unique=True)
    home_recent = models.PositiveSmallIntegerField(null=True, blank=True, unique=True)
    home_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-rating", "title", "pk")
        constraints = [
            models.CheckConstraint(condition=models.Q(rating__gte=0, rating__lte=10), name="anime_rating_range"),
            models.CheckConstraint(condition=models.Q(year__gte=1900, year__lte=2100), name="anime_year_range"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("anime:detail", kwargs={"slug": self.slug})

    @property
    def watch_url(self):
        return reverse("player:start", kwargs={"slug": self.slug})

    @property
    def translation_label(self):
        return self.get_translation_display()

    @property
    def translation_badge(self):
        return {
            self.Translation.BOTH: "SUB / DUB",
            self.Translation.SUB: "SUB",
            self.Translation.DUB: "DUB",
        }.get(self.translation, "")

    @property
    def card_title(self):
        return self.short_title or self.title

    @property
    def ordered_genres(self):
        priority = {slug.strip(): index for index, slug in enumerate(self.genre_order.split(","))}
        return sorted(self.genres.all(), key=lambda genre: priority.get(genre.slug, len(priority)))

    @property
    def format_label(self):
        if self.kind == self.Kind.TV:
            return f"ТВ ({self.episodes_count} эп.)"
        if self.kind == self.Kind.MOVIE and self.episode_runtime:
            return f"Фильм ({self.episode_runtime} мин.)"
        return self.get_kind_display()

    @property
    def poster_url(self):
        return media_or_static(self.poster, self.poster_asset)

    @property
    def backdrop_url(self):
        return media_or_static(self.backdrop, self.backdrop_asset) or self.poster_url


class AnimeRecommendation(models.Model):
    anime = models.ForeignKey(Anime, on_delete=models.CASCADE, related_name="recommendations")
    target = models.ForeignKey(Anime, verbose_name="Аниме", on_delete=models.CASCADE, related_name="recommended_for")
    position = models.PositiveSmallIntegerField("Порядок", default=1)

    class Meta:
        verbose_name = "похожее аниме"
        verbose_name_plural = "Похожие аниме"
        ordering = ("position", "pk")
        constraints = [
            models.UniqueConstraint(fields=("anime", "target"), name="unique_anime_recommendation"),
            models.CheckConstraint(condition=~models.Q(anime=models.F("target")), name="exclude_self_recommendation"),
        ]

    def __str__(self):
        return self.target.title


class Character(models.Model):
    anime = models.ForeignKey(Anime, on_delete=models.CASCADE, related_name="characters")
    name = models.CharField(max_length=100)
    voice_actor = models.CharField(max_length=100, blank=True)
    role = models.CharField(max_length=40, blank=True)
    portrait_asset = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("pk",)
        constraints = [models.UniqueConstraint(fields=("anime", "name"), name="unique_anime_character")]

    def __str__(self):
        return self.name

    @property
    def portrait_url(self):
        return media_or_static(None, self.portrait_asset)


class Season(models.Model):
    anime = models.ForeignKey(Anime, on_delete=models.CASCADE, related_name="seasons")
    number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    title = models.CharField(max_length=100, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ("number",)
        constraints = [
            models.UniqueConstraint(fields=("anime", "number"), name="unique_anime_season"),
            models.CheckConstraint(condition=models.Q(number__gte=1), name="season_positive_number"),
        ]

    def __str__(self):
        return self.title or f"{self.anime} · Сезон {self.number}"


class Episode(models.Model):
    season = models.ForeignKey(Season, on_delete=models.CASCADE, related_name="episodes")
    number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    duration = models.PositiveIntegerField(default=0, help_text="Длительность в секундах")
    intro_end = models.PositiveIntegerField(default=0, help_text="Конец опенинга в секундах")
    outro_start = models.PositiveIntegerField(default=0, help_text="Начало эндинга в секундах")
    video = models.FileField(upload_to="episodes/", blank=True)
    video_asset = models.CharField(max_length=255, blank=True)
    thumbnail = models.ImageField(upload_to="episode-thumbnails/", blank=True)
    thumbnail_asset = models.CharField(max_length=255, blank=True)
    released_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ("number",)
        constraints = [
            models.UniqueConstraint(fields=("season", "number"), name="unique_season_episode"),
            models.CheckConstraint(condition=models.Q(number__gte=1), name="episode_positive_number"),
        ]

    def __str__(self):
        return f"{self.season} · {self.number}. {self.title}"

    @property
    def video_source(self):
        if self.video or self.video_asset:
            return self.player_url("player:media")
        source = self.sources.order_by("track", "-quality").first()
        return source.video_url_for(self) if source else ""

    @property
    def thumbnail_url(self):
        return media_or_static(self.thumbnail, self.thumbnail_asset) or self.season.anime.backdrop_url

    @property
    def duration_display(self):
        minutes, seconds = divmod(self.duration, 60)
        return f"{minutes:02d}:{seconds:02d}"

    @property
    def director(self):
        return self.season.anime.director

    @property
    def rating(self):
        return self.season.anime.rating

    def get_absolute_url(self):
        return self.player_url("player:watch")

    def player_url(self, route, **extra):
        return reverse(route, kwargs={
            "slug": self.season.anime.slug,
            "season": self.season.number,
            "episode": self.number,
            **extra,
        })


class EpisodeSource(models.Model):
    class Track(models.TextChoices):
        DUB = "1", "Дубляж"
        SUB = "2", "Субтитры"
        ORIGINAL = "3", "Оригинал"

    class Quality(models.IntegerChoices):
        LOW = 360, "360p"
        HD = 720, "720p"
        FULL_HD = 1080, "1080p"

    episode = models.ForeignKey(Episode, on_delete=models.CASCADE, related_name="sources")
    track = models.CharField("дорожка", max_length=1, choices=Track.choices)
    quality = models.PositiveSmallIntegerField("качество", choices=Quality.choices)
    video = models.FileField(
        "видеофайл", upload_to="episodes/sources/", blank=True,
        validators=[FileExtensionValidator(["mp4", "webm", "ogv"])],
    )
    video_asset = models.CharField("путь к локальному ресурсу", max_length=255, blank=True)

    class Meta:
        ordering = ("track", "-quality")
        constraints = [
            models.UniqueConstraint(fields=("episode", "track", "quality"), name="unique_episode_source"),
            models.CheckConstraint(condition=~models.Q(video="", video_asset=""), name="episode_source_has_video"),
            models.CheckConstraint(
                condition=models.Q(track__in=("1", "2", "3"), quality__in=(360, 720, 1080)),
                name="episode_source_track_and_quality",
            ),
        ]
        verbose_name = "источник видео"
        verbose_name_plural = "источники видео"

    def __str__(self):
        return f"{self.get_track_display()} · {self.get_quality_display()}"

    def video_url_for(self, episode):
        return episode.player_url("player:source_media", source_pk=self.pk)


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favorites")
    anime = models.ForeignKey(Anime, on_delete=models.CASCADE, related_name="favorites")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("user", "anime"), name="unique_user_favorite"),
        ]
        indexes = [models.Index(fields=("user", "-created_at"))]
