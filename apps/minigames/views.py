import secrets
from math import ceil

from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.services import request_ip, reserve_attempt

from . import rooms
from .duels import duel_status, enter_queue
from .gameplay import (
    ANSWER_POINTS, ROUND_COUNT, ROUND_LIMITS, SPEED_POINTS, answer_round, finish_run, next_round,
    pick_questions, remaining_seconds, replay, round_question, speed_bonus,
)
from .models import ANSWER_MAX_LENGTH, Difficulty, GameRoom, GameRun, GameScore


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
    return GameRun.objects.select_related("duel").filter(
        pk=request.session["quiz_run"], owner_key=owner_key(request),
        user=request.user if request.user.is_authenticated else None,
    ).first()


def result_summary(room, run):
    players = room["players"]
    score = run.score
    if len(players) == 1:
        return {"solo": True}
    if score == players[0]["score"] == players[1]["score"]:
        return {"draw": True}
    if room["place"] == 1:
        return {"win": True, "rival": players[1]["name"], "gap": score - players[1]["score"]}
    rival = players[room["place"] - 2]
    return {"rival": rival["name"], "gap": rival["score"] - score}


@require_GET
@never_cache
def index(request):
    run = current_run(request)
    room = None
    if run and run.room_id:
        run, room = rooms.snapshot(run)
    now = timezone.now()
    duel = duel_status(run, now) if run else None
    difficulty = run.difficulty if run else Difficulty.STANDARD
    can_play = (run and not run.completed and not run.abandoned
                and (not duel or duel["phase"] == "playing")
                and (not room or room["phase"] in {"playing", "reveal"}))
    question = round_question(run) if can_play else None
    limit = ROUND_LIMITS[difficulty]
    remaining = remaining_seconds(run, now) if can_play else limit
    remaining_ms = max(0, ceil((limit - (now - run.round_started_at).total_seconds()) * 1000)) if can_play else 0
    bonus = speed_bonus(run) if run else 0
    dialog = ""
    summary = None
    if room:
        if room["phase"] == "finished":
            summary = result_summary(room, run)
            dialog = "result"
        elif room["phase"] in {"lobby", "countdown", "expired"}:
            dialog = "lobby"
    elif not run:
        dialog = "entry" if request.GET.get("friends") == "1" else "modes"
    elif not can_play:
        dialog = "classic"
    return render(request, "pages/accounts/quiz.html", {
        "title": "Угадай опенинг", "run": run, "duel": duel, "room": room,
        "dialog": dialog, "summary": summary, "question": question, "missing_question": can_play and not question,
        "remaining": remaining, "remaining_ms": remaining_ms, "limit": limit,
        "round_count": len(run.question_ids) if run and run.question_ids else ROUND_COUNT,
        "last_round": run and run.round_number + 1 == len(run.question_ids),
        "bonus": bonus, "points": ANSWER_POINTS + bonus if run and run.answer_correct else 0,
        "base_score": run.correct * ANSWER_POINTS if run else 0,
        "speed_score": run.score + run.replay_cost - run.correct * ANSWER_POINTS if run else 0,
        "bonus_seconds": bonus // SPEED_POINTS, "answer_max_length": ANSWER_MAX_LENGTH,
        "leaders": leaders(difficulty) if run and not room else [],
        "difficulty": difficulty, "difficulties": Difficulty.choices,
        "room_code": request.session.pop("room_code", ""),
        "quiz_error": request.session.pop("quiz_error", ""),
    })


@require_POST
def start(request):
    current = current_run(request)
    if current and current.room_id and not current.completed and not current.abandoned:
        return redirect("minigames:index")
    mode = request.POST.get("mode")
    room_entry_url = reverse("minigames:index") + "?friends=1"
    if not reserve_attempt("quiz-start", request.user.pk or request_ip(request), limit=25, minutes=10):
        request.session["quiz_error"] = "Слишком много запусков игры. Попробуйте чуть позже."
        return redirect(room_entry_url if mode in {"join", "create"} else "minigames:index")
    user = request.user if request.user.is_authenticated else None
    owner = owner_key(request)
    if mode in {"join", "create"}:
        code = "".join(request.POST.get("code", "").split())[:7] if mode == "join" else None
        try:
            if code is not None and (len(code) != 6 or not code.isascii() or not code.isdigit()):
                raise rooms.RoomError("Введите 6 цифр кода комнаты.")
            run = rooms.enter_room(code, owner, user)
        except rooms.RoomError as error:
            request.session["quiz_error"] = str(error)
            request.session["room_code"] = code if code and code.isdigit() else ""
            return redirect(room_entry_url)
    else:
        difficulty = request.POST.get("difficulty", Difficulty.STANDARD)
        if difficulty not in Difficulty.values:
            difficulty = Difficulty.STANDARD
        if current and mode == "duel" and current.difficulty == difficulty and current.duel_id:
            if duel_status(current, timezone.now())["phase"] == "waiting":
                return redirect("minigames:index")
        ids = pick_questions(difficulty)
        if not ids:
            request.session["quiz_error"] = "Вопросы пока не добавлены."
            return redirect("minigames:index")
        data = {"owner_key": owner, "user": user, "difficulty": difficulty, "question_ids": ids}
        if mode == "duel":
            run = enter_queue(**data)
        else:
            run = GameRun.objects.create(**data, round_started_at=timezone.now())
    if current and current != run and not current.completed:
        GameRun.objects.filter(pk=current.pk, completed=False).update(abandoned=True)
    request.session["quiz_run"] = str(run.pk)
    return redirect("minigames:index")


@require_GET
@never_cache
def status(request):
    run = current_run(request)
    if run and run.room_id:
        _, state = rooms.snapshot(run)
        return JsonResponse(state or {"phase": "idle"})
    return JsonResponse(duel_status(run, timezone.now()) if run and run.duel_id else {"phase": "idle"})


@require_POST
def cancel(request):
    run = current_run(request)
    if run and run.duel_id:
        GameRun.objects.filter(pk=run.pk, completed=False).update(abandoned=True)
    return redirect("minigames:index")


@require_POST
@transaction.atomic
def leave(request):
    run = current_run(request)
    if run and request.POST.get("run") == str(run.pk):
        if run.room_id:
            GameRoom.objects.select_for_update().get(pk=run.room_id)
        GameRun.objects.filter(pk=run.pk, completed=False).update(abandoned=True)
        request.session.pop("quiz_run", None)
        if request.POST.get("next") == "friends":
            return redirect(reverse("minigames:index") + "?friends=1")
    return redirect("minigames:index")


@require_POST
def room_action(request, action):
    current = current_run(request)
    if not current or not current.room_id or request.POST.get("run") != str(current.pk):
        return redirect("minigames:index")
    try:
        with transaction.atomic():
            room = GameRoom.objects.select_for_update().get(pk=current.room_id)
            players = rooms.members(room)
            if current not in players:
                return redirect("minigames:index")
            run = players[players.index(current)]
            now = timezone.now()
            if action == "begin" and not room.started_at and run == players[0]:
                if now >= room.created_at + rooms.LOBBY_TTL:
                    raise rooms.RoomError("Время ожидания истекло. Создайте новую комнату.")
                rooms.start_game(room, now)
            elif run.completed and action in {"return", "again"}:
                run = rooms.play_again(room, run, now, action == "again")
                request.session["quiz_run"] = str(run.pk)
    except rooms.RoomError as error:
        request.session["quiz_error"] = str(error)
    return redirect("minigames:index")


@require_POST
@transaction.atomic
def play(request, action):
    current = current_run(request)
    if not current or request.POST.get("run", str(current.pk)) != str(current.pk):
        return redirect("minigames:index")
    room = None
    if current.room_id:
        room = GameRoom.objects.select_for_update().get(pk=current.room_id)
        players = rooms.members(room)
        if current not in players or not room.started_at:
            return redirect("minigames:index")
        run = players[players.index(current)]
    else:
        run = GameRun.objects.select_for_update().get(pk=current.pk)
    now = timezone.now()
    if room:
        rooms.sync_room(room, players, now)
    if (run.completed or run.abandoned or now < run.round_started_at
            or request.POST.get("round") != str(run.round_number)):
        return redirect("minigames:index")
    state = duel_status(run, now)
    if state and state["phase"] != "playing":
        return redirect("minigames:index")
    if action == "repeat" and not run.answered and remaining_seconds(run, now):
        replay(run)
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"score": run.score})
    elif action == "answer" and not run.answered:
        title = request.POST.get("manual_answer", "").strip()
        skipped = request.POST.get("skip") == "1"
        if not skipped and remaining_seconds(run, now) and not 0 < len(title) <= ANSWER_MAX_LENGTH:
            request.session["quiz_error"] = "Введите название аниме."
            return redirect("minigames:index")
        if room:
            run.previous_place = rooms.standings(players).index(run) + 1
            run.save(update_fields=["previous_place"])
        answer_round(run, now, round_question(run), "" if skipped else title)
        if room:
            rooms.shorten_wait(room, players, now)
    elif action == "next" and run.answered:
        if room:
            if run == players[0] and all(player.answered for player in players):
                rooms.advance_room(room, players, now)
        elif run.round_number + 1 >= len(run.question_ids):
            finish_run(run)
        else:
            next_round(run, now)
    return redirect("minigames:index")
