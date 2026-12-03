"""Отчёты за период (месяц, семестр, учебный год) с разбивкой по категориям,
специальностям и учебным группам; выгрузка в Excel."""
from datetime import date, datetime, time
from io import BytesIO

from django.db.models import Count, Q
from django.utils import timezone

from accounts.models import Profile

from .models import Category, Suggestion, Vote

Status = Suggestion.Status
PERIODS = [("month", "Текущий месяц"), ("semester", "Текущий семестр"), ("year", "Учебный год")]


def period_bounds(period: str, today: date | None = None) -> tuple[date, date, str]:
    today = today or timezone.localdate()
    study_year = today.year if today.month >= 9 else today.year - 1
    if period == "month":
        start = today.replace(day=1)
        label = f"{start:%m.%Y}"
    elif period == "semester":
        start = date(study_year, 9, 1) if today.month >= 9 else date(today.year, 2, 1) if today.month >= 2 else date(study_year, 9, 1)
        label = ("осенний" if start.month == 9 else "весенний") + f" семестр {study_year}/{study_year + 1}"
    else:
        start = date(study_year, 9, 1)
        label = f"учебный год {study_year}/{study_year + 1}"
    return start, today, label


def build_report(period: str = "month", today: date | None = None) -> dict:
    start, end, label = period_bounds(period, today)
    tz = timezone.get_current_timezone()
    since = datetime.combine(start, time.min, tzinfo=tz)
    until = datetime.combine(end, time.max, tzinfo=tz)
    qs = Suggestion.objects.filter(created_at__range=(since, until))
    counts = lambda field: list(  # noqa: E731
        qs.values(field).annotate(
            total=Count("pk"),
            implemented=Count("pk", filter=Q(status=Status.IMPLEMENTED)),
            rejected=Count("pk", filter=Q(status=Status.REJECTED)),
        ).order_by("-total")
    )
    specialty_names = dict(Profile.SPECIALTIES)
    by_specialty = [{**row, "name": specialty_names.get(row["author__profile__specialty"], "не указана")}
                    for row in counts("author__profile__specialty")]  # fmt: skip
    by_group = [{**row, "name": row["author__profile__group_name"] or "не указана"} for row in counts("author__profile__group_name")]
    cat_names = dict(Category.objects.values_list("pk", "name"))
    by_category = [{**row, "name": cat_names.get(row["category"], "—")} for row in counts("category")]
    return {
        "period": period, "label": label, "start": start, "end": end,
        "total": qs.count(),
        "implemented": qs.filter(status=Status.IMPLEMENTED).count(),
        "rejected": qs.filter(status=Status.REJECTED).count(),
        "pending": qs.filter(status=Status.PENDING).count(),
        "votes": Vote.objects.filter(created_at__range=(since, until)).count(),
        "by_category": by_category, "by_specialty": by_specialty, "by_group": by_group,
        "rows": qs.select_related("category", "author__profile").order_by("created_at"),
    }  # fmt: skip


def report_xlsx(report: dict) -> bytes:
    """Excel-файл: лист «Сводка» и лист «Предложения». Анонимные авторы не раскрываются."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79")

    def table(ws, start_row, title, header, rows):
        ws.cell(start_row, 1, title).font = Font(bold=True, size=12)
        for col, text in enumerate(header, 1):
            c = ws.cell(start_row + 1, col, text)
            c.font, c.fill = head_font, head_fill
        for i, row in enumerate(rows, start_row + 2):
            for col, value in enumerate(row, 1):
                ws.cell(i, col, value)
        return start_row + len(rows) + 3

    ws = wb.active
    ws.title = "Сводка"
    ws["A1"] = f"Отчёт платформы «Отклик»: {report['label']} ({report['start']:%d.%m.%Y} – {report['end']:%d.%m.%Y})"
    ws["A1"].font = Font(bold=True, size=14)
    row = table(ws, 3, "Итоги", ["Показатель", "Значение"], [
        ("Предложений подано", report["total"]), ("Реализовано", report["implemented"]),
        ("Отклонено", report["rejected"]), ("На модерации", report["pending"]), ("Голосов отдано", report["votes"]),
    ])  # fmt: skip
    header = ["Название", "Подано", "Реализовано", "Отклонено"]
    for title, key in [("По категориям", "by_category"), ("По специальностям", "by_specialty"), ("По учебным группам", "by_group")]:
        row = table(ws, row, title, header, [(r["name"], r["total"], r["implemented"], r["rejected"]) for r in report[key]])
    ws.column_dimensions["A"].width = 52
    for col in "BCD":
        ws.column_dimensions[col].width = 14

    ws2 = wb.create_sheet("Предложения")
    rows = []
    for s in report["rows"]:
        profile = getattr(s.author, "profile", None) if s.author and not s.is_anonymous else None
        rows.append((s.pk, timezone.localtime(s.created_at).strftime("%d.%m.%Y"), s.title, s.category.name,
                     s.get_status_display(), s.votes_count, s.author_display,
                     profile.group_name if profile else ("скрыто" if s.is_anonymous else "")))  # fmt: skip
    table(ws2, 1, "Предложения за период", ["№", "Дата", "Заголовок", "Категория", "Статус", "Голосов", "Автор", "Группа"], rows)
    for col, width in zip("ABCDEFGH", [6, 12, 60, 22, 16, 10, 26, 14]):
        ws2.column_dimensions[col].width = width
    for r in ws2.iter_rows(min_row=3):
        r[2].alignment = Alignment(wrap_text=True)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
