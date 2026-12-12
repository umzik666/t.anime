from django.urls import path

from . import views

app_name = "minigames"
urlpatterns = [
    path("", views.index, name="index"),
    path("start/", views.start, name="start"),
    path("duel/status/", views.status, name="duel_status"),
    path("duel/cancel/", views.cancel, name="duel_cancel"),
    path("answer/", views.play, {"action": "answer"}, name="answer"),
    path("next/", views.play, {"action": "next"}, name="next"),
    path("repeat/", views.play, {"action": "repeat"}, name="repeat"),
]
