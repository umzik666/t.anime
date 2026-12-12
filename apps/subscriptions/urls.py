from django.urls import path

from . import views

app_name = "subscriptions"
urlpatterns = [
    path("", views.index, name="index"),
    path("payments/", views.payments, name="payments"),
    path("method/add/", views.add_method, name="add_method"),
    path("method/<int:pk>/primary/", views.method_action, {"action": "primary"}, name="method_primary"),
    path("method/<int:pk>/remove/", views.method_action, {"action": "remove"}, name="method_remove"),
    path("plan/<slug:slug>/", views.activate, name="activate"),
    path("renew/disable/", views.renew, {"enabled": False}, name="cancel_renew"),
    path("renew/enable/", views.renew, {"enabled": True}, name="enable_renew"),
]
