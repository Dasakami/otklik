from django.urls import reverse

from feedback.models import Category, Suggestion, Vote

from .base import BaseTestCase, S, User


class PublicTests(BaseTestCase):
    def test_pages_render(self):
        for url in ("/", reverse("feedback:list"), self.public.get_absolute_url(), reverse("api:docs")):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_pending_hidden_from_others(self):
        self.assertEqual(self.client.get(self.pending.get_absolute_url()).status_code, 404)
        self.login(self.other)
        self.assertEqual(self.client.get(self.pending.get_absolute_url()).status_code, 404)
        self.login(self.author)
        self.assertContains(self.client.get(self.pending.get_absolute_url()), "на модерации")

    def test_filters(self):
        r = self.client.get(reverse("feedback:list"), {"q": "розетки", "category": "kampus", "sort": "new"})
        self.assertContains(r, "Розетки в читальном зале")
        r = self.client.get(reverse("feedback:list"), {"q": "космос"})
        self.assertContains(r, "Ничего не найдено")

    def test_anonymous_author_hidden(self):
        Suggestion.objects.filter(pk=self.public.pk).update(is_anonymous=True)
        r = self.client.get(self.public.get_absolute_url())
        self.assertContains(r, "Аноним")
        self.assertNotContains(r, "@author")

    def test_custom_404(self):
        self.assertContains(self.client.get("/nope/"), "Страница не найдена", status_code=404)


class SubmitTests(BaseTestCase):
    def test_login_required(self):
        self.assertIn(reverse("accounts:login"), self.client.get(reverse("feedback:create"))["Location"])

    def test_submit(self):
        self.login(self.other)
        r = self.client.post(reverse("feedback:create"), self.data(category=self.cat.pk))
        s = Suggestion.objects.get(title="Питьевые фонтанчики на этажах")
        self.assertRedirects(r, s.get_absolute_url())
        self.assertEqual((s.status, s.author), (S.PENDING, self.other))

    def test_validation(self):
        self.login(self.other)
        r = self.client.post(reverse("feedback:create"), self.data(category=self.closed.pk, title="Коротко", body="мало"))
        errors = r.context["form"].errors
        self.assertTrue({"category", "title", "body"} <= set(errors))
        r = self.client.post(reverse("feedback:create"), self.data(category=self.cat.pk, title="Розетки в читальном зале"))
        self.assertIn("title", r.context["form"].errors)

    def test_author_edits_only_pending(self):
        self.login(self.author)
        r = self.client.post(reverse("feedback:edit", args=[self.pending.pk]),
                             self.data(category=self.cat.pk, title="Больше скамеек и столов во дворе"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get(reverse("feedback:edit", args=[self.public.pk])).status_code, 403)
        self.login(self.other)
        self.assertEqual(self.client.get(reverse("feedback:edit", args=[self.pending.pk])).status_code, 404)

    def test_author_deletes_pending(self):
        self.login(self.author)
        self.client.post(reverse("feedback:delete", args=[self.pending.pk]))
        self.assertFalse(Suggestion.objects.filter(pk=self.pending.pk).exists())


class VoteCommentTests(BaseTestCase):
    def test_vote_toggle_and_ajax(self):
        self.login(self.other)
        url = reverse("feedback:vote", args=[self.public.pk])
        self.client.post(url)
        self.assertEqual(Vote.objects.count(), 1)
        r = self.client.post(url, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"voted": False, "votes": 0})

    def test_vote_requires_login_and_public(self):
        self.assertEqual(self.client.post(reverse("feedback:vote", args=[self.public.pk])).status_code, 302)
        self.assertEqual(Vote.objects.count(), 0)
        self.login(self.author)
        r = self.client.post(reverse("feedback:vote", args=[self.pending.pk]), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)

    def test_comment(self):
        self.login(self.other)
        self.client.post(reverse("feedback:comment", args=[self.public.pk]), {"body": "Очень нужно!"})
        self.assertEqual(self.public.comments.count(), 1)
        r = self.client.post(reverse("feedback:comment", args=[self.public.pk]), {"body": " "})
        self.assertIn("body", r.context["comment_form"].errors)


class ModerationTests(BaseTestCase):
    def test_access(self):
        for url in (reverse("feedback:queue"), reverse("feedback:analytics"), reverse("feedback:categories")):
            self.assertEqual(self.client.get(url).status_code, 302)
            self.login(self.other)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.login(self.mod)
            self.assertEqual(self.client.get(url).status_code, 200)
            self.client.logout()

    def test_change_status_via_form(self):
        self.login(self.mod)
        self.client.post(reverse("feedback:change_status", args=[self.public.pk]), {"status": "planned", "note": "В плане"})
        self.public.refresh_from_db()
        self.assertEqual(self.public.status, S.PLANNED)
        self.client.post(reverse("feedback:change_status", args=[self.pending.pk]), {"status": "rejected", "note": ""})
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, S.PENDING)  # без причины не отклоняется

    def test_regular_user_cannot_change_status(self):
        self.login(self.author)
        self.assertEqual(self.client.post(reverse("feedback:change_status", args=[self.pending.pk]), {"status": "published"}).status_code, 403)

    def test_bulk_publish_and_queue(self):
        self.login(self.mod)
        self.assertContains(self.client.get(reverse("feedback:queue")), "Больше скамеек")
        self.client.post(reverse("feedback:bulk_publish"), {"ids": [self.pending.pk, self.public.pk]})
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, S.PUBLISHED)

    def test_hide_comment_keeps_trace(self):
        c = self.public.comments.create(author=self.other, body="спам и реклама")
        self.login(self.mod)
        self.client.post(reverse("feedback:comment_hide", args=[c.pk]), {"reason": "x"})  # слишком короткая причина
        c.refresh_from_db()
        self.assertFalse(c.is_hidden)
        self.client.post(reverse("feedback:comment_hide", args=[c.pk]), {"reason": "Реклама, не по теме"})
        c.refresh_from_db()
        self.assertTrue(c.is_hidden)
        self.assertTrue(self.public.mod_log.filter(action="comment_hidden").exists())
        self.client.logout()
        page = self.client.get(self.public.get_absolute_url()).content.decode()
        self.assertIn("Реклама, не по теме", page)
        self.assertNotIn("спам и реклама", page)

    def test_category_crud(self):
        self.login(self.mod)
        self.client.post(reverse("feedback:category_create"), {"name": "Спорт", "icon": "⚽", "order": 1, "is_active": "on"})
        cat = Category.objects.get(name="Спорт")
        self.assertTrue(cat.slug)
        r = self.client.post(reverse("feedback:category_create"), {"name": "спорт", "icon": "⚽", "order": 1})
        self.assertIn("name", r.context["form"].errors)
        self.client.post(reverse("feedback:category_delete", args=[cat.pk]))
        self.assertFalse(Category.objects.filter(pk=cat.pk).exists())
        self.client.post(reverse("feedback:category_delete", args=[self.cat.pk]))  # есть предложения — защищена
        self.assertTrue(Category.objects.filter(pk=self.cat.pk).exists())


class AuthTests(BaseTestCase):
    def test_register(self):
        r = self.client.post(reverse("accounts:register"), {"username": "new", "first_name": "Н", "last_name": "П",
                             "email": "n@ex.org", "password1": "Zx-98765-qwerty", "password2": "Zx-98765-qwerty",
                             "specialty": "ПОВТ", "course": "4", "group_name": "повт-4-24"})
        self.assertContains(r, "Подтвердите почту")
        user = User.objects.get(username="new")
        self.assertFalse(user.is_active)  # до подтверждения почты войти нельзя
        self.assertEqual(user.profile.group_name, "ПОВТ-4-24")
