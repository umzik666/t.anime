from django.apps import AppConfig


class AnimeConfig(AppConfig):
    name = "apps.anime"
    verbose_name = "Каталог аниме"

    def ready(self):
        from . import signals  # noqa: F401
