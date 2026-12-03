"""Удаление демонстрационных данных перед размещением на сервере: ``python manage.py remove_demo``.

Удаляет демо-пользователей (включая admin с паролем admin12345), их предложения,
голоса и комментарии, а также демо-категории без чужих предложений.
После этого нужно создать своего администратора: ``python manage.py createsuperuser``.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from feedback.models import Category, Suggestion

from .seed_demo import CATEGORIES, USERS

User = get_user_model()


class Command(BaseCommand):
    help = "Удаляет демо-пользователей с простыми паролями и их данные."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Не спрашивать подтверждение.")

    @transaction.atomic
    def handle(self, *args, **options):
        if not options["yes"]:
            answer = input("Удалить все демонстрационные данные? Введите yes: ")
            if answer.strip().lower() != "yes":
                self.stdout.write("Отменено.")
                return
        users = User.objects.filter(username__in=["admin", *[u[0] for u in USERS]])
        deleted_ideas = Suggestion.objects.filter(author__in=users).delete()[0]
        free_categories = Category.objects.filter(slug__in=[c[1] for c in CATEGORIES], suggestions__isnull=True)
        deleted_categories = free_categories.delete()[0]
        deleted_users = users.delete()[0]
        self.stdout.write(self.style.SUCCESS(
            f"Удалено: записей предложений и связанных данных {deleted_ideas}, категорий {deleted_categories}, "
            f"записей пользователей {deleted_users}. Создайте администратора: python manage.py createsuperuser"
        ))
