from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.anime.models import Anime, Character, Episode, Favorite, Genre, Season
from apps.reviews.models import Review


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.anime = Anime.objects.create(
            title="Клинок, рассекающий демонов", original_title="Demon Slayer",
            slug="demon-slayer", description="Синопсис.", year=2019, rating="8.90",
            episodes_count=26, home_featured=True, home_popular=1, translation="dub",
        )
        cls.other = Anime.objects.create(
            title="Голубая шкатулка", slug="blue-box", description="Синопсис.",
            year=2024, rating="8.31", episodes_count=25, home_recent=1, translation="sub",
        )
        action = Genre.objects.create(title="Экшен", slug="action", featured=True)
        comedy = Genre.objects.create(title="Комедия", slug="comedy")
        cls.anime.genres.add(action, comedy)
        cls.season = Season.objects.create(anime=cls.anime, number=1)
        cls.episode = Episode.objects.create(
            season=cls.season, number=1, title="Начало",
            released_on=date(2019, 4, 6), video_asset="media/demo.mp4",
        )
        Character.objects.create(anime=cls.anime, name="Тандзиро Камадо")
        cls.user = get_user_model().objects.create_user(
            email="reader@example.invalid", username="Reader", email_verified_at=timezone.now(),
        )

    def test_home_and_anime_detail(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, self.anime.title)
        self.assertEqual(response.context["hero_episode"], self.episode)
        detail = self.client.get(self.anime.get_absolute_url())
        self.assertContains(detail, self.anime.title)
        self.assertEqual(detail.context["first_episode"], self.episode)

    def test_cyrillic_search_matches_lowercase_and_public_only(self):
        response = self.client.get(reverse("core:search"), {"q": "клинок"})
        self.assertEqual(list(response.context["page_obj"]), [self.anime])
        hits = self.client.get(reverse("core:search"), {"q": "камадо", "category": "characters"})
        self.assertEqual(hits.context["category_counts"]["characters"], 1)
        self.user.profile.public = False
        self.user.profile.save(update_fields=["public"])
        private = self.client.get(reverse("core:search"), {"q": "reader", "category": "users"})
        self.assertEqual(private.context["category_counts"]["users"], 0)

    def test_multiple_filters_return_unique_anime(self):
        response = self.client.get(reverse("anime:catalog"), {
            "genre": ["action", "comedy"], "year": 2019, "kind": ["tv", "movie"],
            "rating": 8, "episodes_min": 26, "episodes_max": 26,
        })
        self.assertEqual(list(response.context["page_obj"]), [self.anime])
        response = self.client.get(reverse("anime:catalog"), {"episodes_min": 27})
        self.assertEqual(list(response.context["page_obj"]), [])

    def test_genres_without_covers_are_searchable(self):
        url = reverse("anime:genres")
        self.assertContains(self.client.get(url), "Экшен")
        response = self.client.get(url, {"q": "комед"})
        self.assertContains(response, "Комедия")
        self.assertNotContains(response, "Экшен")
        self.assertEqual(response.context["total_genres"], 2)
        self.assertEqual(response.context["anime_count"], 2)

    def test_genres_alphabetical_sort_overrides_directory_order(self):
        Genre.objects.filter(slug="action").update(directory_order=1)
        Genre.objects.filter(slug="comedy").update(directory_order=2)
        response = self.client.get(reverse("anime:genres"), {"sort": "alphabetical"})
        self.assertEqual([genre.title for genre in response.context["genres"]], ["Комедия", "Экшен"])
        self.assertContains(response, 'name="sort" value="alphabetical" hidden')

    def test_user_search_keeps_anime_filters_when_sorting(self):
        response = self.client.get(reverse("core:search"), {
            "category": "users", "kind": "extra", "period": ["2010-2014", "2015-2019"],
            "translation": ["dub", "sub"],
        })
        for key, value in [
            ("kind", "extra"), ("period", "2010-2014"), ("period", "2015-2019"),
            ("translation", "dub"), ("translation", "sub"),
        ]:
            self.assertContains(response, f'<input type="hidden" name="{key}" value="{value}">', html=True)

    def test_genre_cover_fallbacks_exist_and_preserve_custom_images(self):
        url = reverse("anime:genres")
        genre = Genre.objects.create(title="Пародия", slug="parody")
        self.assertContains(self.client.get(url), 'src="' + genre.cover_url + '"')
        for filename in (*Genre.DEFAULT_COVERS.values(), "action.png"):
            self.assertTrue(finders.find(f"images/anime/{filename}"), filename)
        genre.cover_asset = "images/anime/orb.png"
        self.assertEqual(genre.cover_url, static(genre.cover_asset))
        self.assertEqual(genre.cover_srcset, static("images/anime/orb.png.webp"))
        genre.cover_asset = "images/custom.png"
        self.assertEqual(genre.cover_srcset, "")

    def test_pagination_keeps_both_genres(self):
        genres = list(self.anime.genres.all())
        for i in range(15):
            item = Anime.objects.create(title=f"Сериал {i}", slug=f"series-{i}", year=2024, rating=7)
            item.genres.add(*genres)
        response = self.client.get(reverse("anime:catalog"), {"genre": ["action", "comedy"]})
        self.assertEqual(len(response.context["page_obj"]), 15)
        self.assertContains(response, 'href="?genre=action&amp;genre=comedy&amp;page=2"')

    def test_review_score_is_separate_from_catalog_rating(self):
        url = self.anime.get_absolute_url()
        self.assertNotContains(self.client.get(url), "Средняя оценка в отзывах")
        Review.objects.create(user=self.user, anime=self.anime, rating=7, text="Понравился финал.")
        response = self.client.get(url)
        self.assertEqual(response.context["review_average"], 7)
        self.assertEqual(str(response.context["anime"].rating), "8.90")

    def test_favorite_requires_post_and_is_idempotent(self):
        url = reverse("anime:favorite", args=[self.anime.slug])
        self.assertEqual(self.client.post(url, {"action": "add"}).status_code, 302)
        self.assertFalse(Favorite.objects.exists())
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 405)
        for _ in range(2):
            self.client.post(url, {"action": "add"})
        self.assertEqual(Favorite.objects.filter(user=self.user, anime=self.anime).count(), 1)
        self.client.post(url, {"action": "remove"})
        self.assertFalse(Favorite.objects.exists())

    def test_favorites_page_lists_only_the_users_favorites(self):
        Favorite.objects.create(user=self.user, anime=self.anime)
        other_user = get_user_model().objects.create_user(username="another", email="another@example.invalid")
        Favorite.objects.create(user=other_user, anime=self.other)
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:favorites"))
        self.assertContains(response, self.anime.title)
        self.assertNotContains(response, self.other.title)
        self.assertEqual(self.client.get("/account/favorites/export/").status_code, 404)
