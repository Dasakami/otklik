"""Защита входа и регистрации от перебора: счётчики попыток в кэше Django."""
from django.conf import settings
from django.core.cache import cache

LOGIN_MAX_ATTEMPTS = getattr(settings, "LOGIN_MAX_ATTEMPTS", 5)
LOGIN_LOCK_MINUTES = getattr(settings, "LOGIN_LOCK_MINUTES", 15)
REGISTER_PER_HOUR = getattr(settings, "REGISTER_PER_HOUR", 3)


def client_ip(request) -> str:
    return request.META.get("REMOTE_ADDR", "unknown")


def _login_key(username: str, ip: str) -> str:
    return f"login-fail:{username.strip().lower()}:{ip}"


def login_locked(username: str, ip: str) -> bool:
    return cache.get(_login_key(username, ip), 0) >= LOGIN_MAX_ATTEMPTS


def register_login_failure(username: str, ip: str) -> int:
    key = _login_key(username, ip)
    count = cache.get(key, 0) + 1
    cache.set(key, count, LOGIN_LOCK_MINUTES * 60)
    return count


def reset_login_failures(username: str, ip: str) -> None:
    cache.delete(_login_key(username, ip))


def registration_allowed(ip: str) -> bool:
    """Не больше REGISTER_PER_HOUR регистраций в час с одного IP-адреса."""
    key = f"register:{ip}"
    count = cache.get(key, 0)
    if count >= REGISTER_PER_HOUR:
        return False
    cache.set(key, count + 1, 3600)
    return True
