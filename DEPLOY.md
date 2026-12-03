# Размещение «Отклика» на PythonAnywhere

PythonAnywhere — хостинг для Python-приложений с бесплатным тарифом Beginner. На бесплатном тарифе даётся одно веб-приложение по адресу `ИМЯ.pythonanywhere.com`, 512 МБ на диске и 100 секунд процессорного времени в сутки. Приложение нужно раз в месяц продлевать кнопкой на вкладке **Web**. Для платформы обратной связи колледжа этого достаточно.

Ниже `ИМЯ` — ваш логин на PythonAnywhere.

## 1. Загрузка кода

1. Зарегистрируйтесь на <https://www.pythonanywhere.com/> (тариф Beginner).
2. Откройте **Consoles → Bash** и выполните:

```bash
git clone https://github.com/Dasakami/otklik.git
cd otklik
mkvirtualenv --python=python3.12 otklik
pip install -r requirements.txt
```

## 2. Настройки рабочего режима

Создайте файл `.env` (в консоли: `nano .env`). Для писем подтверждения и восстановления пароля добавьте `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`; чтобы регистрироваться можно было только с почтой колледжа — `ALLOWED_EMAIL_DOMAINS=college.kg`:

```
DJANGO_SECRET_KEY=<длинная случайная строка>
DJANGO_DEBUG=False
DJANGO_HTTPS=True
DJANGO_ALLOWED_HOSTS=ИМЯ.pythonanywhere.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://ИМЯ.pythonanywhere.com
```

Случайный ключ можно получить командой `python -c "import secrets; print(secrets.token_urlsafe(50))"`.

## 3. База данных и администратор

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

Демо-данные на сервер **не загружаются**: при `DJANGO_DEBUG=False` команда `seed_demo` отказывается работать, потому что у демо-аккаунтов простые пароли. Если демо нужно для защиты, запустите `python manage.py seed_demo --force`, а сразу после показа — `python manage.py remove_demo`.

## 4. Веб-приложение

1. Вкладка **Web → Add a new web app → Manual configuration → Python 3.12**.
2. **Virtualenv:** `/home/ИМЯ/.virtualenvs/otklik`.
3. **Source code** и **Working directory:** `/home/ИМЯ/otklik`.
4. Откройте **WSGI configuration file** и замените его содержимое:

```python
import os
import sys

path = "/home/ИМЯ/otklik"
if path not in sys.path:
    sys.path.insert(0, path)
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
```

5. **Static files:** URL `/static/` → Directory `/home/ИМЯ/otklik/staticfiles`.
6. Включите **Force HTTPS** и нажмите **Reload**.

## 5. Модераторы

Войдите в `/admin/` под администратором, откройте **Пользователи** и добавьте нужных сотрудников в группу «Модераторы». Модератор не может модерировать собственные предложения, поэтому модераторов должно быть хотя бы двое.

## 6. Резервные копии

```bash
python manage.py backup_data
```

Архив с копией базы появится в папке `backups/` (файл `.env` в него намеренно не входит — храните его отдельно, например в менеджере паролей). Скачайте архив через вкладку **Files** и храните отдельно от сервера.

**Восстановление:** `python manage.py restore_data backups/otklik-....zip` (команда проверит архив и сохранит текущую базу рядом), затем нажмите **Reload**.

## 7. Обновление кода

```bash
cd ~/otklik && git pull
workon otklik
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```

После этого — **Reload** на вкладке **Web**.
