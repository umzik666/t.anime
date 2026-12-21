from django.contrib import admin

from .models import GameQuestion, GameScore


@admin.register(GameQuestion)
class GameQuestionAdmin(admin.ModelAdmin):
    list_display = ("prompt", "answer", "difficulty", "anime", "fragment", "active")
    list_filter = ("difficulty", "active")
    search_fields = ("prompt", "answer", "anime__title")
    list_select_related = ("anime",)

    @admin.display(description="Фрагмент", ordering="clip")
    def fragment(self, question):
        if not question.clip:
            return "Подсказка"
        return "Видео" if question.has_video else "Аудио"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "clip":
            kwargs["help_text"] = (
                "MP4, WebM, MP3, OGG или M4A. До ответа играет только звук. "
                "Если файл не выбран, игрок увидит текст вопроса и услышит демомелодию."
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)


@admin.register(GameScore)
class GameScoreAdmin(admin.ModelAdmin):
    list_display = ("user", "difficulty", "score", "correct", "rounds", "created_at")
    list_select_related = ("user",)
