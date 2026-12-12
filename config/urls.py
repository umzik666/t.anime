from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "T.Anime"
admin.site.site_title = "T.Anime"
admin.site.index_title = "Управление сайтом"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("account/", include("apps.accounts.urls")),
    path("lists/", include("apps.collections.urls")),
    path("reviews/", include("apps.reviews.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("plus/", include("apps.subscriptions.urls")),
    path("quiz/", include("apps.minigames.urls")),
    path("watch/", include("apps.player.urls")),
    path("anime/", include("apps.anime.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
