from django.urls import path

from . import views

app_name = "notifications"
urlpatterns = [
    path("", views.index, name="index"),
    path("settings/", views.settings, name="settings"),
    path("read/", views.read, name="read_all"),
    path("clear/", views.clear, name="clear_all"),
    path("<int:pk>/read/", views.read, name="read"),
    path("<int:pk>/clear/", views.clear, name="clear"),
]
