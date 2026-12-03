from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from feedback import services
from feedback.models import Category, Suggestion

User = get_user_model()
S = Suggestion.Status


class BaseTestCase(TestCase):
    password = "Str0ng-pass-123"

    @classmethod
    def setUpTestData(cls):
        mk = lambda n, **kw: User.objects.create_user(n, password=cls.password, email=f"{n}@ex.org", **kw)  # noqa: E731
        cls.author, cls.other, cls.mod = mk("author"), mk("other"), mk("mod")
        cls.mod.groups.add(Group.objects.create(name=services.MODERATORS_GROUP))
        cls.cat = Category.objects.create(name="Кампус", slug="kampus", icon="🏛️")
        cls.closed = Category.objects.create(name="Архив", slug="arhiv", is_active=False)
        cls.pending = services.submit(author=cls.author, title="Больше скамеек во дворе",
                                      body="Во дворе всего три скамейки, негде присесть между парами.", category=cls.cat)
        cls.public = services.submit(author=cls.author, title="Розетки в читальном зале",
                                     body="В читальном зале всего четыре розетки на сорок мест, нужно больше.", category=cls.cat)
        services.change_status(cls.public, S.PUBLISHED, cls.mod)

    def login(self, user):
        self.client.force_login(user)

    @staticmethod
    def data(**kw):
        base = {"category": "", "title": "Питьевые фонтанчики на этажах",
                "body": "Сейчас воду можно купить только в автомате на первом этаже, это неудобно."}
        base.update(kw)
        return base
