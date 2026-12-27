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

    def test_collection_dialog_adds_only_to_owned_lists_without_redirecting(self):
        owned = AnimeList.objects.create(user=self.owner, name="Моё")
        other = AnimeList.objects.create(user=self.reader, name="Чужое")
        self.client.force_login(self.owner)
        url = reverse("collections:add", args=[self.anime.slug])
        headers = {"Accept": "application/json"}
        response = self.client.post(url, {"anime_list": other.pk}, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(AnimeListItem.objects.exists())
        for created in (True, False):
            response = self.client.post(url, {"anime_list": owned.pk}, headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"created": created})
        self.assertEqual(AnimeListItem.objects.get().anime_list, owned)

    def test_collection_index_previews_only_owned_lists_and_confirms_delete(self):
        owner_list = AnimeList.objects.create(user=self.owner, name="Read later")
        reader_list = AnimeList.objects.create(user=self.reader, name="Another list")
        for n in range(6):
            anime = Anime.objects.create(slug=f"preview-{n}", title=f"Preview {n}", year=2024, rating="8.00")
            AnimeListItem.objects.create(anime_list=owner_list, anime=anime)
        AnimeListItem.objects.create(anime_list=reader_list, anime=self.anime)
        self.client.force_login(self.owner)

        url = reverse("collections:index")
        response = self.client.get(url)
        collection, = list(response.context["page_obj"])
        self.assertEqual(collection.pk, owner_list.pk)
        self.assertEqual(collection.item_count, 6)
        self.assertEqual([item.anime.title for item in collection.preview_items],
                         ["Preview 5", "Preview 4", "Preview 3", "Preview 2"])
        self.assertNotContains(response, reader_list.name)
        action = reverse("collections:delete", args=[owner_list.pk])
        self.assertContains(response, f'type="button" data-open-dialog="delete-list-{owner_list.pk}"')
        self.assertContains(response, f'action="{action}"', count=1)
        dialog = response.content.decode().split(f'id="delete-list-{owner_list.pk}"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn(f'method="post" action="{action}"', dialog)
        self.assertIn("data-close-dialog autofocus", dialog)
        self.assertTrue(AnimeList.objects.filter(pk=owner_list.pk).exists())

    def test_create_list_dialog_is_ready_on_index_and_keeps_errors(self):
        self.client.force_login(self.owner)
        create = reverse("collections:create")
        page = self.client.get(reverse("collections:index"))
        self.assertContains(page, f'href="{create}" data-open-dialog="create-list"')
        dialog = page.content.decode().split('id="create-list"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn(f'method="post" action="{create}"', dialog)
        self.assertIn('name="name"', dialog)

        invalid = self.client.post(create, {"name": ""})
        self.assertTrue(invalid.context["form"].has_error("name"))
        self.assertContains(invalid, "data-active-dialog")
        self.assertNotContains(invalid, 'id="create-list"')

        response = self.client.post(create, {"name": "На вечер"})
        created = AnimeList.objects.get(user=self.owner, name="На вечер")
        self.assertRedirects(response, reverse("collections:detail", args=[created.pk]), fetch_redirect_response=False)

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

    def test_review_votes_and_comments_return_updates_in_place(self):
        review = Review.objects.create(user=self.owner, anime=self.anime, rating=8, text="Рецензия")
        self.client.force_login(self.reader)
        headers = {"Accept": "application/json"}
        url = reverse("reviews:like", args=[review.pk])
        for choice, vote, yes, no in [("like", 1, 1, 0), ("dislike", -1, 0, 1), ("dislike", None, 0, 0)]:
            response = self.client.post(url, {"vote": choice}, headers=headers)
            self.assertEqual(response.json(), {"vote": vote, "counts": {"like": yes, "dislike": no}})

        url = reverse("reviews:comment", args=[review.pk])
        self.assertEqual(self.client.post(url, {"text": "  "}, headers=headers).status_code, 400)
        response = self.client.post(url, {"text": " Спасибо! "}, headers=headers)
        self.assertEqual(response.json(), {"username": self.reader.username, "text": "Спасибо!"})
        self.assertEqual(review.comments.get().user, self.reader)
        self.assertEqual(Notification.objects.filter(user=self.owner).count(), 1)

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

    def test_demo_billing_keeps_only_last_digits_and_is_idempotent(self):
        self.client.force_login(self.owner)
        plan = SubscriptionPlan.objects.create(slug="trial", name="T+ тест", price=Decimal("199.00"))
        add_method = reverse("subscriptions:add_method")
        subscription_url = reverse("subscriptions:index")
        card = {"card_number": "4242 4242 4242 0468", "expiry": "09 / 49", "cvc": "873", "holder": "umar  n."}

        bad = self.client.post(add_method, {"card_number": "7351", "expiry": "13/29", "cvc": "1", "holder": "Умар"})
        self.assertEqual(set(bad.context["form"].errors), {"card_number", "expiry", "cvc", "holder"})
        self.assertNotContains(bad, "7351")
        self.assertContains(bad, "Исправить данные")
        self.assertFalse(DemoPaymentMethod.objects.filter(user=self.owner).exists())

        response = self.client.post(add_method, card)
        self.assertRedirects(response, subscription_url, fetch_redirect_response=False)
        method = DemoPaymentMethod.objects.get(user=self.owner)
        self.assertEqual((method.brand, method.last4, method.holder, method.expiry, method.primary),
                         (DemoPaymentMethod.Brand.VISA, "0468", "UMAR N.", "09/49", True))
        self.assertEqual(
            {field.name for field in DemoPaymentMethod._meta.concrete_fields},
            {"id", "user", "brand", "last4", "holder", "exp_month", "exp_year", "primary", "created_at"},
        )
        stored = [str(getattr(method, field.attname)) for field in DemoPaymentMethod._meta.concrete_fields]
        self.assertFalse(any("4242" in value or "873" in value for value in stored))
        self.assertContains(self.client.get(subscription_url), "Карта Visa •••• 0468 добавлена и назначена основной.")

        duplicate = self.client.post(add_method, card)
        self.assertEqual(duplicate.context["form"].errors["card_number"], ["Эта карта уже добавлена"])
        backup = dict(card, card_number="5555 5555 5555 9012")
        self.client.post(add_method, backup)
        self.assertTrue(DemoPaymentMethod.objects.get(user=self.owner, primary=True).last4 == "0468")
        self.assertContains(self.client.get(subscription_url), "Оплата T+ по-прежнему с Visa •••• 0468.")
        self.client.post(add_method, dict(card, card_number="9417 0000 0000 1111", renew="on"))
        primary = DemoPaymentMethod.objects.get(user=self.owner, primary=True)
        self.assertEqual((primary.brand, primary.last4), (DemoPaymentMethod.Brand.ELCART, "1111"))
        self.assertEqual(DemoPaymentMethod.objects.filter(user=self.owner).count(), 3)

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

        remove_url = reverse("subscriptions:method_remove", args=[method.pk])
        confirm = self.client.get(subscription_url)
        self.assertContains(confirm, f'type="button" data-open-dialog="remove-card-{method.pk}"')
        self.assertContains(confirm, f'action="{remove_url}"', count=1)
        dialog = confirm.content.decode().split(f'id="remove-card-{method.pk}"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn(f'<form method="post" action="{remove_url}"', dialog)
        self.assertIn("data-close-dialog autofocus", dialog)
        self.assertTrue(DemoPaymentMethod.objects.filter(pk=method.pk).exists())

        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(remove_url).status_code, 404)
        payments = self.client.get(reverse("subscriptions:payments"))
        self.assertEqual(list(payments.context["page_obj"]), [])
