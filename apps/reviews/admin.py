from django.contrib import admin

from .models import Comment, Review, ReviewLike


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("anime", "user", "rating", "spoiler", "created_at")
    list_filter = ("rating", "spoiler")
    search_fields = ("text", "user__username", "anime__title")
    list_select_related = ("anime", "user")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("review", "user", "created_at")
    search_fields = ("text", "user__username")
    list_select_related = ("review", "review__anime", "user")


admin.site.register(ReviewLike)
