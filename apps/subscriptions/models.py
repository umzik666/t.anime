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
        VISA = "visa", "Visa"
        MASTERCARD = "mastercard", "Mastercard"
        ELCART = "elcart", "Элкарт"
        WALLET = "wallet", "Тестовый электронный кошелёк"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="demo_payment_methods")
    brand = models.CharField(max_length=16, choices=Brand)
    last4 = models.CharField("последние 4 цифры", max_length=4, blank=True)
    holder = models.CharField("держатель", max_length=26, blank=True)
    exp_month = models.PositiveSmallIntegerField(null=True, blank=True)
    exp_year = models.PositiveSmallIntegerField(null=True, blank=True)
    primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-primary", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "brand", "last4"], name="subscriptions_method_user_card"),
            models.UniqueConstraint(fields=["user"], condition=Q(primary=True), name="subscriptions_primary_method"),
        ]

    def __str__(self):
        return self.label

    @property
    def label(self):
        if self.brand == self.Brand.WALLET or not self.last4:
            return self.get_brand_display()
        return f"{self.get_brand_display()} •••• {self.last4}"

    @property
    def expiry(self):
        return f"{self.exp_month:02d}/{self.exp_year:02d}" if self.exp_month and self.exp_year is not None else ""
