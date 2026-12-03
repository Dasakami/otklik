"""Проверки по замечаниям руководителя: права, регистрация, накрутка, гонки, анонимность,
удаление аккаунтов, перебор паролей, резервные копии, жалобы, дубли, отчёты."""
import re
import tempfile
import threading
import time
import zipfile
from io import StringIO
from pathlib import Path

from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from feedback import reports, services
from feedback.models import (
    Category,
    Comment,
    CommentReport,
    ModerationLog,
    Notification,
    StatusChange,
    Suggestion,
    Vote,
)

from .base import BaseTestCase, S, User

EMAIL = {"EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}


class RolesTests(BaseTestCase):
    """№ 16, 26: права администратора, сотрудника и модератора разделены."""

    def test_staff_without_group_cannot_moderate(self):
        staff = User.objects.create_user("staff", password=self.password, is_staff=True)
        self.assertFalse(services.is_moderator(staff))
        self.login(staff)
        self.assertEqual(self.client.get(reverse("feedback:queue")).status_code, 403)
        self.client.post(reverse("feedback:change_status", args=[self.pending.pk]), {"status": S.PUBLISHED})
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, S.PENDING)

    def test_admin_panel_cannot_change_status(self):
        """Модератор с доступом в админ-панель не может обойти модерацию через неё."""
        self.mod.is_staff = True
        self.mod.save()
        own = services.submit(author=self.mod, title="Своё предложение модератора",
                              body="Пробуем опубликовать своё предложение через админ-панель.", category=self.cat)  # fmt: skip
        self.login(self.mod)
        url = reverse("admin:feedback_suggestion_change", args=[own.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.post(url, {"title": own.title, "body": own.body, "category": self.cat.pk, "status": S.PUBLISHED})
        own.refresh_from_db()
        self.assertEqual(own.status, S.PENDING)

    def test_superuser_self_moderation_is_logged(self):
        """№ 9: исключение для администратора записывается в журнал."""
        admin = User.objects.create_superuser("root", password=self.password)
        own = services.submit(author=admin, title="Идея администратора колледжа",
                              body="Администратор единственный, поэтому рассматривает своё предложение.", category=self.cat)  # fmt: skip
        services.change_status(own, S.PUBLISHED, admin)
        self.assertTrue(ModerationLog.objects.filter(suggestion=own, action=ModerationLog.Action.SELF_MODERATED).exists())


@override_settings(**EMAIL)
class RegistrationTests(BaseTestCase):
    """№ 17, 18, 19: подтверждение почты, повторная регистрация, восстановление пароля."""

    def setUp(self):
        cache.clear()

    def register(self, username, email, **extra):
        data = {"username": username, "first_name": "Иван", "last_name": "Петров", "email": email,
                "password1": "Zx-98765-qwerty", "password2": "Zx-98765-qwerty",
                "specialty": "ПОВТ", "course": "4", "group_name": "ПОВТ-4-24", **extra}  # fmt: skip
        return self.client.post(reverse("accounts:register"), data)

    def test_email_confirmation_activates_account(self):
        self.register("ivan", "ivan@ex.org")
        user = User.objects.get(username="ivan")
        self.assertFalse(user.is_active)
        r = self.client.post(reverse("accounts:login"), {"username": "ivan", "password": "Zx-98765-qwerty"})
        self.assertContains(r, "не активирован")
        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        self.client.get(link)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.profile.email_confirmed)
        self.client.get(link)  # повторно ссылка не срабатывает: токен уже недействителен
        self.assertEqual(User.objects.filter(is_active=True, username="ivan").count(), 1)

    def test_same_email_twice_and_registration_limit(self):
        self.register("ivan", "ivan@ex.org")
        r = self.register("ivan2", "IVAN@ex.org")
        self.assertIn("email", r.context["form"].errors)
        self.register("ivan3", "i3@ex.org")
        self.register("ivan4", "i4@ex.org")
        r = self.register("ivan5", "i5@ex.org")  # четвёртая регистрация с одного IP за час
        self.assertContains(r, "несколько регистраций")
        self.assertFalse(User.objects.filter(username="ivan5").exists())

    @override_settings(ALLOWED_EMAIL_DOMAINS=["college.kg"])
    def test_only_college_email(self):
        r = self.register("ivan", "ivan@gmail.com")
        self.assertIn("email", r.context["form"].errors)

    def test_unconfirmed_account_cannot_vote(self):
        self.register("ivan", "ivan@ex.org")
        self.client.login(username="ivan", password="Zx-98765-qwerty")
        self.client.post(reverse("feedback:vote", args=[self.public.pk]))
        self.assertEqual(Vote.objects.count(), 0)

    def test_password_reset(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "other@ex.org"})
        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        r = self.client.get(link, follow=True)
        self.client.post(r.redirect_chain[-1][0], {"new_password1": "New-pass-7788", "new_password2": "New-pass-7788"})
        self.assertTrue(self.client.login(username="other", password="New-pass-7788"))


class BruteForceTests(BaseTestCase):
    """№ 29: после 5 неверных паролей вход блокируется даже с правильным паролем."""

    def setUp(self):
        cache.clear()

    def test_login_lock(self):
        url = reverse("accounts:login")
        for _ in range(5):
            self.client.post(url, {"username": "other", "password": "wrong"})
        r = self.client.post(url, {"username": "other", "password": self.password})
        self.assertContains(r, "Слишком много неудачных попыток")
        self.assertNotIn("_auth_user_id", self.client.session)
        cache.clear()  # прошло 15 минут
        r = self.client.post(url, {"username": "other", "password": self.password})
        self.assertEqual(r.status_code, 302)


class VotingRulesTests(BaseTestCase):
    """№ 20, 22, 23, 27, 28."""

    def test_daily_limit_not_bypassed_by_deleting(self):
        self.login(self.other)
        for i in range(5):
            s = services.submit(author=self.other, title=f"Идея номер {i} для проверки лимита",
                                body="Текст предложения для проверки ограничения на число подач.", category=self.cat)  # fmt: skip
            self.client.post(reverse("feedback:delete", args=[s.pk]))
        self.assertEqual(Suggestion.objects.filter(author=self.other).count(), 0)
        errors = services.check_submission(self.other, "Шестая попытка после удаления")
        self.assertIn("__all__", errors)

    def test_rapid_clicks_keep_count_exact(self):
        self.login(self.other)
        url = reverse("feedback:vote", args=[self.public.pk])
        for _ in range(21):  # нечётное число нажатий — голос в итоге стоит
            self.client.post(url, HTTP_X_REQUESTED_WITH="fetch")
        self.public.refresh_from_db()
        self.assertEqual((self.public.votes_count, Vote.objects.filter(suggestion=self.public).count()), (1, 1))

    def test_author_cannot_vote_for_own(self):
        with self.assertRaises(ValidationError):
            services.toggle_vote(self.public, self.author)
        self.login(self.author)
        self.client.post(reverse("feedback:vote", args=[self.public.pk]))
        self.assertEqual(self.public.votes.count(), 0)

    def test_votes_recounted_after_account_deletion_and_history_kept(self):
        services.toggle_vote(self.public, self.other)
        services.toggle_vote(self.public, self.mod)
        services.add_comment(self.public, self.other, "Комментарий удаляемого пользователя")
        self.other.delete()
        self.public.refresh_from_db()
        self.assertEqual(self.public.votes_count, 1)
        self.assertEqual(Comment.objects.filter(suggestion=self.public, author__isnull=True).count(), 1)
        self.author_id = self.author.pk
        self.author.delete()  # автор удалён — предложение и история остаются
        self.assertTrue(Suggestion.objects.filter(pk=self.public.pk).exists())
        self.assertTrue(StatusChange.objects.filter(suggestion=self.public, actor__isnull=True).exists())
        self.public.refresh_from_db()
        self.assertEqual(self.public.author_display, "Удалённый пользователь")


class PrivacyTests(BaseTestCase):
    """№ 25, 32: анонимность в API, истории, исходном коде; закрытые комментарии."""

    def test_anonymous_author_not_in_api_history_or_html(self):
        secret = User.objects.create_user("secret_student", password="x", last_name="Секретов")
        anon = services.submit(author=secret, title="Анонимное предложение о расписании",
                               body="Хочу анонимно предложить перенести первую пару на девять утра.", category=self.cat,
                               is_anonymous=True)  # fmt: skip
        services.change_status(anon, S.PUBLISHED, self.mod, "Спасибо, рассмотрим")
        self.login(self.other)
        for url in (anon.get_absolute_url(), f"/api/suggestions/{anon.pk}/", f"/api/suggestions/{anon.pk}/comments/",
                    "/api/suggestions/", reverse("feedback:list")):  # fmt: skip
            body = self.client.get(url).content.decode()
            self.assertNotIn("Секретов", body, url)
            self.assertNotIn("secret_student", body, url)
        self.assertNotIn("История статусов", self.client.get(anon.get_absolute_url()).content.decode())

    def test_comments_of_unpublished_suggestion_closed(self):
        Comment.objects.create(suggestion=self.pending, author=self.mod, body="Служебная заметка модератора")
        self.login(self.other)
        self.assertEqual(self.client.get(f"/api/suggestions/{self.pending.pk}/comments/").status_code, 404)
        self.assertEqual(self.client.get(self.pending.get_absolute_url()).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(f"/api/suggestions/{self.pending.pk}/comments/").status_code, 404)


class ConcurrentModerationTests(TransactionTestCase):
    """№ 24: два модератора одновременно меняют статус одного предложения."""

    def test_second_moderator_gets_error(self):
        author = User.objects.create_user("a", password="x")
        group = Group.objects.create(name=services.MODERATORS_GROUP)
        m1, m2 = User.objects.create_user("m1", password="x"), User.objects.create_user("m2", password="x")
        m1.groups.add(group)
        m2.groups.add(group)
        cat = Category.objects.create(name="Кампус", slug="kampus")
        s = services.submit(author=author, title="Гонка модераторов", body="Проверка одновременной модерации " * 2,
                            category=cat)  # fmt: skip
        results = []

        def moderate(actor, status, note):
            close_old_connections()
            try:
                for attempt in range(100):
                    try:
                        services.change_status(Suggestion.objects.get(pk=s.pk), status, actor, note,
                                               expected_status=S.PENDING)  # fmt: skip
                        results.append(("ok", status))
                        break
                    except ValidationError as exc:
                        results.append(("error", " ".join(exc.messages)))
                        break
                    except Exception as exc:  # база занята другим потоком — повторяем
                        if "locked" not in str(exc):
                            raise
                        time.sleep(0.02)
            finally:
                close_old_connections()

        threads = [threading.Thread(target=moderate, args=(m1, S.PUBLISHED, "")),
                   threading.Thread(target=moderate, args=(m2, S.REJECTED, "Не по теме платформы"))]  # fmt: skip
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        oks = [r for r in results if r[0] == "ok"]
        self.assertEqual(len(oks), 1)
        self.assertIn("другой модератор", [r for r in results if r[0] == "error"][0][1])
        self.assertEqual(StatusChange.objects.filter(suggestion=s).exclude(old_status="").count(), 1)


class BackupRestoreTests(BaseTestCase):
    """№ 30, 31: копия без .env, восстановление базы из копии."""

    def test_backup_without_env_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            db = tmp / "db.sqlite3"
            import sqlite3

            con = sqlite3.connect(db)
            con.executescript("CREATE TABLE feedback_suggestion(id); CREATE TABLE feedback_vote(id);"
                              "CREATE TABLE auth_user(id); CREATE TABLE django_migrations(id);"
                              "INSERT INTO feedback_suggestion VALUES (1),(2);")  # fmt: skip
            con.commit()
            con.close()
            (tmp / ".env").write_text("DJANGO_SECRET_KEY=secret")
            with self.settings(BACKUP_DIR=tmp / "backups", BASE_DIR=tmp):
                call_command("backup_data", db=str(db), stdout=StringIO())
                archive = next((tmp / "backups").glob("otklik-*.zip"))
                self.assertEqual(zipfile.ZipFile(archive).namelist(), ["db.sqlite3"])  # .env не попал
                con = sqlite3.connect(db)
                con.execute("DELETE FROM feedback_suggestion")  # «потеря данных»
                con.commit()
                con.close()
            call_command("restore_data", str(archive), yes=True, db=str(db), stdout=StringIO())
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM feedback_suggestion").fetchone()[0], 2)
            con.close()
            self.assertTrue(list(tmp.glob("db.sqlite3.before-restore-*")))


class ExtraFeaturesTests(BaseTestCase):
    """Дубли, жалобы, уведомления, отчёты (№ 21, 40, 44, 45, 47, 48)."""

    def test_similar_by_meaning_and_merge(self):
        phone = services.submit(author=self.other, title="Сайт колледжа неудобно открывать с телефона",
                                body="С мобильного таблицы расписания не помещаются на экран.", category=self.cat)  # fmt: skip
        services.change_status(phone, S.PUBLISHED, self.mod)
        found = services.similar_suggestions("Нужна мобильная версия сайта", "Адаптивная вёрстка для смартфона")
        self.assertIn(phone, found)
        dup = services.submit(author=self.author, title="Мобильная версия сайта колледжа",
                              body="Нужна адаптивная версия сайта для смартфонов студентов.", category=self.cat)  # fmt: skip
        moved = services.merge_duplicate(dup, phone, self.mod)
        dup.refresh_from_db()
        phone.refresh_from_db()
        self.assertEqual((dup.status, dup.duplicate_of_id, moved, phone.votes_count), (S.REJECTED, phone.pk, 1, 1))
        self.assertTrue(Notification.objects.filter(user=self.author, suggestion=dup).exists())

    def test_comment_report_flow(self):
        c = services.add_comment(self.public, self.other, "Неуместный комментарий")
        self.login(self.author)
        self.client.post(reverse("feedback:comment_report", args=[c.pk]), {"reason": "Оскорбление"})
        self.client.post(reverse("feedback:comment_report", args=[c.pk]), {"reason": "Ещё раз"})
        self.assertEqual(CommentReport.objects.count(), 1)  # одна жалоба от пользователя
        self.login(self.mod)
        self.client.post(reverse("feedback:resolve_reports", args=[c.pk]), {"decision": "hide"})
        c.refresh_from_db()
        self.assertTrue(c.is_hidden)
        self.assertFalse(CommentReport.objects.filter(is_resolved=False).exists())

    def test_status_change_notifies_author(self):
        services.change_status(self.public, S.PLANNED, self.mod, "Включили в план")
        self.login(self.author)
        self.assertContains(self.client.get(reverse("feedback:notifications")), "Запланировано")
        self.assertFalse(Notification.objects.filter(user=self.author, is_read=False).exists())

    def test_report_and_excel_export(self):
        self.author.profile.group_name = "ПОВТ-4-24"
        self.author.profile.save()
        r = reports.build_report("year")
        self.assertEqual(r["total"], 2)
        self.assertEqual(r["by_group"][0]["name"], "ПОВТ-4-24")
        self.login(self.mod)
        resp = self.client.get(reverse("feedback:report") + "?period=semester&format=xlsx")
        self.assertEqual(resp.content[:2], b"PK")  # xlsx — это zip-архив
        self.login(self.other)
        self.assertEqual(self.client.get(reverse("feedback:report")).status_code, 403)
