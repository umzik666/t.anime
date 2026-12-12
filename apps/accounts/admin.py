from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import LoginHistory, Profile, User, UserSession, UserSettings


@admin.register(User)
class AccountAdmin(UserAdmin):
    list_display = ("username", "email", "email_verified_at", "is_active", "is_staff")
    fieldsets = UserAdmin.fieldsets + (("T.Anime", {"fields": ("phone", "email_verified_at", "password_changed_at")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Почта", {"fields": ("email",)}),)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "public")
    list_filter = ("public",)
    search_fields = ("display_name", "user__username")
    list_select_related = ("user",)


@admin.register(LoginHistory, UserSession)
class AccessLogAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "ip_address")
    search_fields = ("user__username", "ip_address")
    list_select_related = ("user",)


admin.site.register(UserSettings)
