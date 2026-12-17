from django.contrib import admin

from .models import Anime, AnimeRecommendation, Character, Episode, EpisodeSource, Favorite, Genre, Season, Studio


class RecommendationInline(admin.TabularInline):
    model = AnimeRecommendation
    fk_name = "anime"
    autocomplete_fields = ("target",)
    extra = 0
    max_num = 5


@admin.register(Anime)
class AnimeAdmin(admin.ModelAdmin):
    list_display = ("title", "year", "kind", "status", "rating", "home_featured")
    list_filter = ("kind", "status", "year", "genres")
    list_select_related = ("studio",)
    search_fields = ("title", "original_title", "slug")
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ("genres",)
    inlines = (RecommendationInline,)


class EpisodeInline(admin.TabularInline):
    model = Episode
    fields = ("number", "title", "duration", "video", "video_asset")
    extra = 0


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ("anime", "number", "title", "year")
    list_select_related = ("anime",)
    search_fields = ("anime__title", "title")
    autocomplete_fields = ("anime",)
    inlines = (EpisodeInline,)


class EpisodeSourceInline(admin.TabularInline):
    model = EpisodeSource
    extra = 0


@admin.register(Episode)
class EpisodeAdmin(admin.ModelAdmin):
    list_display = ("title", "season", "number", "duration")
    list_select_related = ("season__anime",)
    search_fields = ("title", "season__anime__title")
    autocomplete_fields = ("season",)
    inlines = (EpisodeSourceInline,)


admin.site.register((Character, Genre, Studio, Favorite))
