import re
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


class NoEchoInput(forms.TextInput):
    def format_value(self, value):
        return None


class CardForm(forms.Form):
    card_number = forms.CharField(label="Номер банковской карты", error_messages={"required": "Введите 16 цифр номера карты"}, widget=NoEchoInput(attrs={
        "placeholder": "0000 0000 0000 0000", "inputmode": "numeric", "autocomplete": "off", "maxlength": 19,
        "data-card-number": "",
    }))
    expiry = forms.CharField(label="Срок действия", error_messages={"required": "Введите срок в формате ММ / ГГ"}, widget=forms.TextInput(attrs={
        "placeholder": "ММ / ГГ", "inputmode": "numeric", "autocomplete": "off", "maxlength": 7, "data-card-expiry": "",
    }))
    cvc = forms.CharField(label="CVC / CVV", error_messages={"required": "Введите 3 цифры"}, widget=forms.PasswordInput(attrs={
        "placeholder": "Код с карты", "inputmode": "numeric", "autocomplete": "off", "maxlength": 3,
    }))
    holder = forms.CharField(label="Имя держателя карты", error_messages={"required": "Укажите имя и фамилию латиницей"}, widget=forms.TextInput(attrs={
        "placeholder": "Имя и фамилия", "autocomplete": "off", "maxlength": 26, "data-card-holder": "",
    }))
    renew = forms.BooleanField(label="Использовать для продления T+", required=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_card_number(self):
        digits = "".join(self.cleaned_data["card_number"].split())
        if not (digits.isdigit() and len(digits) == 16):
            raise forms.ValidationError("Введите 16 цифр номера карты")
        brand = card_brand(digits)
        if not brand:
            raise forms.ValidationError("Подходят только карты Visa, Mastercard и Элкарт")
        if DemoPaymentMethod.objects.filter(user=self.user, brand=brand, last4=digits[-4:]).exists():
            raise forms.ValidationError("Эта карта уже добавлена")
        self.cleaned_data["brand"] = brand
        return digits[-4:]

    def clean_expiry(self):
        parts = self.cleaned_data["expiry"].replace(" ", "").split("/")
        if len(parts) != 2 or not all(part.isdigit() and len(part) == 2 for part in parts) or not 1 <= int(parts[0]) <= 12:
            raise forms.ValidationError("Введите срок в формате ММ / ГГ")
        month, year = int(parts[0]), int(parts[1])
        today = timezone.localdate()
        if (2000 + year, month) < (today.year, today.month):
            raise forms.ValidationError("Срок действия карты истёк")
        return month, year

    def clean_cvc(self):
        cvc = self.cleaned_data["cvc"].strip()
        if not (cvc.isdigit() and len(cvc) == 3):
            raise forms.ValidationError("Введите 3 цифры")
        return ""

    def clean_holder(self):
        holder = " ".join(self.cleaned_data["holder"].split()).upper()
        if not HOLDER_RE.fullmatch(holder) or " " not in holder:
            raise forms.ValidationError("Укажите имя и фамилию латиницей")
        return holder


HOLDER_RE = re.compile(r"[A-Z][A-Z .'-]{1,25}")


def card_brand(digits):
    if digits.startswith("4"):
        return DemoPaymentMethod.Brand.VISA
    if 51 <= int(digits[:2]) <= 55 or 2221 <= int(digits[:4]) <= 2720:
        return DemoPaymentMethod.Brand.MASTERCARD
    if digits.startswith("9417"):
        return DemoPaymentMethod.Brand.ELCART
    return None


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
    return billing(request, "Подписка и платежи", methods_notice=request.session.pop("methods_notice", ""))


@login_required
@require_GET
def payments(request):
    entries = Payment.objects.filter(user=request.user).select_related("plan")
    page = Paginator(entries, 12).get_page(request.GET.get("page"))
    return billing(request, "История платежей", tab="payments", page_obj=page)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def add_method(request):
    form = CardForm(request.POST if request.method == "POST" else None, user=request.user)
    if form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            User.objects.select_for_update().get(pk=request.user.pk)
            methods = DemoPaymentMethod.objects.filter(user=request.user)
            previous = methods.filter(primary=True).first()
            primary = data["renew"] or previous is None
            if primary and previous:
                methods.filter(pk=previous.pk).update(primary=False)
            card = DemoPaymentMethod.objects.create(
                user=request.user, brand=data["brand"], last4=data["card_number"], holder=data["holder"],
                exp_month=data["expiry"][0], exp_year=data["expiry"][1], primary=primary,
            )
        if not previous:
            notice = f"Карта {card.label} добавлена и назначена основной."
        elif primary:
            notice = f"Основная карта изменена. Теперь подписка T+ оплачивается с {card.label}."
        else:
            notice = f"Карта {card.label} добавлена. Оплата T+ по-прежнему с {previous.label}."
        request.session["methods_notice"] = notice
        return redirect("subscriptions:index")
    return billing(request, "Добавление способа оплаты", tab="method", form=form,
                   primary_method=DemoPaymentMethod.objects.filter(user=request.user, primary=True).first())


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
    if action == "primary":
        request.session["methods_notice"] = f"Основная карта изменена. Теперь подписка T+ оплачивается с {method.label}."
    else:
        request.session["methods_notice"] = f"{method.label} удалена из способов оплаты."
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
