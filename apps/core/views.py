from django.db.models import Count
from django.shortcuts import render

from apps.anime.models import Anime, Character, Episode, Genre
from apps.anime.views import anime_queryset, catalog_context

from .query import contains_text


def home(request):
    anime = anime_queryset()
    popular = anime.filter(home_popular__isnull=False).order_by("home_popular")
    hero = anime.filter(home_featured=True).first() or anime.first()
    hero_episode = Episode.objects.filter(season__anime=hero).select_related("season__anime").order_by(
        "season__number", "number",
    ).first() if hero else None
    featured_genres = list(hero.genres.all()) if hero else []
    priorities = {"shounen": 0, "action": 1, "fantasy": 2}
    featured_genres.sort(key=lambda genre: priorities.get(genre.slug, 3))
    picks = []
    if request.user.is_authenticated:
        preferences = getattr(request.user, "preferences", None)
        profile = getattr(request.user, "profile", None)
        formats = list(preferences.preferred_formats) if preferences else []
        preferred_genres = list(profile.favorite_genres.values_list("pk", flat=True)) if profile else []
        if preferred_genres or formats:
            recommendations = anime.exclude(pk=hero.pk) if hero else anime
            if preferred_genres:
                recommendations = recommendations.filter(genres__in=preferred_genres).distinct()
            if formats:
                if "extra" in formats:
                    formats.extend([Anime.Kind.OVA, Anime.Kind.ONA, Anime.Kind.SPECIAL])
                recommendations = recommendations.filter(kind__in=formats)
            picks = list(recommendations.order_by("-rating_count", "-rating", "pk")[:5])
    if len(picks) < 5:
        picks.extend(popular.exclude(pk__in=[item.pk for item in picks])[:5 - len(picks)])
    return render(request, "pages/home.html", {
        "hero": hero,
        "hero_episode": hero_episode,
        "hero_genres": featured_genres[:3],
        "popular": picks,
        "recent": anime.filter(home_recent__isnull=False).order_by("home_recent")[:5],
        "top_rated": anime[:4],
        "genres": Genre.objects.filter(featured=True).annotate(anime_count=Count("anime")).order_by("pk")[:8],
    })


def search(request):
    from apps.accounts.models import Profile

    context = catalog_context(request, per_page=4, default_sort="relevance")
    query = context["filters"]["q"]
    characters = Character.objects.none()
    users = Profile.objects.none()
    if query:
        characters = Character.objects.select_related("anime").filter(contains_text(query, "name"))
        users = Profile.objects.select_related("user").filter(
            contains_text(query, "display_name", "user__username"), public=True, user__is_active=True,
        )
    category_counts = {
        "anime": context["page_obj"].paginator.count,
        "characters": characters.count(),
        "users": users.count(),
    }
    category_counts["all"] = sum(category_counts.values())
    context.update(characters=characters[:24], users=users[:24], category_counts=category_counts)
    return render(request, "pages/search.html", context)


def privacy(request):
    return render(request, "pages/privacy.html")
