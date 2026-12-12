from django.conf import settings
from django.db import models
from django.db.models import F, Q


class SubscriptionPlan(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField("название тарифа", max_length=80)
    description = models.TextField("описание", max_length=1500, blank=True)
    price = models.DecimalField("стоимость в сомах", max_digits=9, decimal_places=2)
    duration_days = models.PositiveSmallIntegerField("дней", default=30)
    active = models.BooleanField("доступен", default=True)

    class Meta:
        ordering = ["price"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0, duration_days__gt=0), name="subscriptions_plan_values"),
        ]

    def __str__(self):
        return self.name


class Subscription(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="subscriptions")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(db_index=True)
    renew = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="subscriptions_valid_period"),
        ]


class Payment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payments")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]
        constraints = [models.CheckConstraint(condition=Q(amount__gte=0), name="subscriptions_payment_nonnegative")]


class DemoPaymentMethod(models.Model):
    class Brand(models.TextChoices):
        VISA = "visa", "Visa •••• 4821"
        MASTERCARD = "mastercard", "Mastercard •••• 9012"
        WALLET = "wallet", "Тестовый электронный кошелёк"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="demo_payment_methods")
    brand = models.CharField(max_length=16, choices=Brand)
    primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-primary", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "brand"], name="subscriptions_method_user_brand"),
            models.UniqueConstraint(fields=["user"], condition=Q(primary=True), name="subscriptions_primary_method"),
        ]
