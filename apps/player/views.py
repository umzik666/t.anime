import json
import math

from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.anime.models import Anime, Episode, Favorite

from .models import WatchProgress


def start(request, slug):
    anime = get_object_or_404(Anime, slug=slug)
    if request.user.is_authenticated:
        recent = WatchProgress.objects.filter(user=request.user, episode__season__anime=anime).select_related(
            "episode__season__anime",
        ).first()
        if recent:
            return redirect(recent.episode)
    first_episode = Episode.objects.filter(season__anime=anime).select_related("season__anime").order_by(
        "season__number", "number",
    ).first()
    return redirect(first_episode or anime)


def get_episode(slug, season, episode):
    return get_object_or_404(
        Episode.objects.select_related("season__anime"),
        season__anime__slug=slug, season__number=season, number=episode,
    )


def watch(request, slug, season, episode):
    current = get_episode(slug, season, episode)
    anime = current.season.anime
    all_episodes = list(Episode.objects.select_related("season__anime").filter(
        season__anime=anime,
    ).order_by("season__number", "number"))
    index = all_episodes.index(current)
    saved_progress = None
    preferences = None
    autoplay = True
    is_favorite = False
    if request.user.is_authenticated:
        saved_progress = WatchProgress.objects.filter(user=request.user, episode=current).first()
        preferences = getattr(request.user, "preferences", None)
        autoplay = getattr(preferences, "autoplay", True)
        is_favorite = Favorite.objects.filter(user=request.user, anime=anime).exists()
    variant = request.GET.get("variant", "1")
    return render(request, "pages/player.html", {
        "anime": anime,
        "episode": current,
        "seasons": anime.seasons.prefetch_related(Prefetch(
            "episodes", queryset=Episode.objects.select_related("season__anime"),
        )),
        "episodes": [entry for entry in all_episodes if entry.season_id == current.season_id],
        "next_episode": all_episodes[index + 1] if index + 1 < len(all_episodes) else None,
        "previous_episode": all_episodes[index - 1] if index else None,
        "progress": saved_progress,
        "resume_position": saved_progress.position if saved_progress and not saved_progress.completed else 0,
        "is_favorite": is_favorite,
        "variant": variant if variant in {"1", "2", "3"} else "1",
        "autoplay": autoplay,
        "resume_playback": getattr(preferences, "resume_playback", True),
        "default_speed": getattr(preferences, "default_speed", "1"),
    })


@require_POST
def progress(request, slug, season, episode):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Войдите в аккаунт, чтобы сохранять прогресс."}, status=401)
    current = get_episode(slug, season, episode)
    try:
        payload = json.loads(request.body)
        position = payload["position"]
        duration = payload["duration"]
        if (
            type(position) not in (int, float) or type(duration) not in (int, float)
            or not 0 <= position <= duration <= 43200 or duration < 1
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, OverflowError):
        return JsonResponse({"error": "Недопустимая позиция воспроизведения."}, status=400)

    complete = position >= duration * 0.95
    saved, _ = WatchProgress.objects.update_or_create(
        user=request.user, episode=current,
        defaults={"position": math.floor(position), "duration": math.ceil(duration), "completed": complete},
    )
    return JsonResponse({"position": saved.position, "completed": saved.completed})
