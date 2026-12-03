"""Нагрузочная проверка: N студентов одновременно открывают страницы и голосуют.

Запуск (сервер уже работает на http://127.0.0.1:8000):

    python scripts/load_test.py --prepare --users 100      # создать 100 тестовых студентов (один раз)
    python scripts/load_test.py --users 100                 # прогон
    python scripts/load_test.py --cleanup                   # удалить тестовых студентов

Каждый «студент» в отдельном потоке входит на сайт, открывает главную, список идей,
страницу предложения, запрос к API и голосует. В конце выводится время ответа
(среднее, 95-й процентиль, максимум), число ошибок и проверка, что счётчик голосов
совпадает с числом голосов в базе. Лимит API на время проверки нужно поднять:
переменная окружения API_ANON_RATE=100000/min и API_USER_RATE=100000/min при запуске сервера.
"""
import argparse
import http.cookiejar
import os
import re
import statistics
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PASSWORD = "Load-test-2026"


def django_setup():
    sys.path.insert(0, str(BASE_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()


def prepare(n):
    django_setup()
    from django.contrib.auth import get_user_model

    from accounts.models import Profile

    User = get_user_model()
    for i in range(1, n + 1):
        user, created = User.objects.get_or_create(username=f"load{i:03d}", defaults={"email": f"load{i:03d}@example.org"})
        if created:
            user.set_password(PASSWORD)
            user.save()
            Profile.objects.filter(user=user).update(email_confirmed=True, group_name="ТЕСТ-1-26")
    print(f"Тестовых студентов: {User.objects.filter(username__startswith='load').count()}")


def cleanup():
    django_setup()
    from django.contrib.auth import get_user_model

    deleted = get_user_model().objects.filter(username__regex=r"^load\d{3}$").delete()[0]
    print(f"Удалено записей: {deleted}")


class Student:
    def __init__(self, base, username, timings, errors):
        self.base, self.username, self.timings, self.errors = base, username, timings, errors
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, path, data=None, headers=None):
        url = self.base + path
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, headers={"Referer": url, **(headers or {})})
        start = time.perf_counter()
        try:
            with self.opener.open(req, timeout=60) as resp:
                text = resp.read().decode("utf-8", "replace")
                self.timings.append(time.perf_counter() - start)
                return text
        except Exception as exc:  # noqa: BLE001 — любая ошибка учитывается в отчёте
            self.timings.append(time.perf_counter() - start)
            self.errors.append(f"{self.username} {path}: {exc}")
            return ""

    def csrf(self):
        return next((c.value for c in self.jar if c.name == "csrftoken"), "")

    def run(self, idea_id):
        self.request("/accounts/login/")
        self.request("/accounts/login/", {"username": self.username, "password": PASSWORD,
                                          "csrfmiddlewaretoken": self.csrf()})  # fmt: skip
        self.request("/")
        self.request("/ideas/")
        self.request(f"/ideas/{idea_id}/")
        self.request("/api/suggestions/")
        self.request(f"/ideas/{idea_id}/vote/", {"csrfmiddlewaretoken": self.csrf()}, {"X-Requested-With": "fetch"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        return prepare(args.users)
    if args.cleanup:
        return cleanup()

    page = urllib.request.urlopen(args.base + "/ideas/", timeout=30).read().decode()
    idea_id = int(re.search(r'/ideas/(\d+)/"', page).group(1))
    timings, errors = [], []
    students = [Student(args.base, f"load{i:03d}", timings, errors) for i in range(1, args.users + 1)]
    threads = [threading.Thread(target=s.run, args=(idea_id,)) for s in students]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    total = time.perf_counter() - start

    django_setup()
    from feedback.models import Suggestion

    s = Suggestion.objects.get(pk=idea_id)
    load_votes = s.votes.filter(user__username__startswith="load").count()
    timings.sort()
    p95 = timings[int(len(timings) * 0.95) - 1]
    print(f"Студентов одновременно: {args.users}; запросов: {len(timings)}; за {total:.1f} с "
          f"({len(timings) / total:.0f} запросов/с)")  # fmt: skip
    print(f"Время ответа: среднее {statistics.mean(timings) * 1000:.0f} мс, 95% запросов быстрее "
          f"{p95 * 1000:.0f} мс, максимум {timings[-1] * 1000:.0f} мс")  # fmt: skip
    print(f"Ошибок: {len(errors)}")
    for e in errors[:5]:
        print("  ", e)
    print(f"Голосов тестовых студентов: {load_votes} из {args.users}; счётчик предложения {s.votes_count}, "
          f"в таблице голосов {s.votes.count()} — {'совпадает' if s.votes_count == s.votes.count() else 'РАСХОЖДЕНИЕ'}")


if __name__ == "__main__":
    main()
