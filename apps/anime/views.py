from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, F, Prefetch, Q, When
from django.db.models.functions import Collate, Upper
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.services import safe_next
from apps.core.query import contains_text

from .models import Anime, Episode, Favorite, Genre, Season

ORDERINGS = {
    "rating": ("-rating", "title", "pk"),
    "popular": (F("popularity_rank").asc(nulls_last=True), "-rating_count", "-rating", "pk"),
    "new": ("-year", "-created_at", "-pk"),
    "newest": ("-year", "-created_at", "-pk"),
    "title": ("title", "pk"),
}
EPISODE_RANGES = {
    "1-12": (1, 12),
    "13-24": (13, 24),
    "25-48": (25, 48),
    "49+": (49, 32767),
}
YEAR_RANGES = {
    "2020-2024": (2020, 2024),
    "2015-2019": (2015, 2019),
    "2010-2014": (2010, 2014),
    "before-2010": (1900, 2009),
}
CATALOG_YEARS = [
    ("2024", "2024"), ("2023", "2023"), ("2020-2022", "2020–2022"), ("before-2020", "До 2020"),
]
CATALOG_GENRES = ("action", "adventure", "romance", "comedy", "drama", "fantasy")


def anime_queryset():
    return Anime.objects.select_related("studio").prefetch_related("genres")


def rating_value(value):
    return int(value) if value in {str(n) for n in range(11)} else 0


def episode_filter_value(value):
    if value.isascii() and value.isdigit() and len(value) <= 4:
        return int(value)
    return None


def catalog_context(request, *, per_page=12, default_sort="popular"):
    filters = {key: request.GET.get(key, "").strip()[:100] for key in (
        "q", "genre", "year", "status", "kind", "rating", "episodes", "sort", "category",
        "episodes_min", "episodes_max", "period", "translation",
    )}
    filters["genres"] = [value[:60] for value in request.GET.getlist("genre")[:30]]
    filters["kinds"] = [value for value in request.GET.getlist("kind") if value in Anime.Kind.values]
    filters["periods"] = [value for value in request.GET.getlist("period") if value in YEAR_RANGES]
    filters["translations"] = [value for value in request.GET.getlist("translation") if value in {"dub", "sub"}]
    anime = anime_queryset()
    if query := filters["q"]:
        # С ICU поиск по кириллице не зависит от локали PostgreSQL.
        anime = anime.alias(
            search_title=Upper(Collate("title", "und-x-icu")),
            search_original=Upper(Collate("original_title", "und-x-icu")),
        ).filter(Q(search_title__contains=query.upper()) | Q(search_original__contains=query.upper()))
    if filters["genres"]:
        anime = anime.filter(genres__slug__in=filters["genres"]).distinct()
    if filters["year"] in {str(year) for year in range(1900, 2101)}:
        anime = anime.filter(year=int(filters["year"]))
    elif filters["year"] == "2020-2022":
        anime = anime.filter(year__range=(2020, 2022))
    elif filters["year"] == "before-2020":
        anime = anime.filter(year__lt=2020)
    if filters["status"] in Anime.Status.values:
        anime = anime.filter(status=filters["status"])
    format_counts = dict(anime.order_by().values_list("kind").annotate(total=Count("pk", distinct=True)))
    if filters["kinds"]:
        anime = anime.filter(kind__in=filters["kinds"])
    if filters["periods"]:
        period_query = Q()
        for period in filters["periods"]:
            period_query |= Q(year__range=YEAR_RANGES[period])
        anime = anime.filter(period_query)
    if filters["translations"]:
        anime = anime.filter(translation__in=[Anime.Translation.BOTH, *filters["translations"]])
    if rating := rating_value(filters["rating"]):
        anime = anime.filter(rating__gte=rating)
    if (episodes := filters["episodes"]) in EPISODE_RANGES:
        anime = anime.filter(episodes_count__range=EPISODE_RANGES[episodes])
    elif (count := episode_filter_value(episodes)) is not None:
        anime = anime.filter(episodes_count=count)
    minimum = episode_filter_value(filters["episodes_min"])
    maximum = episode_filter_value(filters["episodes_max"])
    if minimum is not None:
        anime = anime.filter(episodes_count__gte=minimum)
    if maximum is not None:
        anime = anime.filter(episodes_count__lte=maximum)
    filters["sort"] = filters["sort"] or default_sort
    order = ORDERINGS.get(filters["sort"], ORDERINGS["popular"])
    if filters["sort"] == "relevance" and filters["q"]:
        anime = anime.alias(relevance=Case(
            When(search_title=filters["q"].upper(), then=0),
            When(search_title__startswith=filters["q"].upper(), then=1),
            default=2,
        ))
        order = ("relevance", "year", "-rating", "pk")
    paginator = Paginator(anime.order_by(*order), per_page)
    return {
        "page_obj": paginator.get_page(request.GET.get("page")),
        "filters": filters,
        "format_counts": format_counts,
    }


def catalog(request):
    genres = list(Genre.objects.all())
    main = [genre for genre in genres if genre.slug in CATALOG_GENRES]
    main.sort(key=lambda genre: CATALOG_GENRES.index(genre.slug))
    extra = [genre for genre in genres if genre.slug not in CATALOG_GENRES]
    return render(request, "pages/catalog.html", {
        **catalog_context(request),
        "catalog_genres": main or genres,
        "extra_catalog_genres": extra if main else [],
        "year_groups": CATALOG_YEARS,
        "statuses": Anime.Status.choices,
        "kinds": Anime.Kind.choices,
    })


def genres(request):
    query = request.GET.get("q", "").strip()[:100]
    result = Genre.objects.annotate(anime_count=Count("anime"))
    if query:
        result = result.filter(contains_text(query, "title"))
    if request.GET.get("sort") == "popular":
        result = result.order_by("-anime_count", "title")
    elif request.GET.get("sort") != "alphabetical":
        result = result.order_by("pk")
    return render(request, "pages/genres.html", {
        "genres": result,
        "total_genres": Genre.objects.count(),
        "anime_count": Anime.objects.count(),
    })


def detail(request, slug):
    from apps.reviews.models import Review

    seasons = Season.objects.prefetch_related(Prefetch(
        "episodes", queryset=Episode.objects.select_related("season__anime"),
    ))
    anime = get_object_or_404(anime_queryset().prefetch_related(
        Prefetch("seasons", queryset=seasons), "characters",
    ), slug=slug)
    first_episode = next(
        (episode for season in anime.seasons.all() for episode in season.episodes.all()), None,
    )
    related = anime_queryset().exclude(pk=anime.pk).filter(
        genres__in=anime.genres.all(),
    ).distinct()[:5]
    reviews = Review.objects.filter(anime=anime)
    ratings = dict(reviews.order_by().values_list("rating").annotate(count=Count("pk")))
    review_count = sum(ratings.values())
    total_score = sum(stars * count for stars, count in ratings.items())
    rating_groups = [(n, ratings.get(n, 0)) for n in range(10, 6, -1)]
    rating_groups.append(("1–6", sum(ratings.get(n, 0) for n in range(1, 7))))
    order = {
        "helpful": ("-num_likes", "-created_at"),
        "rating": ("-rating", "-created_at"),
    }.get(request.GET.get("review_sort") or request.GET.get("sort"), ("-created_at",))
    reviews = reviews.select_related("user", "user__profile").prefetch_related("comments__user").annotate(
        num_likes=Count("likes", filter=Q(likes__value=1)),
        num_dislikes=Count("likes", filter=Q(likes__value=-1)),
    ).order_by(*order)
    if request.GET.get("spoiler") == "hide":
        reviews = reviews.filter(spoiler=False)
    is_favorite = False
    if request.user.is_authenticated:
        is_favorite = Favorite.objects.filter(user=request.user, anime=anime).exists()
    return render(request, "pages/anime_detail.html", {
        "anime": anime,
        "seasons": anime.seasons.all(),
        "first_episode": first_episode,
        "related": related,
        "reviews": reviews,
        "review_count": review_count,
        "review_average": total_score / review_count if review_count else None,
        "rating_distribution": [
            {"label": label, "percentage": round(100 * count / review_count)}
            for label, count in rating_groups
        ] if review_count else [],
        "is_favorite": is_favorite,
    })


@login_required
@require_POST
def favorite(request, slug):
    anime = get_object_or_404(Anime, slug=slug)
    if request.POST.get("action") == "remove":
        Favorite.objects.filter(anime=anime, user=request.user).delete()
    elif request.POST.get("action") == "add":
        Favorite.objects.get_or_create(anime=anime, user=request.user)
    else:
        favorite, created = Favorite.objects.get_or_create(anime=anime, user=request.user)
        if not created:
            favorite.delete()
    return redirect(safe_next(request, request.POST.get("next")) or anime)
