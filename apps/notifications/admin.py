from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "category", "important", "read_at")
    list_filter = ("category", "important")
    search_fields = ("title", "body", "user__username")
    list_select_related = ("user",)
