from django.contrib import admin

from .models import AnimeList, AnimeListItem


class AnimeListItemInline(admin.TabularInline):
    model = AnimeListItem
    autocomplete_fields = ("anime",)
    extra = 0


@admin.register(AnimeList)
class AnimeListAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "is_public", "updated_at")
    list_filter = ("is_public",)
    list_select_related = ("user",)
    search_fields = ("name", "description", "user__username")
    inlines = (AnimeListItemInline,)
