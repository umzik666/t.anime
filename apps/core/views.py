from difflib import get_close_matches

from django.core.paginator import Paginator
from django.db.models import Count, Exists, OuterRef
from django.shortcuts import render
from django.utils import timezone

from apps.anime.models import Anime, Character, Episode, Genre
from apps.anime.views import anime_queryset, catalog_context

from .query import contains_text

HOME_GENRES = ("action", "adventure", "romance", "comedy", "fantasy", "drama", "horror", "sci-fi")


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
    genre_order = {slug: rank for rank, slug in enumerate(HOME_GENRES)}
    genres = sorted(
        Genre.objects.filter(featured=True).annotate(anime_count=Count("anime")),
        key=lambda genre: genre_order.get(genre.slug, len(genre_order)),
    )
    return render(request, "pages/home.html", {
        "hero": hero,
        "hero_heading": hero.title.replace(", ", ",\n", 1) if hero else "",
        "hero_episode": hero_episode,
        "hero_genres": featured_genres[:3],
        "popular": popular[:5],
        "recent": anime.filter(home_recent__isnull=False).order_by("home_recent")[:5],
        "top_rated": anime.filter(rating_count__gt=0)[:4],
        "genres": genres[:8],
    })


def suggest_title(query):
    if len(query) < 3:
        return ""
    titles = Anime.objects.order_by("pk").values_list("title", flat=True)[:2000]
    candidates = {}
    for title in titles:
        for value in (title, *title.replace(",", "").split()):
            candidates[value.casefold()] = value
    candidates.pop(query.casefold(), None)
    match = get_close_matches(query.casefold(), candidates, n=1, cutoff=0.7)
    return candidates[match[0]] if match else ""


def search(request):
    from apps.accounts.models import Profile
    from apps.subscriptions.models import Subscription

    context = catalog_context(request, per_page=4, default_sort="oldest")
    filters = context["filters"]
    query = filters["q"]
    characters = Character.objects.none()
    users = Profile.objects.none()
    if query:
        characters = Character.objects.select_related("anime").filter(contains_text(query, "name"))
        now = timezone.now()
        active_subscription = Subscription.objects.filter(
            user_id=OuterRef("user_id"), starts_at__lte=now, ends_at__gt=now,
        )
        user_order = {
            "name": ("user__username",), "newest": ("-user__date_joined", "pk"),
        }.get(filters["sort"], ("display_name", "user__username"))
        users = Profile.objects.select_related("user").filter(
            contains_text(query, "display_name", "user__username"), public=True, user__is_active=True,
        ).annotate(has_plus=Exists(active_subscription)).order_by(*user_order)
    category_counts = {
        "anime": context["page_obj"].paginator.count,
        "characters": characters.count(),
        "users": users.count(),
    }
    category_counts["all"] = sum(category_counts.values())
    category = filters["category"]
    if category not in {"anime", "users", "characters", "all"}:
        category = "anime" if category_counts["anime"] or not category_counts["all"] else "all"
    filters["category"] = category
    if category == "users":
        filters["sort"] = filters["sort"] if filters["sort"] in {"name", "newest"} else "relevance"
        context["page_obj"] = Paginator(users, 8).get_page(request.GET.get("page"))
    elif category == "characters":
        context["page_obj"] = Paginator(characters, 12).get_page(request.GET.get("page"))
    if category == "all":
        context.update(characters=characters[:4], users=users[:2])
    if not category_counts[category]:
        context["suggestion"] = suggest_title(query)
    context.update(
        category_counts=category_counts,
        result_count=category_counts[category],
        periods=[
            ("2020-2026", "2020–2026"), ("2015-2019", "2015–2019"),
            ("2010-2014", "2010–2014"), ("before-2010", "До 2010"),
        ],
    )
    return render(request, "pages/search.html", context)


def privacy(request):
    return render(request, "pages/privacy.html")
