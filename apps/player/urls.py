from django.urls import path

from . import views

app_name = "player"
urlpatterns = [
    path("settings/preferences/", views.preferences, name="preferences"),
    path("<slug:slug>/", views.start, name="start"),
    path("<slug:slug>/<int:season>/<int:episode>/", views.watch, name="watch"),
    path("<slug:slug>/<int:season>/<int:episode>/video/", views.media, name="media"),
    path("<slug:slug>/<int:season>/<int:episode>/video/<int:source_pk>/", views.media, name="source_media"),
    path("<slug:slug>/<int:season>/<int:episode>/progress/", views.progress, name="progress"),
]
