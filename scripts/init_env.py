"""Создаёт файл .env со случайными секретными ключами, если его ещё нет.

Использует только стандартную библиотеку, поэтому запускается до установки зависимостей.
"""
import secrets
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

TEMPLATE = """# Создано автоматически скриптом start. Не публикуйте этот файл.
DJANGO_SECRET_KEY={secret}
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
"""


def main():
    if ENV_PATH.exists():
        print(".env уже существует — оставляю без изменений.")
        return
    ENV_PATH.write_text(
        TEMPLATE.format(secret=secrets.token_urlsafe(50)),
        encoding="utf-8",
    )
    print("Создан файл .env со случайными ключами.")


if __name__ == "__main__":
    main()
