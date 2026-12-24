from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.views import account_page
from apps.anime.models import Anime
from apps.core.http import wants_json
from apps.core.query import contains_text
from apps.notifications.models import Notification

from .models import Comment, Review, ReviewLike


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ["rating", "text", "spoiler"]
        widgets = {"text": forms.Textarea(attrs={"rows": 6})}


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text"]


def portal(request):
    qs = Review.objects.filter(user=request.user)
    stats = qs.aggregate(
        review_count=Count("pk", distinct=True), average=Avg("rating"),
    )
    stats["likes"] = ReviewLike.objects.filter(review__user=request.user, value=ReviewLike.Value.LIKE).count()
    stats["comments"] = Comment.objects.filter(review__user=request.user).count()
    q = request.GET.get("q", "").strip()[:100]
    sort = request.GET.get("sort", "recent")
    rating = request.GET.get("rating", "")
    if q:
        qs = qs.filter(contains_text(q, "text", "anime__title"))
    if rating in {str(number) for number in range(1, 11)}:
        qs = qs.filter(rating=int(rating))
    order = {"recent": ["-created_at"], "rating": ["-rating", "-created_at"], "likes": ["-like_count", "-created_at"]}
    qs = qs.select_related("anime").annotate(
        like_count=Count("likes", filter=Q(likes__value=ReviewLike.Value.LIKE), distinct=True),
        comment_count=Count("comments", distinct=True),
    ).order_by(*order.get(sort, order["recent"]))
    return {
        "page_obj": Paginator(qs, 6).get_page(request.GET.get("page")),
        "stats": stats, "q": q, "sort": sort, "rating": rating,
        "ratings": [str(number) for number in range(1, 11)],
    }


@login_required
@require_GET
def mine(request):
    return account_page(request, "reviews", title="Мои отзывы", nav="reviews", **portal(request))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def create(request, slug):
    anime = get_object_or_404(Anime, slug=slug)
    existing = Review.objects.filter(user=request.user, anime=anime).first()
    if existing:
        return redirect("reviews:edit", pk=existing.pk)
    form = ReviewForm(request.POST if request.method == "POST" else None,
                      instance=Review(anime=anime, user=request.user))
    if form.is_valid():
        try:
            with transaction.atomic():
                review = form.save()
        except IntegrityError:
            form.add_error(None, "Отзыв на этот тайтл уже создан.")
        else:
            messages.success(request, "Отзыв опубликован.")
            return redirect(f"{anime.get_absolute_url()}#review-{review.pk}")
    return account_page(request, "review_form", title="Написать отзыв", nav="reviews", form=form, anime=anime)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit(request, pk):
    review = get_object_or_404(Review.objects.select_related("anime"), pk=pk, user=request.user)
    form = ReviewForm(request.POST if request.method == "POST" else None, instance=review)
    if form.is_valid():
        form.save()
        messages.success(request, "Отзыв обновлён.")
        return redirect("reviews:mine")
    return account_page(request, "reviews", title="Мои отзывы", nav="reviews", form=form, review=review, **portal(request))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def delete(request, pk):
    review = get_object_or_404(Review.objects.select_related("anime"), pk=pk, user=request.user)
    if request.method == "POST":
        review.delete()
        messages.success(request, "Отзыв удалён.")
        return redirect("reviews:mine")
    return account_page(request, "reviews", title="Мои отзывы", nav="reviews", deletion=review, **portal(request))


@login_required
@require_POST
def like(request, pk):
    review = get_object_or_404(Review.objects.select_related("anime"), pk=pk)
    value = ReviewLike.Value.DISLIKE if request.POST.get("vote") == "dislike" else ReviewLike.Value.LIKE
    with transaction.atomic():
        vote, created = ReviewLike.objects.select_for_update().get_or_create(
            review=review, user=request.user, defaults={"value": value}
        )
        if not created:
            if vote.value == value:
                vote.delete()
            else:
                vote.value = value
                vote.save(update_fields=["value"])
        if wants_json(request):
            counts = review.likes.aggregate(
                like=Count("pk", filter=Q(value=ReviewLike.Value.LIKE)),
                dislike=Count("pk", filter=Q(value=ReviewLike.Value.DISLIKE)),
            )
            return JsonResponse({"counts": counts, "vote": vote.value if vote.pk else None})
    return redirect(f"{review.anime.get_absolute_url()}#review-{review.pk}")


@login_required
@require_POST
def comment(request, pk):
    review = get_object_or_404(Review.objects.select_related("anime", "user__preferences"), pk=pk)
    form = CommentForm(request.POST, instance=Comment(review=review, user=request.user))
    link = f"{review.anime.get_absolute_url()}#review-{review.pk}"
    if form.is_valid():
        with transaction.atomic():
            comment = form.save()
            if review.user_id != request.user.pk and review.user.preferences.notify_reviews:
                Notification.objects.create(
                    user=review.user, category=Notification.Category.REVIEW,
                    title="Новый комментарий", body=f"@{request.user.username} ответил на ваш отзыв.",
                    link=link,
                )
        if wants_json(request):
            return JsonResponse({"username": request.user.username, "text": comment.text})
        messages.success(request, "Комментарий опубликован.")
    else:
        error = "Введите комментарий длиной до 1000 символов."
        if wants_json(request):
            return JsonResponse({"error": error}, status=400)
        messages.error(request, error)
    return redirect(link)
