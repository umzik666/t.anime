from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.models import User
from apps.accounts.views import account_page
from apps.notifications.models import Notification

from .models import DemoPaymentMethod, Payment, Subscription, SubscriptionPlan


class DemoMethodForm(forms.Form):
    brand = forms.ChoiceField(label="Тестовый способ оплаты", choices=DemoPaymentMethod.Brand)


def current_subscription(request):
    return Subscription.objects.select_related("plan").filter(user=request.user).first()


def billing(request, title, tab="index", **context):
    subscription = current_subscription(request)
    return account_page(
        request, "subscriptions", title=title, nav="subscriptions", tab=tab, subscription=subscription,
        active=subscription and subscription.ends_at > timezone.now(),
        methods=DemoPaymentMethod.objects.filter(user=request.user),
        plans=SubscriptionPlan.objects.filter(active=True), **context,
    )


@login_required
@require_GET
def index(request):
    return billing(request, "Подписка и платежи")


@login_required
@require_GET
def payments(request):
    entries = Payment.objects.filter(user=request.user).select_related("plan")
    page = Paginator(entries, 12).get_page(request.GET.get("page"))
    return billing(request, "История платежей", tab="payments", page_obj=page)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def add_method(request):
    form = DemoMethodForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        with transaction.atomic():
            User.objects.select_for_update().get(pk=request.user.pk)
            methods = DemoPaymentMethod.objects.filter(user=request.user)
            methods.get_or_create(user=request.user, brand=form.cleaned_data["brand"],
                                  defaults={"primary": not methods.exists()})
        messages.success(request, "Тестовый способ оплаты добавлен.")
        return redirect("subscriptions:index")
    return billing(request, "Добавление способа оплаты", tab="method", form=form)


@login_required
@require_POST
def method_action(request, pk, action):
    with transaction.atomic():
        User.objects.select_for_update().get(pk=request.user.pk)
        methods = DemoPaymentMethod.objects.filter(user=request.user)
        method = get_object_or_404(methods, pk=pk)
        if action == "primary":
            methods.filter(primary=True).exclude(pk=pk).update(primary=False)
            methods.filter(pk=pk).update(primary=True)
        else:
            was_primary = method.primary
            method.delete()
            replacement = methods.first() if was_primary else None
            if replacement:
                methods.filter(pk=replacement.pk).update(primary=True)
    return redirect("subscriptions:index")


@login_required
@require_POST
def activate(request, slug):
    plan = get_object_or_404(SubscriptionPlan, slug=slug, active=True)
    user = request.user
    now = timezone.now()
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        current = current_subscription(request)
        if current and current.plan_id == plan.pk and current.ends_at > now:
            messages.info(request, "Тариф уже активен.")
            return redirect("subscriptions:index")
        Subscription.objects.update_or_create(user=user, defaults={
            "plan": plan, "starts_at": now, "ends_at": now + timedelta(days=plan.duration_days), "renew": True,
        })
        Payment.objects.create(user=user, plan=plan, amount=plan.price)
        if user.preferences.notify_subscriptions:
            Notification.objects.create(user=user, title="Тариф T+ активирован",
                                        body=f"Подключён тестовый тариф «{plan.name}».",
                                        category=Notification.Category.SUBSCRIPTION,
                                        link=reverse("subscriptions:index"))
    messages.success(request, "Тестовая подписка активирована.")
    return redirect("subscriptions:index")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def renew(request, enabled):
    subscription = get_object_or_404(Subscription, user=request.user, ends_at__gt=timezone.now())
    if request.method == "POST":
        Subscription.objects.filter(pk=subscription.pk).update(renew=enabled)
        messages.success(request, "Автопродление включено." if enabled else "Автопродление отключено.")
        return redirect("subscriptions:index")
    return billing(request, "Подписка и платежи", confirm_renew=enabled)
