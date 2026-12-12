from django.urls import path

from . import views

app_name = "anime"
urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("genres/", views.genres, name="genres"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/favorite/", views.favorite, name="favorite"),
]
