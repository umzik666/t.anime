from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import DuelQueue, GameDuel, GameRun


SEARCH_LIMIT = timedelta(minutes=2)
DUEL_LIMIT = timedelta(minutes=10)


@transaction.atomic
def enter_queue(*, owner_key, user, difficulty, question_ids):
    # The difficulty row serializes pairing, including entry into an empty queue.
    DuelQueue.objects.select_for_update().get_or_create(difficulty=difficulty)
    now = timezone.now()
    queue = GameDuel.objects.filter(
        difficulty=difficulty, started_at__isnull=True,
        created_at__gt=now - SEARCH_LIMIT,
    )
    own_ticket = GameRun.objects.filter(
        duel__in=queue, owner_key=owner_key, user=user, abandoned=False,
    ).first()
    if own_ticket:
        return own_ticket

    queue = queue.exclude(runs__owner_key=owner_key)
    if user:
        queue = queue.exclude(runs__user=user)
    waiting_duels = queue.filter(runs__abandoned=False).order_by("created_at", "pk")
    for waiting in waiting_duels.iterator():
        opponent = waiting.runs.select_for_update().filter(abandoned=False).first()
        if opponent:
            opponent.round_started_at = now
            opponent.save(update_fields=["round_started_at"])
            waiting.started_at = now
            waiting.save(update_fields=["started_at"])
            return GameRun.objects.create(
                owner_key=owner_key, user=user, duel=waiting, difficulty=difficulty,
                question_ids=opponent.question_ids, round_started_at=now,
            )

    duel = GameDuel.objects.create(difficulty=difficulty)
    return GameRun.objects.create(
        owner_key=owner_key, user=user, duel=duel, difficulty=difficulty,
        question_ids=question_ids, round_started_at=now,
    )


def duel_status(run, now):
    if not run.duel_id:
        return None
    duel = run.duel
    if run.abandoned:
        return {"phase": "cancelled"}
    if not duel.started_at:
        return {"phase": "waiting" if now < duel.created_at + SEARCH_LIMIT else "search_expired"}

    opponent = duel.runs.exclude(pk=run.pk).select_related("user").first()
    if not opponent or opponent.abandoned:
        return {"phase": "opponent_left"}
    name = opponent.user.username if opponent.user_id else "Гость"
    if run.completed and opponent.completed:
        if run.score > opponent.score:
            outcome = "win"
        elif run.score < opponent.score:
            outcome = "loss"
        else:
            outcome = "draw"
        return {"phase": "finished", "opponent": name, "opponent_score": opponent.score, "outcome": outcome}
    if now >= duel.started_at + DUEL_LIMIT:
        return {"phase": "expired", "opponent": name}
    return {"phase": "waiting_result" if run.completed else "playing", "opponent": name}
