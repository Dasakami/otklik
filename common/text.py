def name_taken(queryset, field: str, value: str) -> bool:
    """Есть ли в queryset запись с таким же значением поля без учёта регистра.

    SQLite сравнивает без учёта регистра только латиницу, поэтому для кириллицы
    сравнение выполняется в Python через ``casefold``.
    """
    target = value.strip().casefold()
    return any(existing.casefold() == target for existing in queryset.values_list(field, flat=True))
