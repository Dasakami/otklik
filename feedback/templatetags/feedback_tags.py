from django import template

register = template.Library()

STATUS_CLASSES = {
    "pending": "badge-warn", "published": "badge-brand", "planned": "badge-planned",
    "in_progress": "badge-gold", "implemented": "badge-ok", "rejected": "badge-danger",
}  # fmt: skip


@register.filter
def status_class(value):
    return STATUS_CLASSES.get(value, "badge-muted")


@register.filter
def display_name(user):
    if not user:
        return "удалённый пользователь"
    return user.get_full_name() or user.username


@register.filter
def plural_ru(n, forms):
    """{{ n|plural_ru:"голос,голоса,голосов" }}"""
    one, few, many = forms.split(",")
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


@register.simple_tag(takes_context=True)
def comment_author(context, comment, suggestion):
    """Автор комментария с учётом анонимности предложения (см. services.comment_author_display)."""
    from feedback.services import comment_author_display

    return comment_author_display(comment, suggestion, context["request"].user)


# --- Иконки (Lucide, лицензия ISC) вместо эмодзи ---------------------------------
import re as _re
from functools import lru_cache as _lru_cache
from pathlib import Path as _Path

from django.utils.safestring import mark_safe as _mark_safe

_ICONS_DIR = _Path(__file__).resolve().parent.parent / "icons"
CATEGORY_ICONS = {
    "uchebnyj-process": "book-open", "kampus": "building-2", "stolovaya": "utensils",
    "sajt-i-servisy": "monitor-smartphone", "meropriyatiya": "calendar-heart",
}  # fmt: skip


@_lru_cache(maxsize=None)
def _svg(name: str) -> str:
    path = _ICONS_DIR / f"{name}.svg"
    if not path.exists():
        path = _ICONS_DIR / "lightbulb.svg"
    svg = _re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8")).strip()
    svg = _re.sub(r'\s+(width|height)="24"', "", svg)
    svg = _re.sub(r'class="[^"]*"', 'class="i i-%s" aria-hidden="true" focusable="false"' % name, svg, count=1)
    return " ".join(svg.split())


@register.simple_tag
def icon(name):
    """{% icon "bell" %} — встроенная SVG-иконка."""
    return _mark_safe(_svg(name))


@register.simple_tag
def cat_icon(category):
    """Иконка категории по её slug (неизвестные категории — лампочка)."""
    return _mark_safe(_svg(CATEGORY_ICONS.get(getattr(category, "slug", ""), "lightbulb")))
