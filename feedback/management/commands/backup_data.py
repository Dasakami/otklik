"""Резервная копия: ``python manage.py backup_data``.

Создаёт в папке BACKUP_DIR архив ``otklik-ГГГГММДД-ЧЧММСС.zip`` с копией базы SQLite.
Копия базы делается встроенным механизмом SQLite backup, поэтому сервер можно не останавливать.

Файл .env с секретным ключом в архив НЕ попадает: секреты хранятся отдельно от данных
(в менеджере паролей администратора), иначе утечка одной копии раскрыла бы и ключи.
Архиву выставляются права 600 — читать его может только владелец (на Linux-сервере).
Восстановление: ``python manage.py restore_data <архив>``.
"""
import os
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


class Command(BaseCommand):
    help = "Создаёт резервную копию базы данных (без секретов из .env)."

    def add_arguments(self, parser):
        parser.add_argument("--db", help="Какую базу копировать (по умолчанию — из настроек проекта).")
        parser.add_argument("--keep", type=int, default=10, help="Сколько последних архивов хранить (по умолчанию 10).")

    def handle(self, *args, **options):
        db_path = Path(options.get("db") or settings.DATABASES["default"]["NAME"])
        if not db_path.exists():
            raise CommandError(f"База данных не найдена: {db_path}")
        backup_dir = Path(settings.BACKUP_DIR)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
        archive_path = backup_dir / f"otklik-{stamp}.zip"

        with tempfile.TemporaryDirectory() as tmp:
            db_copy = Path(tmp) / "db.sqlite3"
            source, target = sqlite3.connect(db_path), sqlite3.connect(db_copy)
            with target:
                source.backup(target)
            source.close()
            target.close()
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(db_copy, "db.sqlite3")
        try:
            os.chmod(archive_path, 0o600)
        except OSError:  # на Windows права задаются иначе — архив защищает доступ к папке
            pass

        old = sorted(backup_dir.glob("otklik-*.zip"))[: -options["keep"]] if options["keep"] > 0 else []
        for path in old:
            path.unlink()
        size_kb = archive_path.stat().st_size // 1024
        self.stdout.write(self.style.SUCCESS(f"Резервная копия создана: {archive_path} ({size_kb} КБ)"))
