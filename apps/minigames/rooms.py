import secrets
from datetime import timedelta
from math import ceil

from django.db import transaction
from django.utils import timezone

from .gameplay import (
    ROUND_LIMITS, answer_round, finish_run, next_round, pick_questions, remaining_seconds,
)
from .models import Difficulty, GameRoom, GameRun


CAPACITY = 10
COUNTDOWN = timedelta(seconds=3)
LOBBY_TTL = timedelta(minutes=30)
REVEAL = timedelta(seconds=6)
ROUND = timedelta(seconds=ROUND_LIMITS[Difficulty.STANDARD])


class RoomError(Exception):
    pass


def create_room():
    for _ in range(16):
        room, created = GameRoom.objects.get_or_create(code=str(100000 + secrets.randbelow(900000)))
        if created:
            return room
    raise RoomError("Не удалось подобрать код комнаты. Попробуйте ещё раз.")


def members(room):
    return list(room.runs.filter(abandoned=False).select_related("user").order_by("created_at", "pk"))


def standings(players):
    return sorted(players, key=lambda player: -player.score)


def add_player(room, owner, user, now, guest_number=None):
    if room.started_at:
        raise RoomError("Игра уже началась. Дождитесь следующей партии.")
    if now >= room.created_at + LOBBY_TTL:
        raise RoomError("Время ожидания истекло. Создайте новую комнату.")
    players = members(room)
    for player in players:
        if player.owner_key == owner and player.user_id == getattr(user, "pk", None):
            return player
        if player.owner_key == owner or (user and player.user_id == user.pk):
            raise RoomError("Вы уже в комнате на другом устройстве.")
    if len(players) >= CAPACITY:
        raise RoomError("Все места заняты. В комнате уже 10 игроков.")
    number = None
    if not user:
        taken = {player.guest_number for player in players}
        number = guest_number if guest_number and guest_number not in taken else secrets.choice(
            [n for n in range(100, 1000) if n not in taken]
        )
    return GameRun.objects.create(
        room=room, owner_key=owner, user=user, guest_number=number,
        difficulty=Difficulty.STANDARD, round_started_at=now,
    )


@transaction.atomic
def enter_room(code, owner, user):
    if code is None:
        room = create_room()
    else:
        room = GameRoom.objects.select_for_update().filter(code=code).first()
        if not room or not room.runs.filter(abandoned=False).exists():
            raise RoomError("Комната не найдена. Проверьте код и введите его заново.")
    return add_player(room, owner, user, timezone.now())


def start_game(room, now):
    questions = pick_questions()
    if not questions:
        raise RoomError("Вопросы пока не добавлены.")
    room.started_at = now + COUNTDOWN
    room.next_round_at = room.started_at + ROUND + REVEAL
    room.save(update_fields=["started_at", "next_round_at"])
    room.runs.filter(abandoned=False).update(question_ids=questions, round_started_at=room.started_at)


def play_again(room, player, now, immediate):
    if not room.rematch_id:
        room.rematch = create_room()
        room.save(update_fields=["rematch"])
    lobby = GameRoom.objects.select_for_update().get(pk=room.rematch_id)
    new_run = add_player(lobby, player.owner_key, player.user, now, player.guest_number)
    if immediate and room.runs.filter(abandoned=False).count() == 1 and not lobby.started_at:
        start_game(lobby, now)
    return new_run


def advance_room(room, players, start):
    if players[0].round_number + 1 >= len(players[0].question_ids):
        for player in players:
            finish_run(player)
        room.next_round_at = None
    else:
        for player in players:
            next_round(player, start)
        room.next_round_at = start + ROUND + REVEAL
    room.save(update_fields=["next_round_at"])


def sync_room(room, players, now):
    # Отсчёт общий. После перезагрузки вкладки восстанавливаем раунд по времени сервера.
    while room.next_round_at and now >= room.next_round_at:
        advance_room(room, players, room.next_round_at)
    if room.next_round_at and not remaining_seconds(players[0], now):
        for player in players:
            if not player.answered:
                answer_round(player, now)


def shorten_wait(room, players, now):
    if all(player.answered for player in players):
        room.next_round_at = min(room.next_round_at, now + REVEAL)
        room.save(update_fields=["next_round_at"])


def room_state(room, players, run, now):
    ordered = standings(players)
    host = players[0]
    place = ordered.index(run) + 1
    if not room.started_at:
        phase = "expired" if now >= room.created_at + LOBBY_TTL else "lobby"
    elif run.completed:
        phase = "finished"
    elif now < room.started_at:
        phase = "countdown"
    else:
        phase = "reveal" if run.answered else "playing"
    until = room.started_at if phase == "countdown" else room.next_round_at
    return {
        "phase": phase, "round": run.round_number, "place": place,
        "host": host == run, "ready": all(player.answered for player in players),
        "code": f"{room.code[:3]} {room.code[3:]}",
        "countdown": max(0, ceil((until - now).total_seconds())) if until else 0,
        "players": [
            {"name": player.player_name, "me": player == run, "host": player == host,
             "score": player.score, "correct": player.correct}
            for player in ordered
        ],
    }


@transaction.atomic
def snapshot(current):
    room = GameRoom.objects.select_for_update().get(pk=current.room_id)
    players = members(room)
    if current not in players:
        return None, None
    now = timezone.now()
    run = players[players.index(current)]
    sync_room(room, players, now)
    return run, room_state(room, players, run, now)
