from django.urls import path

from . import views

app_name = "minigames"
urlpatterns = [
    path("", views.index, name="index"),
    path("start/", views.start, name="start"),
    path("answer/", views.play, {"action": "answer"}, name="answer"),
    path("next/", views.play, {"action": "next"}, name="next"),
    path("repeat/", views.play, {"action": "repeat"}, name="repeat"),
]
