"""Демонстрационные данные: ``python manage.py seed_demo`` (``--reset`` — пересоздать)."""
import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from feedback import services
from feedback.models import (
    Category,
    Comment,
    ModerationLog,
    StatusChange,
    SubmissionRecord,
    Suggestion,
    Vote,
)

User = get_user_model()
S = Suggestion.Status
ADMIN_PASSWORD, DEMO_PASSWORD = "admin12345", "demo12345"

CATEGORIES = [
    ("Учебный процесс", "uchebnyj-process", "📚", "Расписание, занятия, преподавание, экзамены"),
    ("Кампус", "kampus", "🏛️", "Аудитории, библиотека, коворкинги, Wi-Fi"),
    ("Столовая", "stolovaya", "🍲", "Меню, цены, очереди, часы работы"),
    ("Сайт и сервисы", "sajt-i-servisy", "💻", "Сайт, личный кабинет, электронные сервисы"),
    ("Мероприятия", "meropriyatiya", "🎉", "Клубы, праздники, спорт, конференции"),
]

# (логин, имя, фамилия, роль, специальность, курс, группа)
USERS = [
    ("moderator", "Гульмира", "Иманкулова", "moderator", "ДР", None, ""),
    ("staff", "Нурлан", "Осмонов", "staff", "ДР", None, ""),
    ("azamat", "Азамат", "Токтосунов", "student", "ПОВТ", 4, "ПОВТ-4-24"),
    ("aisha", "Айша", "Бекмуратова", "student", "ПОВТ", 4, "ПОВТ-4-24"),
    ("ruslan", "Руслан", "Ли", "student", "ПОАС", 2, "ПОАС-2-24"),
    ("meerim", "Мээрим", "Жоробекова", "student", "ИС", 3, "ИС-3-23"),
    ("daniel", "Даниель", "Ковальчук", "student", "ЭК", 1, "ЭК-1-25"),
]

# (категория, автор, заголовок, текст, итоговый статус, дней назад, ответ модератора, анонимно)
SUGGESTIONS = [
    ("kampus", "azamat", "Розетки у каждого стола в читальном зале",
     "В читальном зале всего четыре розетки на сорок мест. Ноутбуки разряжаются за пару часов, и студенты уходят заниматься в коридор. Предлагаю провести удлинители или розетки к каждому столу.",
     S.IMPLEMENTED, 70, "Розетки установлены в читальном зале на 2-м этаже. Спасибо за идею!", False),
    ("uchebnyj-process", "aisha", "Публиковать расписание экзаменов за месяц",
     "Сейчас расписание сессии появляется за неделю, и сложно планировать подготовку и работу. Было бы удобно видеть его хотя бы за месяц.",
     S.PLANNED, 40, "Учебный отдел согласовал: со следующей сессии расписание будет публиковаться за 30 дней.", False),
    ("stolovaya", "ruslan", "Вегетарианское блюдо дня в столовой",
     "Каждый день в меню только мясные горячие блюда. Хорошо бы добавить хотя бы одно вегетарианское блюдо дня по доступной цене.",
     S.IN_PROGRESS, 35, "Пробное меню запускаем с понедельника — оставляйте отзывы здесь.", False),
    ("sajt-i-servisy", "meerim", "Тёмная тема в личном кабинете студента",
     "Многие пользуются личным кабинетом вечером. Тёмная тема меньше утомляет глаза и экономит заряд телефона.",
     S.PUBLISHED, 20, "", False),
    ("kampus", "daniel", "Продлить работу библиотеки до 21:00 во время сессии",
     "Во время сессии библиотека закрывается в 18:00, а многие учатся после пар и работы. Предлагаю продлить часы работы хотя бы на период экзаменов.",
     S.PUBLISHED, 18, "", True),
    ("meropriyatiya", "aisha", "Клуб настольных игр по пятницам",
     "Предлагаю выделить аудиторию по пятницам после пар для клуба настольных игр. Игры могу принести сама, нужен только кабинет.",
     S.PUBLISHED, 12, "", False),
    ("uchebnyj-process", "azamat", "Записи лекций в общем доступе для студентов",
     "Если пропустил лекцию по болезни, восстановить материал сложно. Записи лекций в личном кабинете решили бы проблему.",
     S.PUBLISHED, 9, "", False),
    ("stolovaya", "meerim", "Оплата картой на кассе столовой",
     "В столовой принимают только наличные, приходится заранее снимать деньги. Терминал для карт и QR-оплаты сильно ускорит очередь.",
     S.IMPLEMENTED, 55, "Терминал установлен, работает оплата картой и по QR.", False),
    ("sajt-i-servisy", "ruslan", "Уведомления в Telegram об изменениях расписания",
     "Об изменениях в расписании узнаём уже на месте. Бот в Telegram, который присылает изменения по группе, был бы очень полезен.",
     S.PLANNED, 28, "Включили в план разработки на весенний семестр.", False),
    ("meropriyatiya", "daniel", "Отменить все пары по пятницам",
     "Пятница — тяжёлый день, давайте просто отменим все пары.",
     S.REJECTED, 15, "Предложение не соответствует учебному плану и требованиям к объёму часов.", False),
    ("kampus", "aisha", "Больше скамеек во внутреннем дворе",
     "Во дворе всего три скамейки, в хорошую погоду там негде присесть между парами. Предлагаю поставить ещё несколько скамеек и пару столов.",
     S.PENDING, 1, "", False),
    ("sajt-i-servisy", "azamat", "Мобильная версия сайта колледжа",
     "Сайт плохо открывается с телефона: таблицы уезжают за экран, меню не помещается. Нужна адаптивная мобильная версия.",
     S.PENDING, 0, "", False),
    ("uchebnyj-process", "meerim", "Консультации перед экзаменами по субботам",
     "Перед экзаменами консультации ставят в рабочие дни, когда у многих пары или работа. Было бы удобнее по субботам.",
     S.PENDING, 0, "", True),
]

COMMENTS = [
    "Полностью поддерживаю!", "Очень нужно, особенно во время сессии.", "А можно ещё и в других корпусах?",
    "Хорошая идея, давно об этом думал.", "Плюс, сталкиваюсь с этим каждую неделю.",
]  # fmt: skip


class Command(BaseCommand):
    help = "Создаёт демонстрационные категории, пользователей, предложения, голоса и комментарии."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Удалить демо-данные и создать заново.")
        parser.add_argument("--force", action="store_true", help="Разрешить запуск при DJANGO_DEBUG=False.")
        parser.add_argument("--password", help="Пароль демо-пользователей вместо простого (для сервера).")
    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options.get("force"):
            raise CommandError(
                "Сервер работает в рабочем режиме (DJANGO_DEBUG=False). Демо-данные с простыми паролями "
                "на сервере создавать нельзя. Для показа добавьте --force, а после — python manage.py remove_demo"
            )
        if options["reset"]:
            ModerationLog.objects.all().delete()
            SubmissionRecord.objects.all().delete()
            Suggestion.objects.all().delete()
            Category.objects.all().delete()
            User.objects.filter(username__in=[u[0] for u in USERS]).delete()
        elif User.objects.filter(username__in=[u[0] for u in USERS]).exists():
            self.stdout.write("Данные уже есть — пропускаю (используйте --reset для пересоздания).")
            return

        rnd = random.Random(28)
        admin, created = User.objects.get_or_create(
            username="admin", defaults={"email": "admin@example.org", "is_staff": True, "is_superuser": True}
        )
        if created:
            admin.set_password(ADMIN_PASSWORD)
            admin.save()
        moderators, _ = Group.objects.get_or_create(name=services.MODERATORS_GROUP)

        users = {}
        for username, first, last, role, specialty, course, group in USERS:
            user = User.objects.create_user(username, password=options.get("password") or DEMO_PASSWORD, first_name=first, last_name=last,
                                            email=f"{username}@example.org", is_staff=(role == "staff"))  # fmt: skip
            Profile.objects.filter(user=user).update(specialty=specialty, course=course, group_name=group,
                                                     email_confirmed=True)  # fmt: skip
            if role == "moderator":
                user.groups.add(moderators)
            users[username] = user
        moderator = users["moderator"]
        voters = [u for name, u in users.items() if name not in {"moderator", "staff"}]

        cats = {slug: Category.objects.get_or_create(slug=slug, defaults={"name": n, "icon": i, "description": d,
                                                                          "order": k})[0]
                for k, (n, slug, i, d) in enumerate(CATEGORIES)}  # fmt: skip

        now = timezone.now()
        for cat, author, title, body, final, days_ago, answer, anon in SUGGESTIONS:
            created_at = now - timedelta(days=days_ago, hours=rnd.randint(0, 10))
            s = services.submit(author=users[author], title=title, body=body, category=cats[cat], is_anonymous=anon)
            if final != S.PENDING:
                path = {
                    S.PUBLISHED: [S.PUBLISHED], S.REJECTED: [S.REJECTED],
                    S.PLANNED: [S.PUBLISHED, S.PLANNED], S.IN_PROGRESS: [S.PUBLISHED, S.PLANNED, S.IN_PROGRESS],
                    S.IMPLEMENTED: [S.PUBLISHED, S.PLANNED, S.IN_PROGRESS, S.IMPLEMENTED],
                }[final]  # fmt: skip
                for step in path:
                    services.change_status(s, step, moderator, answer if step == final else "")
                if s.is_public:
                    others = [u for u in voters if u != s.author]
                    for voter in rnd.sample(others, rnd.randint(1, len(others))):
                        Vote.objects.create(suggestion=s, user=voter)
                    for voter in rnd.sample(others, rnd.randint(0, 3)):
                        Comment.objects.create(suggestion=s, author=voter, body=rnd.choice(COMMENTS))
                    services.recount_votes(s)
            # «Состариваем» даты, чтобы аналитика по неделям выглядела реалистично
            moderated_at = created_at + timedelta(hours=rnd.randint(2, 30)) if s.moderated_at else None
            Suggestion.objects.filter(pk=s.pk).update(created_at=created_at, moderated_at=moderated_at)
            StatusChange.objects.filter(suggestion=s, old_status="").update(created_at=created_at)
            SubmissionRecord.objects.filter(user=s.author, created_at__gte=now).update(created_at=created_at)
            StatusChange.objects.filter(suggestion=s).exclude(old_status="").update(created_at=moderated_at or created_at)

        self.stdout.write(self.style.SUCCESS(
            f"Демо-данные созданы: {Category.objects.count()} категорий, {Suggestion.objects.count()} предложений, "
            f"{Vote.objects.count()} голосов, {Comment.objects.count()} комментариев."))  # fmt: skip
        self.stdout.write("")
        self.stdout.write("Учётные записи:")
        self.stdout.write(f"  администратор   admin / {ADMIN_PASSWORD}")
        self.stdout.write(f"  модератор       moderator / {DEMO_PASSWORD}")
        self.stdout.write(f"  сотрудник       staff / {DEMO_PASSWORD} (админ-панель без права модерации)")
        self.stdout.write(f"  пользователи    azamat, aisha, ruslan, meerim, daniel / {DEMO_PASSWORD}")
