from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.minigames.models import GameDuel, GameQuestion, GameRun, GameScore


class QuizTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            email="player@example.invalid", username="player", email_verified_at=timezone.now(),
        )
        GameQuestion.objects.create(prompt="Выберите тайтл.", options=["Фрирен", "Дандадан"], correct_index=0)

    def test_guest_can_play_without_public_leaderboard_entry(self):
        self.client.post(reverse("minigames:start"), {"difficulty": "standard"})
        self.client.post(reverse("minigames:answer"), {"round": 0, "answer": 0})
        self.client.post(reverse("minigames:next"), {"round": 0})
        run = GameRun.objects.get(user__isnull=True)
        self.assertTrue(run.completed)
        self.assertFalse(GameScore.objects.exists())

    def test_save_score_once_and_reject_stale_submission(self):
        self.client.force_login(self.user)
        self.client.post(reverse("minigames:start"), {"difficulty": "standard"})
        self.client.post(reverse("minigames:answer"), {"round": 1, "answer": 0})
        run = GameRun.objects.get(user=self.user)
        self.assertFalse(run.answered)
        self.client.post(reverse("minigames:answer"), {"round": 0, "answer": 0})
        for _ in range(2):
            self.client.post(reverse("minigames:next"), {"round": 0})
        self.assertEqual(GameScore.objects.count(), 1)
        score = GameScore.objects.get()
        self.assertEqual(score.correct, 1)
        self.assertGreaterEqual(score.score, 50)

    def start_duel(self, client, difficulty="standard"):
        client.post(reverse("minigames:start"), {"difficulty": difficulty, "mode": "duel"})
        return GameRun.objects.get(pk=client.session["quiz_run"])

    def status(self, client):
        return client.get(reverse("minigames:duel_status")).json()

    def test_guests_match_share_questions_and_see_only_their_result(self):
        other = Client()
        outsider = Client()
        first = self.start_duel(self.client)
        self.assertEqual(self.status(self.client), {"phase": "waiting"})
        self.assertEqual(self.start_duel(self.client).pk, first.pk)
        self.assertContains(self.client.get(reverse("minigames:index")), "Ищем соперника")

        answer = reverse("minigames:answer")
        self.client.post(answer, {"round": 0, "answer": 0})
        first.refresh_from_db()
        self.assertFalse(first.answered)

        second = self.start_duel(other)
        first.refresh_from_db()
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(first.duel_id, second.duel_id)
        self.assertEqual(first.question_ids, second.question_ids)
        self.assertEqual(first.round_started_at, second.round_started_at)
        self.assertEqual(self.status(self.client)["phase"], "playing")
        self.assertEqual(self.status(outsider), {"phase": "idle"})
        self.assertContains(self.client.get(reverse("minigames:index")), "Название аниме")

        self.client.post(answer, {"round": 0, "manual_answer": "  ФРИРЕН!  "})
        self.client.post(reverse("minigames:next"), {"round": 0})
        self.assertEqual(self.status(self.client)["phase"], "waiting_result")
        self.assertNotIn("opponent_score", self.status(other))

        other.post(answer, {"round": 0, "answer": 0, "skip": 1})
        other.post(reverse("minigames:next"), {"round": 0})
        own_result = self.status(self.client)
        other_result = self.status(other)
        self.assertEqual(own_result["outcome"], "win")
        self.assertEqual(other_result["outcome"], "loss")
        self.assertEqual(own_result["opponent_score"], 0)
        self.assertGreaterEqual(other_result["opponent_score"], 50)
        self.assertContains(self.client.get(reverse("minigames:index")), "Вы победили")
        self.assertFalse(GameScore.objects.exists())

    def test_difficulty_queue_timeout_and_cancel(self):
        first = self.start_duel(self.client, "easy")
        waiting_elsewhere = self.start_duel(Client(), "hard")
        self.assertNotEqual(first.duel_id, waiting_elsewhere.duel_id)
        GameDuel.objects.filter(pk=first.duel_id).update(created_at=timezone.now() - timedelta(minutes=3))
        self.assertEqual(self.status(self.client)["phase"], "search_expired")
        second_client = Client()
        second = self.start_duel(second_client, "easy")
        self.assertNotEqual(first.duel_id, second.duel_id)

        match = self.start_duel(self.client, "easy")
        self.assertEqual(match.duel_id, second.duel_id)
        second_client.post(reverse("minigames:duel_cancel"))
        self.assertEqual(self.status(second_client)["phase"], "cancelled")
        self.assertEqual(self.status(self.client)["phase"], "opponent_left")
        self.client.post(reverse("minigames:answer"), {"round": 0, "answer": 0})
        match.refresh_from_db()
        self.assertFalse(match.answered)

    def test_same_account_cannot_match_itself(self):
        other_browser = Client()
        self.client.force_login(self.user)
        other_browser.force_login(self.user)
        first = self.start_duel(self.client)
        second = self.start_duel(other_browser)
        self.assertNotEqual(first.duel_id, second.duel_id)
        self.assertEqual(self.status(self.client)["phase"], "waiting")
        self.assertEqual(self.status(other_browser)["phase"], "waiting")
