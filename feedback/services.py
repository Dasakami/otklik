"""Бизнес-логика: права, подача предложений, голоса, модерация и аналитика.

Используется и веб-интерфейсом, и REST API.
"""
import re
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.db.models.functions import TruncWeek
from django.utils import timezone

from common.text import name_taken

from .models import (
    Category,
    Comment,
    CommentReport,
    ModerationLog,
    Notification,
    StatusChange,
    SubmissionRecord,
    Suggestion,
    Vote,
)

Status = Suggestion.Status
MODERATORS_GROUP = "Модераторы"
DAILY_LIMIT = 5
COMMENT_LIMIT = 10           # не больше 10 комментариев…
COMMENT_WINDOW_MINUTES = 10  # …за 10 минут от одного пользователя

# Какие переходы статусов разрешены модератору
TRANSITIONS = {
    Status.PENDING: {Status.PUBLISHED, Status.REJECTED},
    Status.PUBLISHED: {Status.PLANNED, Status.IN_PROGRESS, Status.IMPLEMENTED, Status.REJECTED},
    Status.PLANNED: {Status.PUBLISHED, Status.IN_PROGRESS, Status.IMPLEMENTED, Status.REJECTED},
    Status.IN_PROGRESS: {Status.PLANNED, Status.IMPLEMENTED},
    Status.IMPLEMENTED: {Status.IN_PROGRESS},
    Status.REJECTED: {Status.PUBLISHED},
}


# --- Права -----------------------------------------------------------------------


def is_moderator(user) -> bool:
    """Модерировать может только член группы «Модераторы» или администратор (суперпользователь).

    Флаг is_staff (доступ в админ-панель) права модерации не даёт: сотрудник, которому
    открыта админ-панель для справочников, не может рассматривать предложения.
    """
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    cached = getattr(user, "_is_moderator", None)
    if cached is None:
        cached = user.groups.filter(name=MODERATORS_GROUP).exists()
        user._is_moderator = cached
    return cached


def visible_suggestions(user):
    """Опубликованные — всем; свои — автору; все — модераторам."""
    qs = Suggestion.objects.select_related("category", "author")
    if is_moderator(user):
        return qs
    public = Q(status__in=Suggestion.PUBLIC_STATUSES)
    if user.is_authenticated:
        return qs.filter(public | Q(author=user))
    return qs.filter(public)


def can_edit(user, suggestion) -> bool:
    """Автор может править своё предложение, пока оно на модерации."""
    return user.is_authenticated and suggestion.author_id == user.id and suggestion.status == Status.PENDING


# --- Подача ----------------------------------------------------------------------


def check_submission(user, title, instance=None) -> dict:
    errors = {}
    if instance is None:
        since = timezone.now() - timedelta(days=1)
        # Считаем факты отправки, а не существующие предложения: удаление не обнуляет лимит.
        if SubmissionRecord.objects.filter(user=user, created_at__gte=since).count() >= DAILY_LIMIT:
            errors["__all__"] = f"Можно отправить не больше {DAILY_LIMIT} предложений в сутки. Попробуйте завтра."
    others = Suggestion.objects.exclude(status=Status.REJECTED)
    if instance is not None:
        others = others.exclude(pk=instance.pk)
    if title and name_taken(others, "title", " ".join(title.split())):
        errors["title"] = "Предложение с таким заголовком уже есть — найдите его и поддержите голосом."
    return errors


STOP_WORDS = {
    "для", "что", "чтобы", "это", "как", "или", "все", "всех", "так", "уже", "его", "при", "над", "под", "без",
    "есть", "нет", "был", "были", "будет", "можно", "нужно", "надо", "очень", "если", "когда", "только", "предлагаю",
    "также", "этот", "эта", "эти", "которые", "который", "сейчас", "хотя", "бы", "чем", "наш", "наши",
}  # fmt: skip
SYNONYMS = {"телефон": "мобиль", "смартфон": "мобиль", "мобил": "мобиль", "адаптив": "мобиль",
            "розетк": "заряд", "зарядк": "заряд", "кафе": "столов", "буфет": "столов",
            "интернет": "wifi", "вайфа": "wifi"}  # fmt: skip


def text_stems(text: str) -> set[str]:
    """Нормализованные основы слов: нижний регистр, без стоп-слов, обрезанные окончания, синонимы."""
    stems = set()
    for word in re.findall(r"[a-zа-яё0-9]+", text.lower().replace("ё", "е").replace("wi-fi", "wifi")):
        if len(word) < 4 or word in STOP_WORDS:
            continue
        stem = word[:6] if len(word) > 6 else word[:-1] if len(word) > 4 else word
        for key, value in SYNONYMS.items():
            if stem.startswith(key[:5]):
                stem = value
                break
        stems.add(stem)
    return stems


def similarity(a: set, b: set) -> float:
    """Коэффициент Жаккара: доля общих основ среди всех основ двух текстов."""
    return len(a & b) / len(a | b) if a and b else 0.0


def similar_suggestions(title: str, body: str = "", limit: int = 5, exclude_pk=None, threshold: float = 0.2):
    """Предложения, похожие по смыслу: сравниваются основы слов заголовка (вес 2) и текста.

    Используется как подсказка автору при подаче и модератору при поиске дублей.
    """
    query = text_stems(title) | text_stems(body)
    title_stems = text_stems(title)
    if not query:
        return []
    scored = []
    candidates = Suggestion.objects.exclude(status=Status.REJECTED).select_related("category")
    if exclude_pk:
        candidates = candidates.exclude(pk=exclude_pk)
    for s in candidates:
        other_title = text_stems(s.title)
        score = (2 * similarity(title_stems, other_title) + similarity(query, other_title | text_stems(s.body))) / 3
        if score >= threshold:
            scored.append((score, s))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].votes_count))
    return [s for _, s in scored[:limit]]


@transaction.atomic
def submit(*, author, title, body, category, is_anonymous=False) -> Suggestion:
    suggestion = Suggestion.objects.create(
        author=author, title=" ".join(title.split()), body=body.strip(), category=category, is_anonymous=is_anonymous
    )
    StatusChange.objects.create(suggestion=suggestion, new_status=Status.PENDING, actor=author, note="Отправлено автором")
    SubmissionRecord.objects.create(user=author)
    return suggestion


# --- Голоса и комментарии ----------------------------------------------------------


@transaction.atomic
def toggle_vote(suggestion: Suggestion, user) -> bool:
    """Ставит или снимает голос. Возвращает ``True``, если голос теперь стоит."""
    if not suggestion.is_public or suggestion.status == Status.IMPLEMENTED:
        raise ValidationError("Голосовать можно только за опубликованные и ещё не реализованные предложения.")
    if suggestion.author_id == user.pk:
        raise ValidationError("За собственное предложение голосовать нельзя: голос автора и так учтён его подачей.")
    deleted, _ = Vote.objects.filter(suggestion=suggestion, user=user).delete()
    voted = not deleted
    if voted:
        try:
            with transaction.atomic():
                Vote.objects.create(suggestion=suggestion, user=user)
        except IntegrityError:  # двойной клик / гонка запросов
            pass
    recount_votes(suggestion)
    return voted


def recount_votes(suggestion) -> None:
    """Пересчитывает счётчик голосов по таблице голосов (вызывается и при удалении аккаунта)."""
    suggestion.votes_count = Vote.objects.filter(suggestion_id=suggestion.pk).count()
    Suggestion.objects.filter(pk=suggestion.pk).update(votes_count=suggestion.votes_count)


def add_comment(suggestion, user, body, *, official=False) -> Comment:
    if not suggestion.is_public and not is_moderator(user):
        raise ValidationError("Комментировать можно только опубликованные предложения.")
    since = timezone.now() - timedelta(minutes=COMMENT_WINDOW_MINUTES)
    if not is_moderator(user) and Comment.objects.filter(author=user, created_at__gte=since).count() >= COMMENT_LIMIT:
        raise ValidationError(
            f"Слишком много комментариев подряд: не больше {COMMENT_LIMIT} за {COMMENT_WINDOW_MINUTES} минут."
        )
    return Comment.objects.create(suggestion=suggestion, author=user, body=body.strip(),
                                  is_official=official and is_moderator(user))  # fmt: skip


def comment_author_display(comment, suggestion, viewer) -> str:
    """Кого показать автором комментария.

    Если автор анонимного предложения сам его комментирует, имя не раскрывается:
    все, кроме модераторов, видят «Автор предложения».
    """
    if comment.author is None:
        return "удалённый пользователь"
    if suggestion.is_anonymous and comment.author_id == suggestion.author_id \
            and not (viewer is not None and is_moderator(viewer)):
        return "Автор предложения"
    return comment.author.get_full_name() or comment.author.username


@transaction.atomic
def hide_comment(comment, actor, reason: str) -> Comment:
    reason = reason.strip()
    if len(reason) < 5:
        raise ValidationError({"reason": "Укажите причину скрытия (не короче 5 символов)."})
    comment.is_hidden, comment.hidden_reason = True, reason
    comment.hidden_by, comment.hidden_at = actor, timezone.now()
    comment.save(update_fields=["is_hidden", "hidden_reason", "hidden_by", "hidden_at"])
    ModerationLog.objects.create(suggestion=comment.suggestion, action=ModerationLog.Action.COMMENT_HIDDEN,
                                 actor=actor, note=f"{reason}. Текст: «{comment.body[:200]}»")  # fmt: skip
    return comment


@transaction.atomic
def restore_comment(comment, actor) -> Comment:
    comment.is_hidden, comment.hidden_reason, comment.hidden_by, comment.hidden_at = False, "", None, None
    comment.save(update_fields=["is_hidden", "hidden_reason", "hidden_by", "hidden_at"])
    ModerationLog.objects.create(suggestion=comment.suggestion, action=ModerationLog.Action.COMMENT_RESTORED, actor=actor)
    return comment


def log_author_edit(suggestion, before: dict, actor) -> None:
    """Записывает, что автор изменил предложение до модерации (было → стало)."""
    labels = {"title": "заголовок", "body": "текст", "category_id": "категория", "is_anonymous": "анонимность"}
    changed = [label for key, label in labels.items() if before.get(key) != getattr(suggestion, key)]
    if changed:
        note = "Изменено: " + ", ".join(changed)
        if before["title"] != suggestion.title:
            note += f"; заголовок был «{before['title']}»"
        ModerationLog.objects.create(suggestion=suggestion, action=ModerationLog.Action.AUTHOR_EDITED,
                                     actor=actor, note=note[:500])  # fmt: skip


# --- Модерация ---------------------------------------------------------------------


@transaction.atomic
def change_status(suggestion: Suggestion, new_status: str, actor, note: str = "", expected_status: str | None = None) -> Suggestion:
    """Смена статуса модератором.

    Строка предложения перечитывается внутри транзакции, поэтому если два модератора
    одновременно меняют статус, второй получит ошибку, а не перезапишет решение первого.
    ``expected_status`` — статус, который модератор видел на странице.
    """
    note = note.strip()
    Suggestion.objects.select_for_update().filter(pk=suggestion.pk).exists()  # блокировка строки (PostgreSQL)
    suggestion.refresh_from_db()  # актуальное состояние, а не то, что было на странице
    old = suggestion.status
    if expected_status and expected_status != old:
        raise ValidationError({"status": f"Статус уже изменил другой модератор: сейчас «{Status(old).label}». "
                                         "Обновите страницу и проверьте решение."})  # fmt: skip
    own = suggestion.author_id and suggestion.author_id == getattr(actor, "pk", None)
    if own and not actor.is_superuser:
        raise ValidationError({"status": "Нельзя модерировать собственное предложение — это сделает другой модератор."})
    if new_status == old:
        raise ValidationError({"status": "Предложение уже в этом статусе."})
    if new_status not in TRANSITIONS.get(old, set()):
        raise ValidationError(
            {"status": f"Нельзя перевести из «{Status(old).label}» в «{Status(new_status).label}»."}
        )
    if new_status == Status.REJECTED and len(note) < 5:
        raise ValidationError({"note": "Укажите причину отклонения (не короче 5 символов)."})
    suggestion.status = new_status
    suggestion.rejection_reason = note if new_status == Status.REJECTED else ""
    if old == Status.PENDING:
        suggestion.moderated_by, suggestion.moderated_at = actor, timezone.now()
    suggestion.save()
    StatusChange.objects.create(suggestion=suggestion, old_status=old, new_status=new_status, actor=actor, note=note)
    if own:  # исключение для администратора фиксируется в журнале
        ModerationLog.objects.create(suggestion=suggestion, action=ModerationLog.Action.SELF_MODERATED, actor=actor,
                                     note=f"{Status(old).label} → {Status(new_status).label}")  # fmt: skip
    if note and new_status != Status.REJECTED:
        Comment.objects.create(suggestion=suggestion, author=actor, body=note, is_official=True)
    notify_author(suggestion, f"Статус вашего предложения «{suggestion.title[:120]}» изменён: "
                              f"{Status(new_status).label}." + (f" {note[:120]}" if note else ""))  # fmt: skip
    return suggestion


def notify_author(suggestion, text: str) -> None:
    if suggestion.author_id:
        Notification.objects.create(user_id=suggestion.author_id, suggestion=suggestion, text=text[:300])


@transaction.atomic
def merge_duplicate(duplicate: Suggestion, original: Suggestion, actor) -> int:
    """Объединяет дубль с исходным предложением: голоса переносятся, дубль отклоняется со ссылкой.

    Возвращает число перенесённых голосов (голоса тех, кто уже поддержал оригинал, не удваиваются).
    """
    if duplicate.pk == original.pk:
        raise ValidationError({"original": "Нельзя объединить предложение с самим собой."})
    if not original.is_public:
        raise ValidationError({"original": "Объединять можно только с опубликованным предложением."})
    if duplicate.status == Status.REJECTED:
        raise ValidationError({"original": "Предложение уже отклонено."})
    if duplicate.author_id == actor.pk and not actor.is_superuser:
        raise ValidationError({"original": "Нельзя модерировать собственное предложение."})
    already = set(original.votes.values_list("user_id", flat=True)) | {original.author_id}
    moved = 0
    for vote in duplicate.votes.exclude(user_id__in=already):
        Vote.objects.create(suggestion=original, user_id=vote.user_id)
        moved += 1
    if duplicate.author_id and duplicate.author_id not in already:  # автор дубля тоже поддерживает идею
        Vote.objects.create(suggestion=original, user_id=duplicate.author_id)
        moved += 1
    duplicate.votes.all().delete()
    recount_votes(original)
    old = duplicate.status
    duplicate.status, duplicate.duplicate_of = Status.REJECTED, original
    duplicate.rejection_reason = f"Такое предложение уже есть: №{original.pk} «{original.title[:150]}». Голоса перенесены туда."[:255]
    if old == Status.PENDING:
        duplicate.moderated_by, duplicate.moderated_at = actor, timezone.now()
    duplicate.save()
    recount_votes(duplicate)
    StatusChange.objects.create(suggestion=duplicate, old_status=old, new_status=Status.REJECTED, actor=actor,
                                note=f"Объединено с №{original.pk}")  # fmt: skip
    ModerationLog.objects.create(suggestion=duplicate, action=ModerationLog.Action.MERGED, actor=actor,
                                 note=f"С №{original.pk}; перенесено голосов: {moved}")  # fmt: skip
    notify_author(duplicate, f"Ваше предложение «{duplicate.title[:100]}» объединено с похожим №{original.pk}: "
                             "ваш голос перенесён туда.")  # fmt: skip
    return moved


def report_comment(comment, user, reason: str) -> CommentReport:
    reason = reason.strip()
    if len(reason) < 3:
        raise ValidationError("Укажите причину жалобы.")
    if comment.author_id == user.pk:
        raise ValidationError("Нельзя пожаловаться на собственный комментарий.")
    if CommentReport.objects.filter(comment=comment, reporter=user).exists():
        raise ValidationError("Вы уже пожаловались на этот комментарий — модератор его проверит.")
    return CommentReport.objects.create(comment=comment, reporter=user, reason=reason[:255])


@transaction.atomic
def resolve_reports(comment, actor, hide: bool, reason: str = "") -> int:
    if hide and not comment.is_hidden:
        hide_comment(comment, actor, reason or "Нарушение правил по жалобе пользователей")
    n = comment.reports.filter(is_resolved=False).update(is_resolved=True)
    ModerationLog.objects.create(suggestion=comment.suggestion, action=ModerationLog.Action.REPORT_RESOLVED, actor=actor,
                                 note=("Комментарий скрыт" if hide else "Нарушений нет") + f"; жалоб: {n}")  # fmt: skip
    return n


def bulk_publish(suggestions, actor) -> int:
    count = 0
    for s in suggestions:
        if s.status == Status.PENDING and (s.author_id != actor.pk or actor.is_superuser):
            change_status(s, Status.PUBLISHED, actor)
            count += 1
    return count


# --- Аналитика ---------------------------------------------------------------------


def analytics(days: int = 84) -> dict:
    total = Suggestion.objects.count()
    by_status = dict(Suggestion.objects.values_list("status").annotate(n=Count("pk")))
    moderated = total - by_status.get(Status.PENDING, 0)
    rejected = by_status.get(Status.REJECTED, 0)

    categories = list(
        Category.objects.annotate(
            total=Count("suggestions", distinct=True),
            published=Count("suggestions", filter=Q(suggestions__status__in=Suggestion.PUBLIC_STATUSES), distinct=True),
            implemented=Count("suggestions", filter=Q(suggestions__status=Status.IMPLEMENTED), distinct=True),
            votes=Count("suggestions__votes", distinct=True),
        ).order_by("-total", "name")
    )
    max_cat = max((c.total for c in categories), default=0) or 1

    since = timezone.now() - timedelta(days=days)
    weekly = (
        Suggestion.objects.filter(created_at__gte=since)
        .annotate(week=TruncWeek("created_at"))
        .values("week")
        .annotate(n=Count("pk"))
        .order_by("week")
    )
    weeks = [(row["week"], row["n"]) for row in weekly]
    max_week = max((n for _, n in weeks), default=0) or 1

    avg_moderation = (
        Suggestion.objects.filter(moderated_at__isnull=False)
        .annotate(delay=ExpressionWrapper(F("moderated_at") - F("created_at"), output_field=DurationField()))
        .aggregate(avg=Avg("delay"))["avg"]
    )
    return {
        "total": total,
        "pending": by_status.get(Status.PENDING, 0),
        "implemented": by_status.get(Status.IMPLEMENTED, 0),
        "votes": Vote.objects.count(),
        "comments": Comment.objects.count(),
        "approval_rate": round((moderated - rejected) / moderated * 100) if moderated else 0,
        "avg_moderation_hours": round(avg_moderation.total_seconds() / 3600, 1) if avg_moderation else None,
        "statuses": [(value, label, by_status.get(value, 0), by_status.get(value, 0) / (total or 1) * 100)
                     for value, label in Status.choices],  # fmt: skip
        "categories": [(c, c.total / max_cat * 100) for c in categories],
        "weeks": [(w, n, n / max_week * 100) for w, n in weeks],
        "top": Suggestion.objects.filter(status__in=Suggestion.PUBLIC_STATUSES).select_related("category")
        .order_by("-votes_count", "-created_at")[:5],
    }
