"""Восстановление базы из резервной копии: ``python manage.py restore_data backups/otklik-....zip``.

Порядок работы:
1. архив проверяется: в нём должен быть db.sqlite3, база проходит PRAGMA integrity_check
   и содержит таблицы проекта;
2. текущая база перед заменой сохраняется рядом как db.sqlite3.before-restore-<время>;
3. база из архива записывается на место текущей механизмом SQLite backup.
Перед восстановлением остановите сервер (или перезапустите его после).
"""
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

REQUIRED_TABLES = {"feedback_suggestion", "feedback_vote", "auth_user", "django_migrations"}


class Command(BaseCommand):
    help = "Восстанавливает базу данных из архива, созданного backup_data."

    def add_arguments(self, parser):
        parser.add_argument("archive", help="Путь к архиву otklik-*.zip")
        parser.add_argument("--yes", action="store_true", help="Не спрашивать подтверждение.")
        parser.add_argument("--db", help="Куда восстановить (по умолчанию — база из настроек проекта).")

    def handle(self, *args, **options):
        archive = Path(options["archive"])
        if not archive.exists():
            raise CommandError(f"Архив не найден: {archive}")
        db_path = Path(options.get("db") or settings.DATABASES["default"]["NAME"])
        with tempfile.TemporaryDirectory() as tmp:
            try:
                with zipfile.ZipFile(archive) as zf:
                    if "db.sqlite3" not in zf.namelist():
                        raise CommandError("В архиве нет файла db.sqlite3 — это не резервная копия «Отклика».")
                    zf.extract("db.sqlite3", tmp)
            except zipfile.BadZipFile as exc:
                raise CommandError("Файл повреждён или не является zip-архивом.") from exc
            restored = Path(tmp) / "db.sqlite3"
            con = sqlite3.connect(restored)
            try:
                if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise CommandError("База в архиве повреждена (integrity_check не пройден).")
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not REQUIRED_TABLES <= tables:
                    raise CommandError("В базе из архива нет таблиц проекта.")
                suggestions = con.execute("SELECT COUNT(*) FROM feedback_suggestion").fetchone()[0]
            finally:
                con.close()
            if not options["yes"]:
                answer = input(f"Заменить текущую базу копией из {archive.name} ({suggestions} предложений)? [y/N] ")
                if answer.strip().lower() not in {"y", "yes", "д", "да"}:
                    self.stdout.write("Отменено.")
                    return
            if str(db_path) == str(connections["default"].settings_dict["NAME"]):
                connections["default"].close()  # соединение сервера с заменяемой базой
            if db_path.exists():
                saved = db_path.with_name(f"{db_path.name}.before-restore-{timezone.localtime():%Y%m%d-%H%M%S}")
                shutil.copy2(db_path, saved)
                self.stdout.write(f"Текущая база сохранена: {saved}")
            source, target = sqlite3.connect(restored), sqlite3.connect(db_path)
            with target:
                source.backup(target)
            source.close()
            target.close()
        self.stdout.write(self.style.SUCCESS(f"База восстановлена из {archive.name}: {suggestions} предложений."))
