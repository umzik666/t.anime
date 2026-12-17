from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.anime.models import Anime, AnimeRecommendation, Character, Episode, Favorite, Genre, Season, Studio
from apps.collections.models import AnimeList, AnimeListItem
from apps.core import demo_data
from apps.minigames.models import GameQuestion
from apps.notifications.models import Notification
from apps.player.models import WatchProgress
from apps.reviews.models import Review
from apps.subscriptions.models import SubscriptionPlan


def asset(name):
    return f"images/anime/{name}" if name else ""


class Command(BaseCommand):
    help = "Заполнить каталог, добавить отзывы и вопросы для викторины."

    def add_arguments(self, parser):
        parser.add_argument("--profile", help="Добавить в профиль избранное, список и историю просмотра.")

    @transaction.atomic
    def handle(self, *args, **options):
        genres = {}
        for index, (slug, name, english_title, cover, description) in enumerate(demo_data.GENRES):
            genres[slug], _ = Genre.objects.update_or_create(slug=slug, defaults={
                "title": name,
                "english_title": english_title,
                "directory_order": index if english_title else None,
                "description": description,
                "cover_asset": asset(cover),
                "featured": index < 8,
            })
        ufotable, _ = Studio.objects.get_or_create(name="ufotable")
        titles = {}
        popularity = {slug: rank for rank, slug in enumerate(demo_data.CATALOG_ORDER, 1)}
        for index, entry in enumerate(demo_data.ANIME):
            slug, title, original, year, rating, episode_count, poster, genre_slugs, description = entry
            anime, _ = Anime.objects.update_or_create(slug=slug, defaults={
                "title": title,
                "short_title": demo_data.SHORT_TITLES.get(slug, ""),
                "original_title": original,
                "year": year,
                "rating": rating,
                "rating_count": demo_data.TOP_VOTES.get(slug, 0),
                "popularity_rank": popularity.get(slug),
                "description": description,
                "translation": Anime.Translation.SUB if slug in {
                    "blue-box", "bocchi", "dandadan", "vinland-saga-2",
                } else Anime.Translation.BOTH,
                "episodes_count": episode_count,
                "kind": Anime.Kind.MOVIE if episode_count == 1 else Anime.Kind.TV,
                "poster_asset": asset(poster),
                "backdrop_asset": asset(demo_data.BACKDROPS.get(slug)),
                "genre_order": ",".join(genre_slugs),
                "home_popular": index + 1 if index < 5 else None,
                "home_recent": index - 4 if 5 <= index < 10 else None,
                "home_featured": slug == "demon-slayer",
            })
            anime.genres.set(genres[key] for key in genre_slugs)
            titles[slug] = anime
            if slug == "demon-slayer":
                anime.teaser = demo_data.TEASER
                anime.license_name = "WakAnim / CRUNCHYROLL"
                anime.studio = ufotable
                anime.episode_runtime = 24
                anime.director = "Харуо Сотодзаки"
                anime.original_author = "Коёхару Готогэ"
                anime.composer = "Юки Кадзиура, Го Сиина"
                anime.release_period = "6 апр. 2019 — 28 сент. 2019"
                anime.save()
                for name, actor, role in demo_data.CHARACTERS:
                    Character.objects.update_or_create(anime=anime, name=name, defaults={
                        "voice_actor": actor, "role": role,
                    })
            if slug == "demon-slayer-mugen-train":
                anime.episode_runtime = 117
                anime.save(update_fields=["episode_runtime"])
            self.seed_season(anime)
            if slug == "demon-slayer":
                self.seed_extra_seasons(anime)
        for source, related in demo_data.RECOMMENDATIONS.items():
            for position, slug in enumerate(related, 1):
                AnimeRecommendation.objects.get_or_create(
                    anime=titles[source], target=titles[slug], defaults={"position": position},
                )
        self.seed_services(titles)
        if options["profile"]:
            self.seed_profile(options["profile"], titles)
        self.stdout.write(self.style.SUCCESS(
            f"Готово: {len(demo_data.ANIME)} аниме, {len(genres)} жанров."
        ))

    def seed_services(self, titles):
        SubscriptionPlan.objects.get_or_create(slug="premium-monthly", defaults={
            "name": "T+ Премиум (Месячный)",
            "description": "Тестовая подписка на 30 дней без списаний.",
            "price": "290.00",
            "duration_days": 30,
        })
        for prompt, slug in demo_data.QUIZ:
            anime = titles[slug]
            GameQuestion.objects.get_or_create(prompt=prompt, defaults={
                "answer": anime.title,
                "anime": anime,
            })

        anime = titles["demon-slayer"]
        for username, display_name, rating, body in demo_data.REVIEWS:
            author, created = get_user_model().objects.get_or_create(
                email=f"{username.lower()}@demo.invalid",
                defaults={"username": f"Demo_{username}", "email_verified_at": timezone.now()},
            )
            if created:
                author.set_unusable_password()
                author.save(update_fields=["password"])
                author.profile.display_name = display_name
                author.profile.save(update_fields=["display_name"])
                Review.objects.create(user=author, anime=anime, rating=rating, text=body)

    def seed_profile(self, username, titles):
        user = get_user_model().objects.filter(username=username, is_active=True).first()
        if not user:
            raise CommandError("Сначала создайте и активируйте указанный аккаунт.")
        profile = user.profile
        avatar = settings.BASE_DIR / "static" / "images" / "demo-avatar.png"
        if not profile.avatar and avatar.is_file():
            profile.avatar.save("demo-avatar.png", ContentFile(avatar.read_bytes()))

        anime = titles["demon-slayer"]
        for item in (anime, titles["frieren"], titles["dandadan"]):
            Favorite.objects.get_or_create(user=user, anime=item)
        anime_list, _ = AnimeList.objects.get_or_create(user=user, name="Планирую посмотреть", defaults={
            "description": "Моя подборка приключений и фэнтези.",
        })
        for item in (anime, titles["delicious-in-dungeon"], titles["frieren"]):
            AnimeListItem.objects.get_or_create(anime_list=anime_list, anime=item)
        episode = Episode.objects.select_related("season__anime").get(season__anime=anime, season__number=1, number=1)
        WatchProgress.objects.get_or_create(user=user, episode=episode, defaults={"position": 9, "duration": 24})
        Notification.objects.get_or_create(user=user, title="Продолжить просмотр", defaults={
            "category": Notification.Category.ANIME,
            "body": anime.title,
            "link": episode.get_absolute_url(),
        })

    def seed_season(self, anime):
        season, _ = Season.objects.update_or_create(anime=anime, number=1, defaults={"year": anime.year})
        if anime.slug == "demon-slayer":
            count = anime.episodes_count
        else:
            count = 1
        for number in range(1, count + 1):
            title, duration, release = f"Серия {number}", 24, None
            description = ""
            if anime.slug == "demon-slayer" and number <= len(demo_data.EPISODES):
                title, duration, release = demo_data.EPISODES[number - 1]
                if number == 1:
                    description = demo_data.EPISODE_SYNOPSIS
            Episode.objects.update_or_create(season=season, number=number, defaults={
                "title": title,
                "description": description,
                "duration": duration,
                "intro_end": 2,
                "outro_start": 22,
                "released_on": release,
                "video_asset": "media/demo.mp4",
            })

    def seed_extra_seasons(self, anime):
        for number in (2, 3, 4):
            season, _ = Season.objects.get_or_create(anime=anime, number=number)
            Episode.objects.get_or_create(season=season, number=1, defaults={
                "title": "Серия 1",
                "duration": 24,
                "video_asset": "media/demo.mp4",
            })
