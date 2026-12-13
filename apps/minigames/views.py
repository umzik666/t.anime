import random
import secrets
from datetime import timedelta
from math import ceil
from unicodedata import normalize

from django.contrib import messages
from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.services import request_ip, reserve_attempt

from .duels import duel_status, enter_queue
from .models import ANSWER_MAX_LENGTH, Difficulty, GameQuestion, GameRun, GameScore


ROUND_LIMITS = {Difficulty.EASY: 30, Difficulty.STANDARD: 20, Difficulty.HARD: 12}


def leaders(difficulty):
    return GameScore.objects.filter(difficulty=difficulty).values("user__username").annotate(
        best=Max("score")
    ).order_by("-best", "user__username")[:10]


def owner_key(request):
    if "quiz_owner" not in request.session:
        request.session["quiz_owner"] = secrets.token_urlsafe(32)
    return request.session["quiz_owner"]


def current_run(request):
    if "quiz_run" not in request.session:
        return None
    query = GameRun.objects.filter(pk=request.session["quiz_run"], owner_key=owner_key(request))
    if request.user.is_authenticated:
        query = query.filter(user=request.user)
    else:
        query = query.filter(user__isnull=True)
    return query.select_related("duel").first()


@require_GET
def index(request):
    run = current_run(request)
    now = timezone.now()
    duel = duel_status(run, now) if run else None
    question = None
    remaining = 0
    difficulty = run.difficulty if run else Difficulty.STANDARD
    can_play = run and not run.completed and not run.abandoned and (not duel or duel["phase"] == "playing")
    if can_play:
        question = round_question(run)
        elapsed = (now - run.round_started_at).total_seconds()
        remaining = max(0, ceil(ROUND_LIMITS[difficulty] - elapsed))
    return render(request, "pages/accounts/quiz.html", {
        "title": "Угадай опенинг", "run": run, "duel": duel, "question": question, "remaining": remaining,
        "missing_question": can_play and not question,
        "leaders": leaders(difficulty), "difficulty": difficulty, "difficulties": Difficulty.choices,
        "correct_answer": question.answer if question and run.answered else "",
        "answer_max_length": ANSWER_MAX_LENGTH,
    })


@require_POST
def start(request):
    difficulty = request.POST.get("difficulty", Difficulty.STANDARD)
    if difficulty not in Difficulty.values:
        difficulty = Difficulty.STANDARD
    if not reserve_attempt("quiz-start", request.user.pk or request_ip(request), limit=25, minutes=10):
        messages.error(request, "Слишком много запусков игры. Попробуйте чуть позже.")
        return redirect("minigames:index")
    ids = list(GameQuestion.objects.filter(active=True, difficulty=difficulty).values_list("pk", flat=True))
    if not ids:
        ids = list(GameQuestion.objects.filter(active=True).values_list("pk", flat=True))
    if not ids:
        messages.info(request, "Вопросы пока не добавлены.")
        return redirect("minigames:index")

    find_opponent = request.POST.get("mode") == "duel"
    current = current_run(request)
    if current and not current.completed:
        state = duel_status(current, timezone.now())
        if find_opponent and current.difficulty == difficulty and state and state["phase"] == "waiting":
            return redirect("minigames:index")
        GameRun.objects.filter(pk=current.pk, completed=False).update(abandoned=True)

    run_data = {
        "owner_key": owner_key(request),
        "user": request.user if request.user.is_authenticated else None,
        "difficulty": difficulty,
        "question_ids": random.sample(ids, min(10, len(ids))),
    }
    if find_opponent:
        run = enter_queue(**run_data)
    else:
        run = GameRun.objects.create(**run_data, round_started_at=timezone.now())
    request.session["quiz_run"] = str(run.pk)
    return redirect("minigames:index")


@require_GET
@never_cache
def status(request):
    run = current_run(request)
    return JsonResponse(duel_status(run, timezone.now()) if run and run.duel_id else {"phase": "idle"})


@require_POST
def cancel(request):
    run = current_run(request)
    if run and run.duel_id:
        GameRun.objects.filter(pk=run.pk, completed=False).update(abandoned=True)
    return redirect("minigames:index")


def round_question(run):
    if run.round_number >= len(run.question_ids):
        return None
    return GameQuestion.objects.select_related("anime").exclude(answer="").filter(pk=run.question_ids[run.round_number]).first()


def normalized_title(title):
    normalized = normalize("NFKC", title).casefold().replace("ё", "е")
    return "".join(character for character in normalized if character.isalnum())


def accepted_answer(question, title):
    candidates = [question.answer]
    if question.anime:
        anime = question.anime
        candidates.extend([anime.title, anime.short_title, anime.original_title])
        candidates.extend(anime.original_title.split(" / "))
    guess = normalized_title(title)
    return bool(guess) and any(guess == normalized_title(candidate) for candidate in candidates)


@require_POST
def play(request, action):
    run = current_run(request)
    if not run or request.POST.get("run", str(run.pk)) != str(run.pk):
        return redirect("minigames:index")
    with transaction.atomic():
        run = GameRun.objects.select_for_update().filter(pk=run.pk).first()
        if not run or run.completed or run.abandoned or request.POST.get("round") != str(run.round_number):
            return redirect("minigames:index")
        now = timezone.now()
        state = duel_status(run, now)
        if state and state["phase"] != "playing":
            return redirect("minigames:index")
        if action == "repeat" and not run.answered:
            run.score = max(0, run.score - 2)
            if not run.duel_id:
                run.round_started_at = now
        elif action == "answer" and not run.answered:
            question = round_question(run)
            if not question:
                return redirect("minigames:index")
            limit = ROUND_LIMITS[run.difficulty]
            elapsed = now - run.round_started_at
            skipped = request.POST.get("skip") == "1"
            title = request.POST.get("manual_answer", "").strip()
            if not skipped and not 0 < len(title) <= ANSWER_MAX_LENGTH:
                messages.error(request, f"Введите название аниме длиной до {ANSWER_MAX_LENGTH} символов.")
                return redirect("minigames:index")
            run.answered = True
            run.answer_correct = not skipped and elapsed <= timedelta(seconds=limit) and accepted_answer(question, title)
            if run.answer_correct:
                run.correct += 1
                run.combo += 1
                run.score += 50 + max(0, limit - int(elapsed.total_seconds())) + (run.combo - 1) * 10
            else:
                run.combo = 0
        elif action == "next" and run.answered:
            if run.round_number + 1 >= len(run.question_ids):
                run.completed = True
                if run.user_id:
                    GameScore.objects.get_or_create(run=run, defaults={
                        "user_id": run.user_id, "score": run.score, "correct": run.correct,
                        "rounds": len(run.question_ids), "difficulty": run.difficulty,
                    })
            else:
                run.round_number += 1
                run.answered = False
                run.answer_correct = None
                run.round_started_at = now
        run.save()
    return redirect("minigames:index")
