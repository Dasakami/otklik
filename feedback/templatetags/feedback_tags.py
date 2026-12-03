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
