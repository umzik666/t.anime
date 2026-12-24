"""Optional Chrome regression test. Install playwright, then run manage.py test tests.browser_player."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.anime.models import Anime, Episode, EpisodeSource, Season


class PlaybackTests(StaticLiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="viewer", email="viewer@example.invalid", email_verified_at=timezone.now(),
            password="local-test-password",
        )
        self.anime = Anime.objects.create(slug="test", title="Тест", year=2024, rating="8.00")
        season = Season.objects.create(anime=self.anime, number=1)
        self.episode = Episode.objects.create(season=season, number=1, title="Серия", video_asset="media/demo.mp4")
        self.watch = self.live_server_url + self.episode.get_absolute_url()

    def open_chrome(self):
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(channel="chrome")
        self.addCleanup(browser.close)
        page = browser.new_page()
        page.set_default_timeout(8000)
        return page

    def play(self, page, url):
        page.goto(url)
        page.locator("[data-play]:visible").first.click()
        page.wait_for_function("document.querySelector('video').currentTime > 0")
        return page.locator("video").element_handle()

    def test_favorite_does_not_interrupt_playback(self):
        self.client.force_login(self.user)
        session = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        page = self.open_chrome()
        page.context.add_cookies([{
            "name": settings.SESSION_COOKIE_NAME, "value": session, "url": self.live_server_url,
        }])
        for url in (self.watch + "?variant=3", self.live_server_url + self.anime.get_absolute_url()):
            with self.subTest(url=url):
                video = self.play(page, url)
                video.evaluate("v => v.addEventListener('pause', () => v.dataset.paused = 'yes')")
                button = page.locator("[data-favorite-form] button")
                for active in (True, False):
                    position = video.evaluate("v => v.currentTime")
                    button.click()
                    expect(button).to_have_attribute("aria-pressed", str(active).lower())
                    page.wait_for_function("t => document.querySelector('video').currentTime > t", arg=position)
                    self.assertTrue(video.evaluate("v => v.isConnected && !v.paused && !v.dataset.paused"))
                page.route("**/favorite/", lambda route: route.abort(), times=1)
                button.click()
                expect(page.locator("p[data-save-status]")).to_contain_text("Не удалось сохранить")
                expect(button).to_have_attribute("aria-pressed", "false")
                self.assertTrue(video.evaluate("v => v.isConnected && !v.paused && !v.dataset.paused"))

    def test_guest_can_resume_after_login(self):
        page = self.open_chrome()
        video = self.play(page, self.watch + "?variant=3")
        video.evaluate("v => { v.currentTime = 5 }")
        page.locator(".watch-favorite").click()
        expect(page.locator("#save-anime")).to_be_visible()
        self.assertFalse(video.evaluate("v => v.paused"))
        page.locator("[data-save-login]").click()
        page.fill("[name=identifier]", self.user.email)
        page.fill("[name=password]", "local-test-password")
        page.locator(".auth-form button[type=submit]").click()
        expect(page.locator("[data-favorite-form]")).to_be_visible()
        page.wait_for_function("document.querySelector('video').currentTime >= 4.9")

    def test_captions_do_not_restart_the_demo_video(self):
        page = self.open_chrome()
        video = self.play(page, self.watch + "?variant=3")
        video.evaluate("v => { v.currentTime = 5; v.playbackRate = 1.25 }")
        page.locator("[data-playback-option][href*='variant=2']").click()
        page.wait_for_function("document.querySelector('video').textTracks[0]?.mode === 'showing'")
        self.assertTrue(video.evaluate("v => v.isConnected && v.currentTime >= 5 && !v.paused && v.playbackRate === 1.25"))
        page.locator(".episode-card.selected").click()
        self.assertTrue(video.evaluate("v => v.isConnected && v.currentTime >= 5 && !v.paused"))

    def test_quality_switch_keeps_position_and_player(self):
        for quality in (360, 1080):
            EpisodeSource.objects.create(episode=self.episode, track="1", quality=quality, video_asset="media/demo.mp4")
        page = self.open_chrome()
        video = self.play(page, self.watch)
        video.evaluate("v => { v.currentTime = 6; v.playbackRate = 1.5; v.volume = 0.4 }")
        page.select_option("[name=quality]", "360")
        expect(page.locator(".video-resolution")).to_have_text("360p")
        page.wait_for_function("document.querySelector('video').currentTime > 6")
        self.assertTrue(video.evaluate("v => v.isConnected && !v.paused && v.volume === 0.4 && v.playbackRate === 1.5"))
        page.route("**/video/*/", lambda route: route.fulfill(status=404), times=1)
        page.select_option("[name=quality]", "1080")
        expect(page.locator("[data-video-status]")).to_contain_text("Не удалось переключить")
        expect(page.locator("[name=quality]")).to_have_value("360")
        self.assertTrue(video.evaluate("v => v.isConnected && !v.paused"))
