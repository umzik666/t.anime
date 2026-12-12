from django.urls import path

from . import views

app_name = "player"
urlpatterns = [
    path("<slug:slug>/", views.start, name="start"),
    path("<slug:slug>/<int:season>/<int:episode>/", views.watch, name="watch"),
    path("<slug:slug>/<int:season>/<int:episode>/progress/", views.progress, name="progress"),
]
