from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.forms import NotificationSettingsForm
from apps.accounts.services import safe_next
from apps.accounts.views import account_page
from apps.core.query import contains_text

from .models import Notification


def notice_context(request):
    notices = Notification.objects.filter(user=request.user)
    stats = notices.aggregate(total=Count("pk"), unread=Count("pk", filter=Q(read_at__isnull=True)),
                              important=Count("pk", filter=Q(important=True)))
    category = request.GET.get("category", "")
    sort = request.GET.get("sort", "recent")
    period = request.GET.get("period", "")
    q = request.GET.get("q", "").strip()[:100]
    
    if category in Notification.Category.values:
        notices = notices.filter(category=category)
    elif category == "unread":
        notices = notices.filter(read_at__isnull=True)
    elif category == "important":
        notices = notices.filter(important=True)
    if q:
        notices = notices.filter(contains_text(q, "title", "body"))
    if period in {"1", "7", "30"}:
        notices = notices.filter(created_at__gte=timezone.now() - timedelta(days=int(period)))
    notices = notices.order_by("created_at" if sort == "oldest" else "-created_at")
    return {
        "stats": stats, "page_obj": Paginator(notices, 6).get_page(request.GET.get("page")),
        "category": category, "sort": sort, "q": q, "period": period, "categories": Notification.Category.choices,
    }


@login_required
@require_GET
def index(request):
    return account_page(request, "notifications", title="Уведомления", nav="notifications", **notice_context(request))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def settings(request):
    form = NotificationSettingsForm(request.POST if request.method == "POST" else None, instance=request.user.preferences)
    if form.is_valid():
        form.save()
        messages.success(request, "Настройки уведомлений сохранены.")
        return redirect("notifications:index")
    return account_page(request, "notifications", title="Уведомления", nav="notifications", form=form,
                        **notice_context(request))


@login_required
@require_POST
def read(request, pk=None):
    notices = Notification.objects.filter(user=request.user, read_at__isnull=True)
    if pk is not None:
        notice = get_object_or_404(Notification, user=request.user, pk=pk)
        notices.filter(pk=pk).update(read_at=timezone.now())
        link = safe_next(request, notice.link)
        if link and request.POST.get("open"):
            return redirect(link)
    else:
        notices.update(read_at=timezone.now())
    return redirect("notifications:index")


@login_required
@require_POST
def clear(request, pk=None):
    notices = Notification.objects.filter(user=request.user)
    if pk is not None:
        notices = notices.filter(pk=pk)
    notices.delete()
    return redirect("notifications:index")
