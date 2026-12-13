from django.contrib import admin

from .models import GameQuestion, GameScore


@admin.register(GameQuestion)
class GameQuestionAdmin(admin.ModelAdmin):
    list_display = ("prompt", "answer", "difficulty", "anime", "active")
    list_filter = ("difficulty", "active")
    search_fields = ("prompt", "answer", "anime__title")
    list_select_related = ("anime",)


@admin.register(GameScore)
class GameScoreAdmin(admin.ModelAdmin):
    list_display = ("user", "difficulty", "score", "correct", "rounds", "created_at")
    list_select_related = ("user",)
