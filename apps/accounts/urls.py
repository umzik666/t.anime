from django.urls import path

from . import auth_views as auth
from . import google
from . import views

app_name = "accounts"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", auth.login_view, name="login"),
    path("login/code/", auth.login_otp, name="login_otp"),
    path("logout/", auth.logout_view, name="logout"),
    path("register/", auth.register, name="register"),
    path("register/verify/", auth.verify_email, name="verify_email"),
    path("register/success/", auth.registered, name="registered"),
    path("reset/", auth.password_reset, name="password_reset"),
    path("reset/code/", auth.password_reset_code, name="password_reset_code"),
    path("reset/password/", auth.password_reset_new, name="password_reset_new"),
    path("google/start/", google.google_start, name="google_start"),
    path("google/callback/", google.google_callback, name="google_callback"),
    path("profile/", views.profile, name="profile"),
    path("profile/avatar/remove/", views.remove_avatar, name="remove_avatar"),
    path("u/<str:username>/", views.public_profile, name="public_profile"),
    path("favorites/", views.favorites, name="favorites"),
    path("favorites/export/", views.export_favorites, name="export_favorites"),
    path("history/", views.history, name="history"),
    path("history/clear/", views.remove_history, name="clear_history"),
    path("history/<int:pk>/remove/", views.remove_history, name="remove_history"),
    path("continue/", views.history, {"mode": "continue"}, name="continue"),
    path("settings/", views.settings, name="settings"),
    path("security/", views.security, name="security"),
    path("security/devices/", views.security, {"devices": True}, name="devices"),
    path("security/devices/revoke/", views.revoke_session, name="revoke_sessions"),
    path("security/devices/<int:pk>/revoke/", views.revoke_session, name="revoke_session"),
    path("security/password/", views.password_change, name="password_change"),
    path("security/email/", views.email_change, name="email_change"),
    path("security/email/code/", views.email_change_code, name="email_change_code"),
    path("security/2fa/setup/", views.setup_otp, name="setup_otp"),
    path("security/2fa/disable/", views.disable_otp, name="disable_otp"),
    path("security/delete/", views.delete_account, name="delete_account"),
    path("deleted/", views.deleted, name="deleted"),
]
