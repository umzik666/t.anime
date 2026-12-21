import random
from math import ceil
from unicodedata import normalize

from .models import Difficulty, GameQuestion, GameScore


ROUND_LIMITS = {Difficulty.EASY: 30, Difficulty.STANDARD: 20, Difficulty.HARD: 12}
ROUND_COUNT = 10
ANSWER_POINTS = 500
SPEED_POINTS = 25

TITLE_ALIASES = {
    "delicious-in-dungeon": ("Delicious in Dungeon",),
    "apothecary-diaries": ("The Apothecary Diaries",),
    "kaiju-8": ("Kaiju No. 8", "Kaiju 8", "Кайдзю номер 8"),
    "blue-box": ("Blue Box",),
    "hunter-x-hunter-2011": ("Hunter x Hunter", "Охотник х Охотник", "Охотник Охотник"),
    "vinland-saga-2": ("Vinland Saga", "Сага о Винланде"),
}


def pick_questions(difficulty=None):
    questions = GameQuestion.objects.filter(active=True).exclude(answer="")
    if difficulty and questions.filter(difficulty=difficulty).exists():
        questions = questions.filter(difficulty=difficulty)
    clips, clues = [], []
    for pk, clip in questions.values_list("pk", "clip"):
        (clips if clip else clues).append(pk)
    selected = random.sample(clips, min(ROUND_COUNT, len(clips)))
    selected.extend(random.sample(clues, min(ROUND_COUNT - len(selected), len(clues))))
    random.shuffle(selected)
    return selected


def round_question(run):
    if run.round_number >= len(run.question_ids):
        return None
    return GameQuestion.objects.select_related("anime").exclude(answer="").filter(
        pk=run.question_ids[run.round_number], active=True,
    ).first()


def normalized_title(title):
    normalized = normalize("NFKC", title).casefold().replace("ё", "е")
    return "".join(character for character in normalized if character.isalnum())


def accepted_answer(question, title):
    candidates = [question.answer]
    if question.anime:
        anime = question.anime
        candidates.extend([anime.title, anime.short_title, anime.original_title])
        candidates.extend(anime.original_title.split(" / "))
        candidates.extend(TITLE_ALIASES.get(anime.slug, ()))
    guess = normalized_title(title)
    return bool(guess) and any(guess == normalized_title(candidate) for candidate in candidates)


def remaining_seconds(run, now):
    elapsed = (now - run.round_started_at).total_seconds()
    limit = ROUND_LIMITS[run.difficulty]
    return max(0, min(limit, ceil(limit - elapsed)))


def speed_bonus(run):
    if not run.answer_correct or run.answer_seconds is None:
        return 0
    return (ROUND_LIMITS[run.difficulty] - run.answer_seconds) * SPEED_POINTS


def answer_round(run, now, question=None, title=""):
    remaining = remaining_seconds(run, now)
    run.answered = True
    run.answer_seconds = ROUND_LIMITS[run.difficulty] - remaining if remaining and title else None
    run.answer_correct = bool(remaining and question and accepted_answer(question, title))
    if run.answer_correct:
        run.correct += 1
        run.combo += 1
        run.score += ANSWER_POINTS + speed_bonus(run)
    else:
        run.combo = 0
    run.save(update_fields=["answered", "answer_correct", "answer_seconds", "correct", "combo", "score"])


def replay(run):
    cost = min(2, run.score)
    run.score -= cost
    run.replay_cost += cost
    run.save(update_fields=["score", "replay_cost"])


def finish_run(run):
    run.completed = True
    run.save(update_fields=["completed"])
    if run.user_id:
        GameScore.objects.get_or_create(run=run, defaults={
            "user_id": run.user_id, "score": run.score, "correct": run.correct,
            "rounds": len(run.question_ids), "difficulty": run.difficulty,
        })


def next_round(run, start):
    run.round_number += 1
    run.answered = False
    run.answer_correct = run.answer_seconds = run.previous_place = None
    run.round_started_at = start
    run.save(update_fields=[
        "round_number", "answered", "answer_correct", "answer_seconds", "previous_place", "round_started_at",
    ])
