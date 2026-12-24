import json
import math
from urllib.parse import urlencode

from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST, require_safe
from django.views.decorators.vary import vary_on_headers

from apps.anime.models import Anime, Episode, EpisodeSource, Favorite
from apps.core.http import wants_json

from .media import video_response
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


@require_safe
def media(request, slug, season, episode, source_pk=None):
    current = get_episode(slug, season, episode)
    source = get_object_or_404(current.sources, pk=source_pk) if source_pk is not None else current
    return video_response(request, source)


def playback_source(request, episode, preferences):
    track = request.GET.get("variant", getattr(preferences, "audio_track", EpisodeSource.Track.DUB))
    if track not in EpisodeSource.Track.values:
        track = EpisodeSource.Track.DUB
    quality = request.GET.get("quality", getattr(preferences, "video_quality", "auto"))
    if quality not in {str(value) for value in EpisodeSource.Quality.values}:
        quality = "auto"

    sources = list(episode.sources.all())
    demo = not sources and episode.video_asset == "media/demo.mp4" and not episode.video
    video_url = episode.player_url("player:media") if episode.video or episode.video_asset else ""
    label = "Заставка" if demo else episode.season.anime.translation_label
    resolution = "1080p" if demo else ""
    selected_quality = "auto"
    tracks, qualities = (), ()
    if demo:
        tracks = [(EpisodeSource.Track.ORIGINAL, "Оригинал · стерео"), (EpisodeSource.Track.SUB, "Субтитры · русский")]
        if track != EpisodeSource.Track.SUB:
            track = EpisodeSource.Track.ORIGINAL
    if sources:
        available_tracks = {source.track for source in sources}
        tracks = [(value, name) for value, name in EpisodeSource.Track.choices if value in available_tracks]
        if track not in available_tracks:
            track = tracks[0][0]
        choices = sorted((source for source in sources if source.track == track), key=lambda source: source.quality)
        requested = int(quality) if quality != "auto" else choices[-1].quality
        selected = next((source for source in reversed(choices) if source.quality <= requested), choices[0])
        if quality != "auto":
            selected_quality = str(selected.quality)
        video_url = selected.video_url_for(episode)
        label = selected.get_track_display()
        resolution = selected.get_quality_display()
        qualities = [(str(source.quality), source.get_quality_display()) for source in choices]

    query = {"variant": track}
    if quality != "auto" or request.GET.get("quality") == "auto":
        query["quality"] = quality
    return {
        "variant": track,
        "variant_options": tracks,
        "quality": quality,
        "quality_param": query.get("quality"),
        "selected_quality": selected_quality,
        "quality_options": qualities,
        "playback_suffix": "?" + urlencode(query),
        "playback_video_url": video_url,
        "playback_label": label,
        "resolution": resolution,
        "playback_demo": demo,
    }


@vary_on_headers("Accept")
def watch(request, slug, season, episode):
    current = get_episode(slug, season, episode)
    preferences = getattr(request.user, "preferences", None)
    source = playback_source(request, current, preferences)
    if wants_json(request):
        return JsonResponse({
            "url": source["playback_video_url"],
            "label": source["playback_label"],
            "resolution": source["resolution"],
            "suffix": source["playback_suffix"],
            "captions": source["playback_demo"] and source["variant"] == EpisodeSource.Track.SUB,
            "options": render_to_string("components/playback_options.html", source),
        })
    anime = current.season.anime
    all_episodes = list(Episode.objects.select_related("season__anime").filter(
        season__anime=anime,
    ).order_by("season__number", "number"))
    index = all_episodes.index(current)
    saved_progress = None
    autoplay = True
    is_favorite = False
    progress_url = ""
    if request.user.is_authenticated:
        saved_progress = WatchProgress.objects.filter(user=request.user, episode=current).first()
        autoplay = getattr(preferences, "autoplay", True)
        is_favorite = Favorite.objects.filter(user=request.user, anime=anime).exists()
        progress_url = current.player_url("player:progress")
    resume = getattr(preferences, "resume_playback", True)
    return render(request, "pages/player.html", {
        "anime": anime,
        "episode": current,
        "episode_minutes": current.duration // 60,
        "seasons": anime.seasons.prefetch_related(Prefetch(
            "episodes", queryset=Episode.objects.select_related("season__anime"),
        )),
        "episodes": [entry for entry in all_episodes if entry.season_id == current.season_id],
        "next_episode": all_episodes[index + 1] if index + 1 < len(all_episodes) else None,
        "previous_episode": all_episodes[index - 1] if index else None,
        "progress": saved_progress,
        "progress_url": progress_url,
        "resume_position": saved_progress.position if resume and saved_progress and not saved_progress.completed else 0,
        "is_favorite": is_favorite,
        "autoplay": autoplay,
        "skip_segments": getattr(preferences, "skip_segments", False),
        "resume_playback": resume,
        "default_speed": getattr(preferences, "default_speed", "1"),
        **source,
    })


@require_POST
def preferences(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Войдите в аккаунт, чтобы сохранять настройки."}, status=401)
    try:
        payload = json.loads(request.body)
        if not isinstance(payload, dict) or not payload or set(payload) - {"autoplay", "skip_segments"}:
            raise ValueError
        if any(type(value) is not bool for value in payload.values()):
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({"error": "Недопустимые настройки воспроизведения."}, status=400)
    settings = request.user.preferences
    for field, value in payload.items():
        setattr(settings, field, value)
    settings.save(update_fields=payload.keys())
    return JsonResponse(payload)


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
