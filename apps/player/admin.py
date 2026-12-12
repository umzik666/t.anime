from django.contrib import admin

from .models import WatchProgress


@admin.register(WatchProgress)
class ProgressAdmin(admin.ModelAdmin):
    list_display = ("user", "episode", "position", "duration", "completed", "updated_at")
    list_select_related = ("user", "episode__season__anime")
    readonly_fields = ("updated_at",)
    list_filter = ("completed",)
    search_fields = ("user__email", "episode__title", "episode__season__anime__title")
