from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.anime.models import Anime
from apps.collections.models import AnimeList, AnimeListItem
from apps.notifications.models import Notification
from apps.reviews.models import Comment, Review, ReviewLike
from apps.subscriptions.models import DemoPaymentMethod, Payment, Subscription, SubscriptionPlan


class AccountFeatureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(
            username="owner", email="owner@example.invalid",
        )
        cls.reader = get_user_model().objects.create_user(
            username="reader", email="reader@example.invalid",
        )
        cls.anime = Anime.objects.create(slug="demo-anime", title="Тестовое аниме", year=2024, rating="8.00")

    def test_private_collections_are_visible_and_editable_only_to_their_owner(self):
        private_list = AnimeList.objects.create(user=self.owner, name="Личное")
        public_list = AnimeList.objects.create(user=self.owner, name="Открытый список", is_public=True)
        private_url = reverse("collections:detail", args=[private_list.pk])
        public_url = reverse("collections:detail", args=[public_list.pk])
        self.assertEqual(self.client.get(private_url).status_code, 404)
        self.assertContains(self.client.get(public_url), public_list.name)

        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(private_url).status_code, 404)
        self.assertEqual(self.client.post(reverse("collections:edit", args=[public_list.pk]), {
            "name": "Чужое изменение",
        }).status_code, 404)
        self.assertEqual(self.client.post(reverse("collections:delete", args=[public_list.pk])).status_code, 404)
        response = self.client.post(reverse("collections:add", args=[self.anime.slug]), {"anime_list": public_list.pk})
        self.assertTrue(response.context["form"].has_error("anime_list"))
        self.assertFalse(AnimeListItem.objects.exists())

        self.client.force_login(self.owner)
        self.assertContains(self.client.get(private_url), private_list.name)
        for _ in range(2):
            response = self.client.post(reverse("collections:add", args=[self.anime.slug]), {
                "anime_list": private_list.pk,
            })
            self.assertRedirects(response, self.anime.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(AnimeListItem.objects.filter(anime_list=private_list, anime=self.anime).count(), 1)

    def test_review_validation_and_writes_are_authorized(self):
        self.client.force_login(self.owner)
        create = reverse("reviews:create", args=[self.anime.slug])
        response = self.client.post(create, {"rating": 11, "text": "Оценка за пределами шкалы"})
        self.assertTrue(response.context["form"].has_error("rating"))
        self.assertFalse(Review.objects.exists())

        response = self.client.post(create, {"rating": 9, "text": "Исходный отзыв", "spoiler": "on"})
        review = Review.objects.get(user=self.owner, anime=self.anime)
        self.assertTrue(review.spoiler)
        self.assertRedirects(
            response, f"{self.anime.get_absolute_url()}#review-{review.pk}", fetch_redirect_response=False,
        )
        edit = reverse("reviews:edit", args=[review.pk])
        delete = reverse("reviews:delete", args=[review.pk])
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(edit, {"rating": 1, "text": "Чужая правка"}).status_code, 404)
        self.assertEqual(self.client.post(delete).status_code, 404)
        review.refresh_from_db()
        self.assertEqual(review.text, "Исходный отзыв")

        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(delete).status_code, 200)
        self.assertTrue(Review.objects.filter(pk=review.pk).exists())
        self.assertRedirects(self.client.post(delete), reverse("reviews:mine"), fetch_redirect_response=False)
        self.assertFalse(Review.objects.filter(pk=review.pk).exists())

    def test_review_comment_notification_can_only_be_read_by_its_recipient(self):
        review = Review.objects.create(user=self.owner, anime=self.anime, rating=8, text="Рецензия")
        comment_url = reverse("reviews:comment", args=[review.pk])
        like_url = reverse("reviews:like", args=[review.pk])
        self.client.force_login(self.reader)
        self.client.post(comment_url, {"text": "Ответ на рецензию"})
        self.assertTrue(Comment.objects.filter(review=review, user=self.reader).exists())
        notice = Notification.objects.get(user=self.owner, category=Notification.Category.REVIEW)
        self.assertEqual(notice.link, f"{self.anime.get_absolute_url()}#review-{review.pk}")
        self.assertIsNone(notice.read_at)

        read_url = reverse("notifications:read", args=[notice.pk])
        self.assertEqual(self.client.post(read_url).status_code, 404)
        self.assertFalse(Notification.objects.filter(pk=notice.pk, read_at__isnull=False).exists())
        self.client.post(like_url)
        self.assertTrue(ReviewLike.objects.filter(review=review, user=self.reader).exists())
        self.client.post(like_url)
        self.assertFalse(ReviewLike.objects.filter(review=review, user=self.reader).exists())

        self.owner.preferences.notify_reviews = False
        self.owner.preferences.save(update_fields=["notify_reviews"])
        self.client.post(comment_url, {"text": "Ответ при отключённых уведомлениях"})
        self.assertEqual(Comment.objects.filter(review=review).count(), 2)
        self.assertEqual(Notification.objects.filter(user=self.owner, category=Notification.Category.REVIEW).count(), 1)

        self.client.force_login(self.owner)
        self.assertRedirects(self.client.post(read_url, {"open": "1"}), notice.link, fetch_redirect_response=False)
        notice.refresh_from_db()
        self.assertIsNotNone(notice.read_at)

    def test_demo_billing_records_only_preset_methods_and_is_idempotent(self):
        self.client.force_login(self.owner)
        plan = SubscriptionPlan.objects.create(slug="trial", name="T+ тест", price=Decimal("199.00"))
        add_method = reverse("subscriptions:add_method")
        form = self.client.get(add_method).context["form"]
        self.assertEqual(set(form.fields), {"brand"})
        subscription_url = reverse("subscriptions:index")
        response = self.client.post(add_method, {"brand": "visa", "card_number": "4" * 16, "cvc": "8" * 3})
        self.assertRedirects(response, subscription_url, fetch_redirect_response=False)
        method = DemoPaymentMethod.objects.get(user=self.owner)
        self.assertEqual(method.brand, DemoPaymentMethod.Brand.VISA)
        self.assertTrue(method.primary)
        self.assertEqual(
            {field.name for field in DemoPaymentMethod._meta.concrete_fields},
            {"id", "user", "brand", "primary", "created_at"},
        )

        activate = reverse("subscriptions:activate", args=[plan.slug])
        for _ in range(2):
            self.assertRedirects(self.client.post(activate), subscription_url, fetch_redirect_response=False)
        subscription = Subscription.objects.get(user=self.owner)
        self.assertEqual(subscription.plan, plan)
        self.assertEqual(Payment.objects.get(user=self.owner).amount, plan.price)
        self.assertTrue(Notification.objects.filter(user=self.owner, category=Notification.Category.SUBSCRIPTION).exists())

        disable_renewal = reverse("subscriptions:cancel_renew")
        self.assertEqual(self.client.get(disable_renewal).status_code, 200)
        subscription.refresh_from_db()
        self.assertTrue(subscription.renew)
        self.assertRedirects(self.client.post(disable_renewal), subscription_url, fetch_redirect_response=False)
        subscription.refresh_from_db()
        self.assertFalse(subscription.renew)

        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(reverse("subscriptions:method_remove", args=[method.pk])).status_code, 404)
        payments = self.client.get(reverse("subscriptions:payments"))
        self.assertEqual(list(payments.context["page_obj"]), [])
