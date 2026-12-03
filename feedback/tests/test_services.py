from django.core.exceptions import ValidationError

from feedback import services
from feedback.models import Comment, StatusChange, Vote

from .base import BaseTestCase, S


class ServiceTests(BaseTestCase):
    def test_visibility_by_role(self):
        from django.contrib.auth.models import AnonymousUser

        self.assertEqual(list(services.visible_suggestions(AnonymousUser())), [self.public])
        self.assertIn(self.pending, services.visible_suggestions(self.author))
        self.assertNotIn(self.pending, services.visible_suggestions(self.other))
        self.assertIn(self.pending, services.visible_suggestions(self.mod))

    def test_toggle_vote_and_counter(self):
        self.assertTrue(services.toggle_vote(self.public, self.other))
        self.assertEqual(self.public.votes_count, 1)
        self.assertFalse(services.toggle_vote(self.public, self.other))
        self.assertEqual(Vote.objects.count(), 0)
        with self.assertRaises(ValidationError):
            services.toggle_vote(self.pending, self.other)

    def test_transitions(self):
        with self.assertRaises(ValidationError):
            services.change_status(self.pending, S.IMPLEMENTED, self.mod)
        with self.assertRaises(ValidationError) as ctx:
            services.change_status(self.pending, S.REJECTED, self.mod, "")
        self.assertIn("note", ctx.exception.message_dict)
        services.change_status(self.pending, S.REJECTED, self.mod, "Дублирует другую идею")
        self.assertEqual(self.pending.rejection_reason, "Дублирует другую идею")
        self.assertIsNotNone(self.pending.moderated_at)

    def test_status_note_becomes_official_comment_and_history(self):
        services.change_status(self.public, S.PLANNED, self.mod, "Сделаем в январе")
        c = Comment.objects.get()
        self.assertTrue(c.is_official)
        h = StatusChange.objects.filter(suggestion=self.public).first()
        self.assertEqual((h.old_status, h.new_status), (S.PUBLISHED, S.PLANNED))

    def test_duplicate_and_daily_limit(self):
        self.assertIn("title", services.check_submission(self.other, "  розетки   в читальном ЗАЛЕ "))
        for i in range(services.DAILY_LIMIT - 2):
            services.submit(author=self.author, title=f"Идея номер {i} для теста", body="x" * 40, category=self.cat)
        self.assertIn("__all__", services.check_submission(self.author, "Совсем новая идея здесь"))

    def test_comment_only_on_public(self):
        with self.assertRaises(ValidationError):
            services.add_comment(self.pending, self.other, "Привет")
        c = services.add_comment(self.public, self.other, "Поддерживаю", official=True)
        self.assertFalse(c.is_official)  # не модератор — не официальный

    def test_analytics(self):
        services.toggle_vote(self.public, self.other)
        services.toggle_vote(self.public, self.mod)
        a = services.analytics()
        self.assertEqual(a["total"], 2)
        self.assertEqual(a["pending"], 1)
        cat, _ = a["categories"][0]
        self.assertEqual((cat.total, cat.votes), (2, 2))  # без «размножения» из-за JOIN
        self.assertEqual(a["approval_rate"], 100)
        self.assertEqual(list(a["top"]), [self.public])
