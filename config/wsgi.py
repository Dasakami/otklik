import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

# На Vercel нет консоли: при холодном старте функция сама применяет миграции
# и создаёт администратора (команда идемпотентна, повторно ничего не дублирует).
if os.environ.get("VERCEL") and os.environ.get("BOOTSTRAP_ON_START", "1") == "1":
    from django.core.management import call_command

    try:
        call_command("bootstrap_server")
    except Exception as exc:  # noqa: BLE001 — сайт должен запуститься, ошибка видна в логах
        print("bootstrap_server:", exc)

app = application  # точка входа для Vercel
