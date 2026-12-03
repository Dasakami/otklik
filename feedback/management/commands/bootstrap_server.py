"""Подготовка базы на сервере без консоли (Vercel): ``python manage.py bootstrap_server``.

Применяет миграции, создаёт таблицу кэша, категории (если их нет) и администратора
из переменных окружения DJANGO_SUPERUSER_USERNAME / DJANGO_SUPERUSER_PASSWORD / DJANGO_SUPERUSER_EMAIL.
Демо-пользователей с простыми паролями НЕ создаёт. Повторный запуск ничего не дублирует.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand

from feedback import services
from feedback.models import Category, Suggestion

from .seed_demo import CATEGORIES


class Command(BaseCommand):
    help = "Миграции, кэш, категории и администратор для рабочего сервера."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False, verbosity=0)
        call_command("createcachetable", verbosity=0)
        Group.objects.get_or_create(name=services.MODERATORS_GROUP)
        if not Category.objects.exists():
            for k, (name, slug, icon, desc) in enumerate(CATEGORIES):
                Category.objects.create(name=name, slug=slug, icon=icon, description=desc, order=k)
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        User = get_user_model()
        if username and password and not User.objects.filter(username=username).exists():
            User.objects.create_superuser(username, os.environ.get("DJANGO_SUPERUSER_EMAIL", ""), password)
        demo_password = os.environ.get("SEED_DEMO_PASSWORD")
        if demo_password and not Suggestion.objects.exists():
            # Демонстрационные идеи для показа; у демо-пользователей сложный пароль, а не demo12345
            call_command("seed_demo", force=True, password=demo_password, verbosity=0)
        self.stdout.write("Сервер подготовлен.")
