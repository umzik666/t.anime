from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.anime.models import Anime
from apps.minigames.models import GameDuel, GameQuestion, GameRun, GameScore


class QuizTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            email="player@example.invalid", username="player", email_verified_at=timezone.now(),
        )
        cls.question = GameQuestion.objects.create(prompt="Введите название тайтла.", answer="Фрирен")

    def test_minigame_opens_mode_selector_before_room_entry(self):
        index = reverse("minigames:index")
        page = self.client.get(index)
        self.assertContains(page, "Как будем играть?")
        self.assertContains(page, f'href="{index}?friends=1"')
        self.assertNotContains(page, 'id="room-code"')
        self.assertContains(page, 'name="difficulty" value="standard" checked')

        friends = self.client.get(index + "?friends=1")
        self.assertContains(friends, 'id="room-code"')
        self.assertContains(friends, "Создать комнату")
        self.assertNotContains(friends, "Как будем играть?")
        self.assertContains(friends, f'class="quiz-close" href="{index}"')
        self.assertFalse(GameRun.objects.exists())

        room = self.client.post(reverse("minigames:start"), {"mode": "create"}, follow=True)
        self.assertEqual(room.context["dialog"], "lobby")
        self.assertEqual(self.client.get(index).context["dialog"], "lobby")

        run = self.client.session["quiz_run"]
        left = self.client.post(reverse("minigames:leave"), {"run": run}, follow=True)
        self.assertEqual(left.context["dialog"], "modes")

    def test_friends_after_solo_returns_directly_to_room_entry(self):
        self.client.post(reverse("minigames:start"), {"mode": "solo"})
        run = self.client.session["quiz_run"]
        self.client.post(reverse("minigames:answer"), {"run": run, "round": 0, "skip": 1})
        self.client.post(reverse("minigames:next"), {"run": run, "round": 0})
        self.assertContains(self.client.get(reverse("minigames:index")), 'name="next" value="friends"')
        page = self.client.post(reverse("minigames:leave"), {"run": run, "next": "friends"}, follow=True)
        self.assertEqual(page.context["dialog"], "entry")
        self.assertNotIn("quiz_run", self.client.session)

    def test_guest_can_play_without_public_leaderboard_entry(self):
        self.client.post(reverse("minigames:start"), {"difficulty": "standard"})
        self.client.post(reverse("minigames:answer"), {"round": 0, "manual_answer": "Фрирен"})
        self.client.post(reverse("minigames:next"), {"round": 0})
        run = GameRun.objects.get(user__isnull=True)
        self.assertTrue(run.completed)
        self.assertFalse(GameScore.objects.exists())

    def test_save_score_once_and_reject_stale_submission(self):
        self.client.force_login(self.user)
        self.client.post(reverse("minigames:start"), {"difficulty": "standard"})
        self.client.post(reverse("minigames:answer"), {"round": 1, "manual_answer": "Фрирен"})
        run = GameRun.objects.get(user=self.user)
        self.assertFalse(run.answered)
        self.client.post(reverse("minigames:answer"), {"round": 0, "manual_answer": "Фрирен"})
        for _ in range(2):
            self.client.post(reverse("minigames:next"), {"round": 0})
        self.assertEqual(GameScore.objects.count(), 1)
        score = GameScore.objects.get()
        self.assertEqual(score.correct, 1)
        self.assertGreaterEqual(score.score, 50)

    def test_accepts_typed_answers_regardless_of_case_or_extra_spaces(self):
        self.question.answer = "Стальной алхимик"
        self.question.save(update_fields=["answer"])
        for guess in ("СТАЛЬНОЙ АЛХИМИК", "стальной алхимик", "Стальной алхимик", "  СтАЛЬНОЙ\t  АлХиМиК!  "):
            with self.subTest(guess=guess):
                self.client.post(reverse("minigames:start"))
                response = self.client.post(reverse("minigames:answer"), {"round": 0, "manual_answer": guess}, follow=True)
                run = GameRun.objects.get(pk=self.client.session["quiz_run"])
                self.assertTrue(run.answer_correct)
                self.assertContains(response, "Верно — Стальной алхимик")

    def test_accepts_an_original_title_alias_with_unicode_normalization(self):
        self.question.anime = Anime.objects.create(
            title="Фрирен, провожающая в последний путь",
            original_title="Sousou no Frieren / Frieren: Beyond Journey's End",
            slug="frieren", description="", year=2023, rating="9.00",
        )
        self.question.save(update_fields=["anime"])
        self.client.post(reverse("minigames:start"))
        response = self.client.post(reverse("minigames:answer"), {
            "round": 0, "manual_answer": "ＳＯＵＳＯＵ　ｎｏ ＦＲＩＥＲＥＮ",
        }, follow=True)
        self.assertContains(response, "Верно — Фрирен")

    def test_hides_answer_choices_and_rejects_legacy_index_only_submission(self):
        self.client.post(reverse("minigames:start"))
        page = self.client.get(reverse("minigames:index"))
        self.assertContains(page, 'name="manual_answer"')
        self.assertNotContains(page, 'name="answer"')
        self.assertNotContains(page, "Фрирен")

        answer = reverse("minigames:answer")
        self.client.post(answer, {"round": 0, "answer": 0})
        run = GameRun.objects.get(pk=self.client.session["quiz_run"])
        self.assertFalse(run.answered)
        self.assertEqual(run.score, 0)

        response = self.client.post(answer, {"round": 0, "manual_answer": "ДАНДАДАН"}, follow=True)
        run.refresh_from_db()
        self.assertTrue(run.answered)
        self.assertIs(run.answer_correct, False)
        self.assertEqual(run.correct, 0)
        self.assertContains(response, "Правильный ответ — Фрирен")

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
        self.client.post(answer, {"round": 0, "manual_answer": "Фрирен"})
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

        other.post(answer, {"round": 0, "skip": 1})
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
        self.client.post(reverse("minigames:answer"), {"round": 0, "manual_answer": "Фрирен"})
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
