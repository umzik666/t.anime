from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.minigames.models import GameQuestion, GameRoom, GameRun, GameScore


class GameRoomTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.question = GameQuestion.objects.create(prompt="Подсказка", answer="Фрирен")
        cls.user = get_user_model().objects.create_user(
            email="room@example.invalid", username="player", email_verified_at=timezone.now(),
        )

    def setUp(self):
        self.host, self.guest = self.client, Client()
        self.post(self.host, "start", mode="create")
        self.room = GameRoom.objects.get()
        self.post(self.guest, "start", mode="join", code=self.status(self.host)["code"])

    def post(self, client, action, **data):
        return client.post(reverse(f"minigames:{action}"), {"run": client.session.get("quiz_run", ""), **data})

    def status(self, client):
        return client.get(reverse("minigames:room_status")).json()

    def run_for(self, client):
        return GameRun.objects.get(pk=client.session["quiz_run"])

    def at(self, seconds):
        return patch("django.utils.timezone.now", return_value=self.room.started_at + timedelta(seconds=seconds))

    def begin(self):
        self.post(self.host, "begin")
        self.room.refresh_from_db()

    def test_create_join_transfer_host_and_leave(self):
        self.assertRegex(self.room.code, r"^[0-9]{6}$")
        self.assertEqual(self.status(Client()), {"phase": "idle"})
        state = self.status(self.guest)
        self.assertEqual(state["phase"], "lobby")
        self.assertFalse(state["host"])
        self.assertEqual(len({p["name"] for p in state["players"]}), 2)
        self.post(self.guest, "begin")
        self.assertEqual(self.status(self.host)["phase"], "lobby")
        self.post(self.host, "leave")
        self.assertTrue(self.status(self.guest)["host"])
        self.assertEqual(self.status(self.host), {"phase": "idle"})
        self.post(self.guest, "begin")
        self.assertEqual(self.status(self.guest)["phase"], "countdown")

    def test_code_validation_capacity_and_duplicate_account(self):
        stranger = Client()
        for code in ("123", "abcdef", "000000"):
            response = self.post(stranger, "start", mode="join", code=code)
            self.assertNotIn("quiz_run", stranger.session)
            self.assertRedirects(response, reverse("minigames:index") + "?friends=1", fetch_redirect_response=False)
        self.assertContains(stranger.get(response.url), "Комната не найдена")
        for client in (Client(), Client()):
            client.force_login(self.user)
            self.post(client, "start", mode="join", code=self.room.code)
        self.assertEqual(self.room.runs.count(), 3)
        for _ in range(7):
            self.post(Client(), "start", mode="join", code=self.room.code)
        response = self.post(stranger, "start", mode="join", code=self.room.code)
        self.assertContains(stranger.get(response.url), "Все места заняты")
        self.assertEqual(self.room.runs.count(), 10)
        self.assertEqual(len({p["name"] for p in self.status(self.host)["players"]}), 10)

    def test_shared_questions_countdown_locked_answers_and_timing(self):
        self.begin()
        self.assertEqual(self.run_for(self.guest).question_ids, self.run_for(self.host).question_ids)
        self.assertEqual(self.run_for(self.guest).round_started_at, self.room.started_at)
        self.post(self.host, "answer", round=0, manual_answer="Фрирен")
        self.assertFalse(self.run_for(self.host).answered)
        late = Client()
        self.post(late, "start", mode="join", code=self.room.code)
        self.assertNotIn("quiz_run", late.session)
        with self.at(8):
            self.assertEqual(self.status(self.guest)["phase"], "playing")
            self.assertNotContains(self.guest.get(reverse("minigames:index")), "Фрирен")
            self.post(self.guest, "answer", round=0, manual_answer="  ")
            self.assertFalse(self.run_for(self.guest).answered)
            self.post(self.guest, "answer", round=0, manual_answer=" фрирен! ")
            self.post(self.guest, "answer", round=0, manual_answer="Фрирен")
            self.assertEqual(self.run_for(self.guest).score, 800)
            self.assertEqual(self.status(self.guest)["place"], 1)
            self.assertContains(self.guest.get(reverse("minigames:index")), "Верно! +800 баллов")
            self.assertNotContains(self.host.get(reverse("minigames:index")), "Фрирен")
            self.post(self.host, "next", round=0)
            self.assertFalse(self.run_for(self.host).completed)
        with self.at(20):
            self.post(self.host, "answer", round=0, manual_answer="Фрирен")
            self.assertContains(self.host.get(reverse("minigames:index")), "Время вышло")
            self.assertEqual(self.run_for(self.host).score, 0)
        with self.at(27):
            self.assertEqual(self.status(self.guest)["phase"], "finished")
            self.assertContains(self.guest.get(reverse("minigames:index")), "Вы победили!")
            self.assertContains(self.host.get(reverse("minigames:index")), "Вы проиграли")
            self.assertFalse(GameScore.objects.exists())
            guest_number = self.run_for(self.guest).guest_number
            self.post(self.host, "return")
            self.post(self.guest, "again")
            self.assertEqual(self.status(self.host)["code"], self.status(self.guest)["code"])
            self.assertNotEqual(self.run_for(self.host).room, self.room)
            self.assertEqual(self.run_for(self.guest).guest_number, guest_number)
            self.assertEqual(self.run_for(self.guest).score, 0)

    def test_deactivated_question_can_be_skipped_in_solo_mode(self):
        solo = Client()
        self.post(solo, "start", mode="solo")
        self.question.active = False
        self.question.save()
        self.assertContains(solo.get(reverse("minigames:index")), "Пропустить")
        self.post(solo, "answer", round=0, skip="1")
        self.assertContains(solo.get(reverse("minigames:index")), "Итоги игры")
        self.post(solo, "next", round=0)
        self.assertTrue(self.run_for(solo).completed)

    def test_repeat_and_stale_submissions_do_not_extend_or_skip_rounds(self):
        GameQuestion.objects.create(prompt="Подсказка 2", answer="Фрирен")
        self.begin()
        with self.at(4):
            for client in (self.guest, self.host):
                self.post(client, "answer", round=0, manual_answer="Фрирен")
            self.post(self.guest, "next", round=0)
            self.assertEqual(self.run_for(self.host).round_number, 0)
            self.post(self.host, "next", round=0)
            self.assertEqual(self.run_for(self.guest).round_number, 1)
        with self.at(12):
            self.post(self.host, "answer", round=0, manual_answer="Фрирен")
            self.post(self.host, "repeat", round=1)
            run = self.run_for(self.host)
            self.assertFalse(run.answered)
            self.assertEqual(run.score, 898)
            self.assertEqual(run.replay_cost, 2)
            self.assertEqual(run.round_started_at, self.room.started_at + timedelta(seconds=4))
            self.assertEqual(self.status(self.guest)["place"], 1)

    def test_automatic_progress_and_one_score_per_account(self):
        signed_in = Client()
        signed_in.force_login(self.user)
        self.post(signed_in, "start", mode="join", code=self.room.code)
        for i in range(12):
            GameQuestion.objects.create(prompt=f"Вопрос {i}", answer="Фрирен")
        self.begin()
        self.assertEqual(len(set(self.run_for(signed_in).question_ids)), 10)
        with self.at(1):
            self.post(signed_in, "answer", round=0, manual_answer="Фрирен")
        with self.at(80):
            self.assertEqual(self.status(signed_in)["round"], 3)
        with self.at(270):
            self.assertEqual(self.status(signed_in)["phase"], "finished")
            self.assertEqual(self.status(self.host)["phase"], "finished")
            self.assertEqual(GameScore.objects.count(), 1)
            self.assertEqual(GameScore.objects.get(user=self.user).score, 975)

    def test_clip_is_audio_only_until_reveal(self):
        self.question.clip = "quiz/opening.mp4"
        self.question.save()
        self.begin()
        with self.at(5):
            page = self.host.get(reverse("minigames:index"))
            self.assertContains(page, "Видеоряд скрыт до ответа")
            self.assertNotContains(page, "<video")
            self.post(self.host, "answer", round=0, manual_answer="Ответ")
            page = self.host.get(reverse("minigames:index"))
            self.assertContains(page, "<video")
            self.assertContains(page, "Неверный ответ")
