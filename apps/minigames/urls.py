from django.urls import path

from . import views

app_name = "minigames"
urlpatterns = [
    path("", views.index, name="index"),
    path("start/", views.start, name="start"),
    path("room/status/", views.status, name="room_status"),
    path("room/begin/", views.room_action, {"action": "begin"}, name="begin"),
    path("room/return/", views.room_action, {"action": "return"}, name="return"),
    path("room/again/", views.room_action, {"action": "again"}, name="again"),
    path("leave/", views.leave, name="leave"),
    path("duel/status/", views.status, name="duel_status"),
    path("duel/cancel/", views.cancel, name="duel_cancel"),
    path("answer/", views.play, {"action": "answer"}, name="answer"),
    path("next/", views.play, {"action": "next"}, name="next"),
    path("repeat/", views.play, {"action": "repeat"}, name="repeat"),
]
