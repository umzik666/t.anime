from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.anime.models import Anime, Episode, EpisodeSource, Favorite, Season
from apps.player.models import WatchProgress


class PlayerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        anime = Anime.objects.create(slug="anime", title="Тест", year=2024, rating="5.00")
        season = Season.objects.create(anime=anime, number=1)
        cls.episode = Episode.objects.create(season=season, number=1, title="Начало", video_asset="media/demo.mp4")
        cls.next_episode = Episode.objects.create(season=season, number=2, title="Дальше", video_asset="media/demo.mp4")
        cls.user = get_user_model().objects.create_user(
            username="viewer", email="viewer@example.invalid", email_verified_at=timezone.now(),
        )
        cls.other = get_user_model().objects.create_user(
            username="other", email="other@example.invalid", email_verified_at=timezone.now(),
        )
        cls.progress_url = reverse("player:progress", args=["anime", 1, 1])

    def test_media_supports_seek_and_reports_invalid_ranges(self):
        url = self.episode.video_source
        metadata = self.client.head(url)
        self.assertEqual(metadata.status_code, 200)
        self.assertEqual(metadata["Accept-Ranges"], "bytes")
        size = int(metadata["Content-Length"])
        chunk = self.client.get(url, headers={"Range": "bytes=4-19"})
        self.assertEqual(chunk.status_code, 206)
        self.assertEqual(chunk["Content-Range"], f"bytes 4-19/{size}")
        self.assertEqual(len(b"".join(chunk.streaming_content)), 16)
        tail = self.client.get(url, headers={"Range": "bytes=-10"})
        self.assertEqual(tail["Content-Range"], f"bytes {size - 10}-{size - 1}/{size}")
        self.assertEqual(len(b"".join(tail.streaming_content)), 10)
        invalid = self.client.get(url, headers={"Range": f"bytes={size}-"})
        self.assertEqual(invalid.status_code, 416)
        self.assertEqual(invalid["Content-Range"], f"bytes */{size}")

    def test_watch_selects_configured_qualities_and_scopes_the_media(self):
        high = EpisodeSource.objects.create(episode=self.episode, track="1", quality=1080, video_asset="media/demo.mp4")
        low = EpisodeSource.objects.create(episode=self.episode, track="1", quality=360, video_asset="media/demo.mp4")
        original = EpisodeSource.objects.create(episode=self.episode, track="3", quality=720, video_asset="media/demo.mp4")

        url = self.episode.get_absolute_url()
        response = self.client.get(url)
        self.assertContains(response, high.video_url_for(self.episode))
        self.assertNotContains(response, "Во всех вариантах используется одно тестовое видео.")
        self.assertContains(self.client.get(url, {"quality": "720"}), low.video_url_for(self.episode))
        self.assertContains(self.client.get(url, {"variant": "3"}), original.video_url_for(self.episode))
        self.assertNotContains(self.client.get(url, {"variant": "3"}), "Качество видео")

        chunk = self.client.get(low.video_url_for(self.episode), headers={"Range": "bytes=4-15"})
        self.assertEqual(chunk.status_code, 206)
        self.assertEqual(len(b"".join(chunk.streaming_content)), 12)
        self.assertEqual(self.client.get(low.video_url_for(self.next_episode)).status_code, 404)

    def test_watch_render_preserves_only_real_episode_title_and_disables_initial_seek(self):
        first = self.client.get(self.episode.get_absolute_url())
        self.assertContains(first, "<h1>Тест — 1 серия: Начало</h1>", html=True)
        self.assertContains(
            first,
            '<input class="video-seek" type="range" min="0" max="0" step="0.01" value="0" '
            'data-seek disabled aria-label="Перемотка">',
            html=True,
        )
        self.next_episode.title = "Серия 2"
        self.next_episode.save(update_fields=["title"])
        placeholder = self.client.get(self.next_episode.get_absolute_url())
        self.assertContains(placeholder, "<h1>Тест — 2 серия</h1>", html=True)

    def test_playback_options_match_html_and_preserve_explicit_auto_quality(self):
        self.client.force_login(self.user)
        self.user.preferences.video_quality = "360"
        self.user.preferences.save()
        low, high = [
            EpisodeSource.objects.create(episode=self.episode, track="1", quality=q, video_asset="media/demo.mp4")
            for q in (360, 1080)
        ]
        url = self.episode.get_absolute_url()
        headers = {"Accept": "application/json"}
        fallback = self.client.get(url, {"quality": "720"}, headers=headers)
        self.assertIn("Accept", fallback["Vary"])
        self.assertEqual(fallback.json()["url"], low.video_url_for(self.episode))
        self.assertIn('value="360" selected', fallback.json()["options"])
        auto = self.client.get(url, {"quality": "auto"}, headers=headers).json()
        self.assertEqual(auto["url"], high.video_url_for(self.episode))
        self.assertIn("quality=auto", auto["suffix"])
        self.assertContains(self.client.get(url + auto["suffix"]), high.video_url_for(self.episode))

    def test_watch_and_detail_share_favorite_state(self):
        self.client.force_login(self.user)
        anime = self.episode.season.anime
        watch = self.episode.get_absolute_url() + "?variant=3"
        favorite = reverse("anime:favorite", args=[anime.slug])
        inactive = self.client.get(watch)
        self.assertContains(inactive, 'aria-pressed="false"')
        self.assertContains(inactive, 'src="/static/icons/ui/favorite.svg"')
        self.assertNotContains(inactive, 'src="/static/icons/ui/heart-active.svg"')

        self.assertRedirects(self.client.post(favorite, {"action": "add", "next": watch}), watch)
        active = self.client.get(watch)
        self.assertContains(active, 'aria-pressed="true"')
        self.assertContains(active, 'src="/static/icons/ui/heart-active.svg"')
        self.assertContains(self.client.get(anime.get_absolute_url()), 'src="/static/icons/ui/heart-active.svg"')

        self.assertRedirects(self.client.post(favorite, {"action": "remove", "next": watch}), watch)
        inactive_again = self.client.get(watch)
        self.assertNotContains(inactive_again, 'src="/static/icons/ui/heart-active.svg"')
        self.assertContains(inactive_again, 'aria-pressed="false"')

    def test_favorite_fetch_returns_saved_state_without_redirecting(self):
        self.client.force_login(self.user)
        anime = self.episode.season.anime
        url = reverse("anime:favorite", args=[anime.slug])
        for page in (self.episode.get_absolute_url(), anime.get_absolute_url()):
            self.assertContains(self.client.get(page), "data-favorite-form")
        for action in ("add", "add", "remove", "remove"):
            response = self.client.post(url, {
                "action": action, "next": self.episode.get_absolute_url(),
            }, headers={"Accept": "application/json"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"is_favorite": action == "add"})
            self.assertEqual(Favorite.objects.filter(user=self.user, anime=anime).exists(), action == "add")

    def test_favorite_fetch_still_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        url = reverse("anime:favorite", args=["anime"])
        response = client.post(url, {"action": "add"}, headers={"Accept": "application/json"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Favorite.objects.exists())

    def test_player_uses_and_updates_authenticated_preferences(self):
        original = EpisodeSource.objects.create(episode=self.episode, track="3", quality=360, video_asset="media/demo.mp4")
        EpisodeSource.objects.create(episode=self.episode, track="3", quality=1080, video_asset="media/demo.mp4")
        EpisodeSource.objects.create(episode=self.episode, track="1", quality=360, video_asset="media/demo.mp4")
        self.user.preferences.audio_track = "3"
        self.user.preferences.video_quality = "360"
        self.user.preferences.skip_segments = True
        self.user.preferences.save()
        url = reverse("player:preferences")
        self.assertEqual(self.client.post(url, {"autoplay": False}, content_type="application/json").status_code, 401)

        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(url, {"autoplay": False}, content_type="application/json").status_code, 403)
        self.client.force_login(self.user)
        watch = self.episode.get_absolute_url()
        response = self.client.get(watch)
        self.assertContains(response, original.video_url_for(self.episode))
        self.assertTrue(response.context["skip_segments"])
        self.assertEqual(self.client.post(url, {"skip_segments": "false"}, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, {"audio_track": "1"}, content_type="application/json").status_code, 400)
        updated = self.client.post(url, {"autoplay": False, "skip_segments": False}, content_type="application/json")
        self.assertEqual(updated.status_code, 200)
        response = self.client.get(watch)
        self.assertFalse(response.context["autoplay"])
        self.assertFalse(response.context["skip_segments"])

    def test_progress_rejects_guests_bad_input_and_requests_without_csrf(self):
        payload = {"position": 10, "duration": 24}
        self.assertEqual(self.client.post(self.progress_url, payload, content_type="application/json").status_code, 401)
        strict_client = Client(enforce_csrf_checks=True)
        strict_client.force_login(self.user)
        self.assertEqual(strict_client.post(self.progress_url, payload, content_type="application/json").status_code, 403)
        self.client.force_login(self.user)
        for position in [-2, 30, "10", False]:
            response = self.client.post(self.progress_url, {"position": position, "duration": 24}, content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assertFalse(WatchProgress.objects.exists())

    def test_progress_tracks_multiple_updates_and_resumes_per_account(self):
        self.client.force_login(self.user)
        for position in (2.5, 9.1, 23.7):
            response = self.client.post(self.progress_url, {
                "position": position, "duration": 24,
            }, content_type="application/json")
            self.assertEqual(response.status_code, 200)
        self.assertEqual(WatchProgress.objects.count(), 1)
        row = WatchProgress.objects.get()
        self.assertEqual(row.position, 23)
        self.assertTrue(row.completed)
        response = self.client.get(self.episode.get_absolute_url(), {"variant": "3"})
        self.assertEqual(response.context["next_episode"], self.next_episode)
        self.assertEqual(response.context["variant"], "3")
        self.assertEqual(response.context["progress"], row)
        overview = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(overview, self.episode.season.anime.title)
        self.assertEqual(list(overview.context["history_items"]), [row])
        history = self.client.get(reverse("accounts:history"), {"q": "начало"})
        self.assertEqual(list(history.context["page_obj"]), [row])
        self.client.force_login(self.other)
        response = self.client.get(self.episode.get_absolute_url())
        self.assertIsNone(response.context["progress"])
