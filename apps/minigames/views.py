import random
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.services import request_ip, reserve_attempt

from .models import Difficulty, GameQuestion, GameRun, GameScore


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
    return query.first()


@require_GET
def index(request):
    run = current_run(request)
    question = None
    remaining = 0
    difficulty = Difficulty.STANDARD
    if run and not run.completed:
        question = GameQuestion.objects.filter(pk=run.question_ids[run.round_number]).first()
        if not question:
            request.session.pop("quiz_run", None)
            run = None
    if run:
        difficulty = run.difficulty
        remaining = max(0, ROUND_LIMITS[difficulty] - int((timezone.now() - run.round_started_at).total_seconds()))
    return render(request, "pages/accounts/quiz.html", {
        "title": "Угадай опенинг", "run": run, "question": question, "remaining": remaining,
        "leaders": leaders(difficulty), "difficulty": difficulty, "difficulties": Difficulty.choices,
        "correct_answer": question.options[question.correct_index] if question and run.answered else "",
        "options": enumerate(question.options) if question else (),
    })


@require_POST
def start(request):
    difficulty = request.POST.get("difficulty", Difficulty.STANDARD)
    if difficulty not in Difficulty.values:
        difficulty = Difficulty.STANDARD
    if not reserve_attempt("quiz-start", request.user.pk or request_ip(request), limit=25, minutes=10):
        return redirect("minigames:index")
    ids = list(GameQuestion.objects.filter(active=True, difficulty=difficulty).values_list("pk", flat=True))
    if not ids:
        ids = list(GameQuestion.objects.filter(active=True).values_list("pk", flat=True))
    if ids:
        run = GameRun.objects.create(
            owner_key=owner_key(request), user=request.user if request.user.is_authenticated else None,
            difficulty=difficulty, question_ids=random.sample(ids, min(10, len(ids))), round_started_at=timezone.now(),
        )
        request.session["quiz_run"] = str(run.pk)
    return redirect("minigames:index")


@require_POST
def play(request, action):
    run = current_run(request)
    if not run:
        return redirect("minigames:index")
    with transaction.atomic():
        run = GameRun.objects.select_for_update().get(pk=run.pk)
        if run.completed or request.POST.get("round") != str(run.round_number):
            return redirect("minigames:index")
        now = timezone.now()
        if action == "repeat" and not run.answered:
            run.score = max(0, run.score - 2)
            run.round_started_at = now
        elif action == "answer" and not run.answered:
            question = get_object_or_404(GameQuestion, pk=run.question_ids[run.round_number])
            limit = ROUND_LIMITS[run.difficulty]
            answer = request.POST.get("answer", "")
            elapsed = now - run.round_started_at
            run.answered = True
            if elapsed <= timedelta(seconds=limit) and answer == str(question.correct_index):
                run.correct += 1
                run.combo += 1
                run.score += 50 + max(0, limit - int(elapsed.total_seconds())) + (run.combo - 1) * 10
                run.last_answer = question.correct_index
            else:
                run.combo = 0
                run.last_answer = -1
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
                run.last_answer = None
                run.round_started_at = now
        run.save()
    return redirect("minigames:index")
