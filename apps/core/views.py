from django.shortcuts import render
from django.db.models import Q
from django.db.models.functions import Collate, Upper

from apps.anime.models import Character, Episode, Genre
from apps.anime.views import anime_queryset, catalog_context


def home(request):
    anime = anime_queryset()
    hero = anime.filter(home_featured=True).first() or anime.first()
    hero_episode = Episode.objects.filter(season__anime=hero).select_related("season__anime").order_by(
        "season__number", "number",
    ).first() if hero else None
    return render(request, "pages/home.html", {
        "hero": hero,
        "hero_episode": hero_episode,
        "popular": anime.filter(home_popular__isnull=False).order_by("home_popular")[:5],
        "recent": anime.filter(home_recent__isnull=False).order_by("home_recent")[:5],
        "top_rated": anime[:4],
        "genres": Genre.objects.filter(featured=True).order_by("pk")[:8],
    })


def search(request):
    from apps.accounts.models import Profile

    context = catalog_context(request, per_page=4, default_sort="relevance")
    query = context["filters"]["q"].upper()
    characters = Character.objects.none()
    users = Profile.objects.none()
    if query:
        characters = Character.objects.select_related("anime").alias(
            search_name=Upper(Collate("name", "und-x-icu")),
        ).filter(search_name__contains=query)
        users = Profile.objects.select_related("user").alias(
            search_name=Upper(Collate("display_name", "und-x-icu")),
            search_username=Upper(Collate("user__username", "und-x-icu")),
        ).filter(Q(search_name__contains=query) | Q(search_username__contains=query), public=True, user__is_active=True)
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
