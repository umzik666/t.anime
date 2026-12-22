import re
from datetime import UTC, datetime, timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pyotp
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.sessions.models import Session
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from PIL import Image

from apps.accounts.models import EmailChallenge, LoginHistory, UserSession
from apps.anime.models import Genre


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class AccountFlowTests(TestCase):
    password = "flame-ladder-77!east"
    new_password = "paper-moon-86!west"

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="viewer",
            email="viewer@example.invalid",
            password=cls.password,
            email_verified_at=timezone.now(),
        )

    def last_code(self, recipient):
        message = mail.outbox[-1]
        self.assertEqual(message.to, [recipient])
        code = re.search(r"\b[0-9]{6}\b", message.body)
        self.assertIsNotNone(code)
        return code.group(0)

    def login(self, **fields):
        return self.client.post(reverse("accounts:login"), {
            "identifier": self.user.email,
            "password": self.password,
            **fields,
        })

    def test_header_shows_login_buttons_after_logout_on_every_page(self):
        pages = [reverse("core:home"), reverse("anime:catalog"), reverse("anime:genres"), reverse("minigames:index")]
        self.client.force_login(self.user)
        for url in pages:
            response = self.client.get(url)
            self.assertNotContains(response, "header-register", msg_prefix=url)
            self.assertContains(response, reverse("accounts:dashboard"), msg_prefix=url)
        self.client.post(reverse("accounts:logout"))
        for url in pages:
            response = self.client.get(url)
            self.assertContains(response, "header-login", msg_prefix=url)
            self.assertContains(response, "header-register", msg_prefix=url)

    def test_registration_activates_only_after_mailbox_verification(self):
        recipient = "new-reader@example.invalid"
        registration = self.client.post(reverse("accounts:register"), {
            "username": "new_reader",
            "email": recipient.upper(),
            "password1": self.password,
            "password2": self.password,
            "terms": "on",
        })
        verify = reverse("accounts:verify_email")
        self.assertRedirects(registration, verify, fetch_redirect_response=False)
        user = get_user_model().objects.get(username="new_reader")
        self.assertEqual(user.email, recipient)
        self.assertFalse(user.is_active)
        self.assertNotEqual(user.password, self.password)
        code = self.last_code(recipient)
        challenge = EmailChallenge.objects.get(user=user, purpose=EmailChallenge.Purpose.REGISTER)
        self.assertNotEqual(challenge.code_hash, code)

        stranger = Client()
        self.assertRedirects(
            stranger.post(verify, {"code": code}),
            reverse("accounts:register"),
            fetch_redirect_response=False,
        )
        login_url = reverse("accounts:login")
        refused = stranger.post(login_url, {"identifier": recipient, "password": "incorrect"})
        self.assertEqual(refused.status_code, 200)
        self.assertNotIn("email_code_register", stranger.session)
        resume = stranger.post(login_url, {"identifier": recipient, "password": self.password})
        self.assertRedirects(resume, verify, fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, stranger.session)

        wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
        result = self.client.post(verify, {"code": wrong_code})
        self.assertTrue(result.context["form"].has_error("code"))
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertNotIn(SESSION_KEY, self.client.session)

        result = self.client.post(verify, {"code": code})
        self.assertRedirects(result, reverse("accounts:registered"), fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.email_verified_at)
        self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))
        self.assertTrue(LoginHistory.objects.filter(user=user).exists())
        self.assertTrue(UserSession.objects.filter(user=user, session_id=self.client.session.session_key).exists())

    def test_password_reset_requires_correct_session_code_and_consumes_it(self):
        start = reverse("accounts:password_reset")
        verify = reverse("accounts:password_reset_code")
        update = reverse("accounts:password_reset_new")
        self.assertRedirects(self.client.post(start, {"email": self.user.email}), verify, fetch_redirect_response=False)
        code = self.last_code(self.user.email)

        fields = {"new_password1": self.new_password, "new_password2": self.new_password}
        self.assertRedirects(self.client.post(update, fields), start, fetch_redirect_response=False)
        wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
        self.assertTrue(self.client.post(verify, {"code": wrong_code}).context["form"].has_error("code"))
        self.assertRedirects(self.client.post(verify, {"code": code}), update, fetch_redirect_response=False)
        response = self.client.post(update, fields)
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertFalse(EmailChallenge.objects.filter(user=self.user, purpose=EmailChallenge.Purpose.RESET).exists())
        self.assertRedirects(self.client.post(update, fields), start, fetch_redirect_response=False)

        self.assertEqual(self.login().status_code, 200)
        self.assertNotIn(SESSION_KEY, self.client.session)
        response = self.login(password=self.new_password, next="https://example.invalid/")
        self.assertRedirects(response, reverse("accounts:dashboard"), fetch_redirect_response=False)

    def test_login_throttle_blocks_correct_password_after_repeated_failures(self):
        login_url = reverse("accounts:login")
        strict_client = Client(enforce_csrf_checks=True)
        self.assertEqual(strict_client.post(login_url, {"identifier": self.user.email}).status_code, 403)
        for _ in range(6):
            self.assertEqual(self.login(password="incorrect").status_code, 200)
        blocked = self.login()
        self.assertContains(blocked, "Слишком много попыток.")
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_case_insensitive_cyrillic_login_with_long_password(self):
        password = self.password * 10
        user = get_user_model().objects.create_user(
            username="Зритель", email="cyrillic@example.invalid", password=password,
        )
        response = self.client.post(reverse("accounts:login"), {
            "identifier": "зритель", "password": password,
        })
        self.assertRedirects(response, reverse("accounts:dashboard"), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))

    def test_a_second_registration_code_cannot_sign_in_after_activation(self):
        email = "pending@example.invalid"
        register = reverse("accounts:register")
        verify = reverse("accounts:verify_email")
        self.client.post(register, {
            "username": "pending_viewer", "email": email,
            "password1": self.password, "password2": self.password, "terms": "on",
        })
        first_code = self.last_code(email)
        second_device = Client()
        with patch("apps.accounts.auth_views.timezone.now", return_value=timezone.now() + timedelta(seconds=46)):
            self.assertRedirects(second_device.post(reverse("accounts:login"), {
                "identifier": email, "password": self.password,
            }), verify, fetch_redirect_response=False)
        second_code = self.last_code(email)
        self.assertRedirects(self.client.post(verify, {"code": first_code}),
                             reverse("accounts:registered"), fetch_redirect_response=False)
        self.assertRedirects(second_device.post(verify, {"code": second_code}),
                             reverse("accounts:login"), fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, second_device.session)

    def test_session_revocation_keeps_current_and_other_users_sessions(self):
        self.client.force_login(self.user)
        second_device = Client()
        second_device.force_login(self.user)
        other = get_user_model().objects.create_user(username="other_reader", email="other@example.invalid")
        stranger = Client()
        stranger.force_login(other)
        stranger_session = UserSession.objects.get(user=other)

        self.client.post(reverse("accounts:revoke_session", args=[stranger_session.pk]))
        self.assertEqual(stranger.session[SESSION_KEY], str(other.pk))
        revoke_url = reverse("accounts:revoke_sessions")
        confirm = self.client.get(reverse("accounts:security"))
        self.assertContains(confirm, 'type="button" data-open-dialog="revoke-other-sessions"')
        self.assertContains(confirm, f'action="{revoke_url}"', count=1)
        dialog = confirm.content.decode().split('id="revoke-other-sessions"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn(f'<form method="post" action="{revoke_url}"', dialog)
        self.assertIn("data-close-dialog autofocus", dialog)
        self.assertTrue(Session.objects.filter(pk=second_device.cookies["sessionid"].value).exists())

        self.client.post(revoke_url)
        self.assertFalse(Session.objects.filter(pk=second_device.cookies["sessionid"].value).exists())
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_account_nav_only_on_own_public_profile(self):
        url = reverse("accounts:public_profile", args=[self.user.username])
        self.client.force_login(self.user)
        own = self.client.get(url)
        self.assertContains(own, 'aria-label="Навигация аккаунта"')
        self.assertContains(own, 'aria-current="page"', count=1)
        self.assertContains(own, "На сайте с " + date_format(timezone.localtime(self.user.date_joined), "E Y"))

        visitor = get_user_model().objects.create_user(username="guest_viewer", email="guest@example.invalid")
        self.client.force_login(visitor)
        other = self.client.get(url)
        self.assertEqual(other.status_code, 200)
        self.assertNotContains(other, 'aria-label="Навигация аккаунта"')
        self.assertNotContains(other, "Мой профиль")

    def test_profile_edits_username_and_respects_public_visibility_preferences(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:profile"), {
            "username": "Новый_зритель", "display_name": "Новый зритель",
            "public": "on", "show_online": "on",
        })
        self.assertRedirects(response, reverse("accounts:profile"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "Новый_зритель")
        self.assertFalse(self.user.profile.show_join_date)
        public = Client().get(reverse("accounts:public_profile", args=["новый_зритель"]))
        self.assertContains(public, "Новый зритель")
        self.assertContains(public, "Онлайн")
        self.assertNotContains(public, "На сайте с")

    def test_preferences_choose_playback_and_hide_public_tabs(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:settings"), {
            "language": "ru", "date_format": "d.m.Y", "timezone": "Asia/Bishkek",
            "video_quality": "720", "audio_track": "3", "skip_segments": "on",
            "default_speed": "1", "preferred_formats": ["movie"], "public": "on",
        })
        self.assertRedirects(response, reverse("accounts:settings"), fetch_redirect_response=False)
        self.user.preferences.refresh_from_db()
        self.assertEqual(self.user.preferences.video_quality, "720")
        self.assertEqual(self.user.preferences.audio_track, "3")
        self.assertTrue(self.user.preferences.skip_segments)
        self.assertEqual(self.user.preferences.preferred_formats, ["movie"])
        public = Client().get(reverse("accounts:public_profile", args=[self.user.username]), {"tab": "favorites"})
        self.assertEqual(public.context["tab"], "lists")
        self.assertNotContains(public, "Избранное аниме")
        self.assertNotContains(public, "Рецензии и отзывы")

    def test_profile_uploads_avatar_and_saves_multiple_genres(self):
        self.client.force_login(self.user)
        fantasy = Genre.objects.create(slug="fantasy", title="Фэнтези")
        drama = Genre.objects.create(slug="drama", title="Драма")
        image = BytesIO()
        Image.new("RGB", (8, 8), "white").save(image, format="PNG")
        profile_url = reverse("accounts:profile")
        with TemporaryDirectory() as upload_dir, self.settings(MEDIA_ROOT=upload_dir):
            response = self.client.post(profile_url, {
                "username": self.user.username,
                "public": "on",
                "favorite_genres": [str(fantasy.pk), str(drama.pk)],
                "avatar": SimpleUploadedFile("avatar.png", image.getvalue(), content_type="image/png"),
            })
            self.assertRedirects(response, profile_url, fetch_redirect_response=False)
            self.user.profile.refresh_from_db()
            self.assertSetEqual(set(self.user.profile.favorite_genres.all()), {fantasy, drama})
            with self.user.profile.avatar.open("rb") as avatar:
                with Image.open(avatar) as saved_image:
                    self.assertEqual(saved_image.format, "WEBP")
                    self.assertEqual(saved_image.size, (8, 8))
            saved_url = self.user.profile.avatar.url
            invalid_edit = self.client.post(profile_url, {
                "username": "имя с пробелами",
                "phone": "123",
                "avatar": SimpleUploadedFile("replacement.png", image.getvalue(), content_type="image/png"),
            })
            self.assertTrue(invalid_edit.context["form"].has_error("username"))
            self.assertTrue(invalid_edit.context["form"].has_error("phone"))
            self.assertContains(invalid_edit, saved_url)
            self.user.profile.refresh_from_db()
            self.assertEqual(self.user.profile.avatar.url, saved_url)

    def test_account_deletion_requires_password_and_removes_sessions(self):
        self.client.force_login(self.user)
        second_device = Client()
        second_device.force_login(self.user)
        url = reverse("accounts:delete_account")
        refused = self.client.post(url, {"password": "incorrect"})
        self.assertTrue(refused.context["form"].has_error("password"))
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

        deleted = self.client.post(url, {"password": self.password}, follow=True)
        self.assertContains(deleted, "Аккаунт удалён")
        self.assertFalse(get_user_model().objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Session.objects.filter(pk=second_device.cookies["sessionid"].value).exists())
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_email_change_waits_for_confirmation_to_new_address(self):
        change = reverse("accounts:email_change")
        confirm = reverse("accounts:email_change_code")
        recipient = "new-address@example.invalid"
        self.client.force_login(self.user)
        refused = self.client.post(change, {"email": recipient, "password": "incorrect"})
        self.assertTrue(refused.context["form"].has_error("password"))
        self.assertEqual(len(mail.outbox), 0)
        response = self.client.post(change, {"email": recipient, "password": self.password})
        self.assertRedirects(response, confirm, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.email, recipient)

        result = self.client.post(confirm, {"code": self.last_code(recipient)})
        self.assertRedirects(result, reverse("accounts:security"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, recipient)
        self.assertIsNotNone(self.user.email_verified_at)

    def test_totp_enrollment_and_login_reject_reused_and_wrong_codes(self):
        setup = reverse("accounts:setup_otp")
        login_code = reverse("accounts:login_otp")
        now = datetime(2026, 12, 12, 9, 30, 15, tzinfo=UTC)
        self.client.force_login(self.user)
        test_seed = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        with (
            patch("apps.accounts.services.timezone.now", return_value=now) as clock,
            patch("apps.accounts.views.pyotp.random_base32", return_value=test_seed),
        ):
            enrollment = self.client.get(setup)
            self.assertIn("no-store", enrollment["Cache-Control"])
            totp = pyotp.TOTP(enrollment.context["secret"])
            code = totp.at(now)
            self.assertRedirects(
                self.client.post(setup, {"code": code}),
                reverse("accounts:security"),
                fetch_redirect_response=False,
            )
            self.client.post(reverse("accounts:logout"))
            self.assertRedirects(self.login(), login_code, fetch_redirect_response=False)
            self.assertNotIn(SESSION_KEY, self.client.session)
            replay = self.client.post(login_code, {"code": code})
            self.assertTrue(replay.context["form"].has_error("code"))

            current = now + timedelta(seconds=30)
            clock.return_value = current
            tolerated_codes = {totp.at(current + timedelta(seconds=offset)) for offset in (-30, 0, 30)}
            wrong = next(f"{number:06d}" for number in range(4) if f"{number:06d}" not in tolerated_codes)
            response = self.client.post(login_code, {"code": wrong})
            self.assertTrue(response.context["form"].has_error("code"))
            self.assertNotIn(SESSION_KEY, self.client.session)
            verified = self.client.post(login_code, {"code": totp.at(current)})
            self.assertRedirects(verified, reverse("accounts:dashboard"), fetch_redirect_response=False)
            self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))
