"""Проверки безопасности и честности модерации: анонимность, конфликт интересов, следы, нагрузка."""
import threading
import time
from io import StringIO

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections
from django.test import TransactionTestCase
from django.urls import reverse

from feedback import services
from feedback.models import Category, Comment, ModerationLog, Suggestion

from .base import BaseTestCase, S, User


class AnonymityTests(BaseTestCase):
    def setUp(self):
        self.anon = services.submit(author=self.author, title="Анонимно о преподавании физики",
                                    body="Хочу анонимно предложить изменить формат лабораторных работ по физике.",
                                    category=self.cat, is_anonymous=True)  # fmt: skip
        services.change_status(self.anon, S.PUBLISHED, self.mod)
        services.add_comment(self.anon, self.author, "Поясню своё предложение подробнее")
        self.author.first_name, self.author.last_name = "Секрет", "Секретов"
        self.author.save()

    def test_author_comment_does_not_reveal_name_on_site(self):
        page = self.client.get(self.anon.get_absolute_url()).content.decode()
        self.assertIn("Автор предложения", page)
        self.assertNotIn("Секретов", page)

    def test_author_comment_does_not_reveal_name_in_api(self):
        data = self.client.get(f"/api/suggestions/{self.anon.pk}/comments/").json()
        self.assertEqual(data[-1]["author"], "Автор предложения")
        self.assertNotIn("Секретов", str(data))
        self.assertNotIn(self.author.username, [c["author"] for c in data])
        detail = self.client.get(f"/api/suggestions/{self.anon.pk}/").json()
        self.assertEqual(detail["author"], "Аноним")

    def test_moderator_sees_real_author(self):
        self.login(self.mod)
        page = self.client.get(self.anon.get_absolute_url()).content.decode()
        self.assertIn("Секретов", page)


class ConflictOfInterestTests(BaseTestCase):
    def test_moderator_cannot_moderate_own_suggestion(self):
        own = services.submit(author=self.mod, title="Идея самого модератора",
                              body="Модератор тоже может предлагать идеи, но не одобрять их сам.", category=self.cat)  # fmt: skip
        with self.assertRaises(ValidationError):
            services.change_status(own, S.PUBLISHED, self.mod)
        self.login(self.mod)
        self.client.post(reverse("feedback:change_status", args=[own.pk]), {"status": S.PUBLISHED, "note": ""})
        self.assertEqual(services.bulk_publish(Suggestion.objects.filter(pk=own.pk), self.mod), 0)
        own.refresh_from_db()
        self.assertEqual(own.status, S.PENDING)
        second = User.objects.create_user("mod2", password="x")
        second.groups.add(Group.objects.get(name=services.MODERATORS_GROUP))
        services.change_status(own, S.PUBLISHED, second)
        own.refresh_from_db()
        self.assertEqual(own.status, S.PUBLISHED)


class TraceTests(BaseTestCase):
    def test_author_edit_before_moderation_is_logged(self):
        self.login(self.author)
        self.client.post(reverse("feedback:edit", args=[self.pending.pk]),
                         self.data(category=self.cat.pk, title="Больше скамеек и урн во дворе"))  # fmt: skip
        entry = self.pending.mod_log.get(action="author_edited")
        self.assertIn("Больше скамеек во дворе", entry.note)

    def test_hidden_comment_text_is_hidden_in_api_but_kept_in_db(self):
        c = services.add_comment(self.public, self.other, "Оскорбительный текст")
        services.hide_comment(c, self.mod, "Оскорбление участника")
        data = self.client.get(f"/api/suggestions/{self.public.pk}/comments/").json()
        hidden = [x for x in data if x["id"] == c.pk][0]
        self.assertIsNone(hidden["body"])
        self.assertTrue(Comment.objects.filter(pk=c.pk, body="Оскорбительный текст").exists())
        services.restore_comment(c, self.mod)
        self.assertEqual(ModerationLog.objects.filter(suggestion=self.public).count(), 2)


class AbuseTests(BaseTestCase):
    def test_comment_flood_is_limited(self):
        for i in range(services.COMMENT_LIMIT):
            services.add_comment(self.public, self.other, f"комментарий номер {i}")
        with self.assertRaises(ValidationError):
            services.add_comment(self.public, self.other, "ещё один")
        services.add_comment(self.public, self.mod, "модератора лимит не касается")

    def test_xss_is_escaped(self):
        s = services.submit(author=self.other, title="<script>alert(1)</script> тест",
                            body="<img src=x onerror=alert(1)> описание достаточно длинное", category=self.cat)  # fmt: skip
        services.change_status(s, S.PUBLISHED, self.mod)
        page = self.client.get(s.get_absolute_url()).content.decode()
        self.assertNotIn("<script>alert(1)", page)
        self.assertIn("&lt;script&gt;", page)

    def test_kyrgyz_search_any_case(self):
        s = services.submit(author=self.other, title="Өнүгүү борборун ачуу керек",
                            body="Студенттер үчүн өнүгүү борбору керек, бул маанилүү маселе", category=self.cat)  # fmt: skip
        services.change_status(s, S.PUBLISHED, self.mod)
        for term in ("өнүгүү", "ӨНҮГҮҮ", "Өнүгүү"):
            self.assertContains(self.client.get(reverse("feedback:list"), {"q": term}), "Өнүгүү борборун")

    def test_long_title_and_body(self):
        s = services.submit(author=self.other, title="Т" * 150, body="Очень длинный текст. " * 230, category=self.cat)
        services.change_status(s, S.PUBLISHED, self.mod)
        self.assertEqual(self.client.get(s.get_absolute_url()).status_code, 200)


class DemoCommandsTests(BaseTestCase):
    def test_seed_refuses_on_production_and_remove_demo(self):
        with self.settings(DEBUG=False), self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())
        call_command("seed_demo", force=True, stdout=StringIO())
        self.assertTrue(User.objects.filter(username="admin").exists())
        call_command("remove_demo", yes=True, stdout=StringIO())
        self.assertFalse(User.objects.filter(username__in=["admin", "moderator", "aisha"]).exists())
        self.assertTrue(Suggestion.objects.filter(pk=self.public.pk).exists())  # не демо-данные остались


class ConcurrentVotesTests(TransactionTestCase):
    def test_parallel_votes_are_counted_exactly(self):
        author = User.objects.create_user("a", password="x")
        mod = User.objects.create_user("m", password="x", is_staff=True)
        cat = Category.objects.create(name="Кампус", slug="kampus")
        s = services.submit(author=author, title="Параллельные голоса", body="Проверка одновременного голосования " * 2,
                            category=cat)  # fmt: skip
        services.change_status(s, S.PUBLISHED, mod)
        voters = [User.objects.create_user(f"v{i}", password="x") for i in range(15)]
        errors = []

        def vote(user):
            close_old_connections()
            try:
                for attempt in range(100):
                    try:
                        services.toggle_vote(Suggestion.objects.get(pk=s.pk), user)
                        break
                    except Exception as exc:  # общая база SQLite в памяти занята — повторяем
                        if "locked" not in str(exc):
                            raise
                        time.sleep(0.02 * (attempt % 10 + 1))
            except Exception as exc:
                errors.append(repr(exc))
            finally:
                close_old_connections()

        threads = [threading.Thread(target=vote, args=(u,)) for u in voters]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        s.refresh_from_db()
        self.assertEqual(errors, [])
        self.assertEqual((s.votes_count, s.votes.count()), (15, 15))
