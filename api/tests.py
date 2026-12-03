from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from feedback.models import Suggestion
from feedback.tests.base import BaseTestCase, S


class ApiTests(BaseTestCase):
    def setUp(self):
        self.api = APIClient()

    def auth(self, user):
        self.api.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=user)[0].key}")

    def test_public_read(self):
        self.assertEqual(len(self.api.get("/api/categories/").json()), 2)
        body = self.api.get("/api/suggestions/").json()
        self.assertEqual([r["title"] for r in body["results"]], ["Розетки в читальном зале"])
        self.assertEqual(self.api.get(f"/api/suggestions/{self.pending.pk}/").status_code, 404)

    def test_token(self):
        r = self.api.post("/api/auth/token/", {"username": "author", "password": self.password})
        self.assertIn("token", r.json())

    def test_create_requires_auth_and_validates(self):
        self.assertEqual(self.api.post("/api/suggestions/", self.data(category="kampus"), format="json").status_code, 401)
        self.auth(self.other)
        r = self.api.post("/api/suggestions/", self.data(category="kampus"), format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["status"], "pending")
        closed = self.api.post("/api/suggestions/", self.data(category="arhiv", title="Другой заголовок идеи"), format="json")
        self.assertIn("category", closed.json())
        dup = self.api.post("/api/suggestions/", self.data(category="kampus", title="Розетки в читальном зале"), format="json")
        self.assertEqual(dup.status_code, 400)
        self.assertIn("title", dup.json())

    def test_vote_and_comments(self):
        self.auth(self.other)
        self.assertEqual(self.api.post(f"/api/suggestions/{self.public.pk}/vote/").json(), {"voted": True, "votes_count": 1})
        self.assertTrue(self.api.get(f"/api/suggestions/{self.public.pk}/").json()["has_voted"])
        self.assertEqual(self.api.post(f"/api/suggestions/{self.public.pk}/comments/", {"body": "Да!"}, format="json").status_code, 201)
        self.assertEqual(len(self.api.get(f"/api/suggestions/{self.public.pk}/comments/").json()), 1)

    def test_moderation_permissions(self):
        url = f"/api/suggestions/{self.pending.pk}/status/"
        self.auth(self.author)
        self.assertEqual(self.api.post(url, {"status": "published"}, format="json").status_code, 403)
        self.assertEqual(self.api.get("/api/stats/").status_code, 403)
        self.auth(self.mod)
        self.assertEqual(self.api.post(url, {"status": "implemented"}, format="json").status_code, 400)
        self.assertEqual(self.api.post(url, {"status": "published"}, format="json").json()["status"], "published")
        stats = self.api.get("/api/stats/").json()
        self.assertEqual(stats["by_status"][S.PUBLISHED], 2)

    def test_me_and_mine(self):
        self.auth(self.author)
        self.assertEqual(self.api.get("/api/me/").json()["suggestions"], 2)
        self.assertEqual(self.api.get("/api/suggestions/?mine=1").json()["count"], Suggestion.objects.filter(author=self.author).count())
