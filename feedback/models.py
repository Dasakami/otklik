from django.conf import settings
from django.db import models
from django.urls import reverse


class Category(models.Model):
    """Категория предложений: «Учебный процесс», «Столовая», «Сайт» и т. п."""

    name = models.CharField("Название", max_length=80, unique=True)
    slug = models.SlugField("Адрес (slug)", max_length=80, unique=True, allow_unicode=True)
    description = models.CharField("Описание", max_length=255, blank=True)
    icon = models.CharField("Значок (эмодзи)", max_length=8, default="💡")
    is_active = models.BooleanField("Принимает предложения", default=True)
    order = models.PositiveSmallIntegerField("Порядок", default=0)

    class Meta:
        verbose_name = "Категория"
        verbose_name_plural = "Категории"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("feedback:list") + f"?category={self.slug}"


class Suggestion(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "На модерации"
        PUBLISHED = "published", "Опубликовано"
        PLANNED = "planned", "Запланировано"
        IN_PROGRESS = "in_progress", "В работе"
        IMPLEMENTED = "implemented", "Реализовано"
        REJECTED = "rejected", "Отклонено"

    # Статусы, в которых предложение видно всем
    PUBLIC_STATUSES = (Status.PUBLISHED, Status.PLANNED, Status.IN_PROGRESS, Status.IMPLEMENTED)

    title = models.CharField("Заголовок", max_length=150)
    body = models.TextField("Описание")
    category = models.ForeignKey(Category, verbose_name="Категория", on_delete=models.PROTECT, related_name="suggestions")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Автор", on_delete=models.SET_NULL, null=True, related_name="suggestions"
    )
    is_anonymous = models.BooleanField("Скрыть моё имя", default=False,
                                       help_text="Модераторы увидят автора, остальные — нет.")  # fmt: skip
    status = models.CharField("Статус", max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    rejection_reason = models.CharField("Причина отклонения", max_length=255, blank=True)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Модератор", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="moderated_suggestions",
    )  # fmt: skip
    moderated_at = models.DateTimeField("Дата модерации", null=True, blank=True)
    votes_count = models.PositiveIntegerField("Голосов", default=0, editable=False)
    duplicate_of = models.ForeignKey(
        "self", verbose_name="Объединено с", on_delete=models.SET_NULL, null=True, blank=True, related_name="duplicates"
    )
    created_at = models.DateTimeField("Создано", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("Изменено", auto_now=True)

    class Meta:
        verbose_name = "Предложение"
        verbose_name_plural = "Предложения"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("feedback:detail", args=[self.pk])

    @property
    def is_public(self) -> bool:
        return self.status in self.PUBLIC_STATUSES

    @property
    def author_display(self) -> str:
        if self.is_anonymous:
            return "Аноним"
        if not self.author:
            return "Удалённый пользователь"
        return self.author.get_full_name() or self.author.username


class Vote(models.Model):
    suggestion = models.ForeignKey(Suggestion, verbose_name="Предложение", on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Пользователь", on_delete=models.CASCADE, related_name="votes")
    created_at = models.DateTimeField("Время", auto_now_add=True)

    class Meta:
        verbose_name = "Голос"
        verbose_name_plural = "Голоса"
        constraints = [models.UniqueConstraint(fields=["suggestion", "user"], name="one_vote_per_user")]


class Comment(models.Model):
    suggestion = models.ForeignKey(Suggestion, verbose_name="Предложение", on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Автор", on_delete=models.SET_NULL, null=True)
    body = models.TextField("Текст", max_length=2000)
    is_official = models.BooleanField("Официальный ответ", default=False)
    # Модератор не удаляет комментарий, а скрывает его с причиной: след остаётся.
    is_hidden = models.BooleanField("Скрыт модератором", default=False)
    hidden_reason = models.CharField("Причина скрытия", max_length=255, blank=True)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Кто скрыл", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )  # fmt: skip
    hidden_at = models.DateTimeField("Когда скрыт", null=True, blank=True)
    created_at = models.DateTimeField("Время", auto_now_add=True)

    class Meta:
        verbose_name = "Комментарий"
        verbose_name_plural = "Комментарии"
        ordering = ["created_at"]

    def __str__(self):
        return self.body[:50]


class StatusChange(models.Model):
    """История модерации: каждый переход статуса с автором и пояснением."""

    suggestion = models.ForeignKey(Suggestion, verbose_name="Предложение", on_delete=models.CASCADE, related_name="history")
    old_status = models.CharField("Был статус", max_length=12, choices=Suggestion.Status.choices, blank=True)
    new_status = models.CharField("Стал статус", max_length=12, choices=Suggestion.Status.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Кто изменил", on_delete=models.SET_NULL, null=True)
    note = models.CharField("Пояснение", max_length=255, blank=True)
    created_at = models.DateTimeField("Время", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Смена статуса"
        verbose_name_plural = "История модерации"
        ordering = ["-created_at", "-pk"]


class ModerationLog(models.Model):
    """Журнал действий модераторов и авторов, которые не меняют статус предложения."""

    class Action(models.TextChoices):
        COMMENT_HIDDEN = "comment_hidden", "Комментарий скрыт"
        COMMENT_RESTORED = "comment_restored", "Комментарий восстановлен"
        AUTHOR_EDITED = "author_edited", "Автор изменил предложение"
        SELF_MODERATED = "self_moderated", "Администратор рассмотрел своё предложение"
        MERGED = "merged", "Объединено с другим предложением"
        REPORT_RESOLVED = "report_resolved", "Жалоба рассмотрена"
        CATEGORY_DELETED = "category_deleted", "Категория удалена"

    suggestion = models.ForeignKey(
        Suggestion, verbose_name="Предложение", on_delete=models.CASCADE, null=True, blank=True, related_name="mod_log"
    )
    action = models.CharField("Действие", max_length=20, choices=Action.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Кто", on_delete=models.SET_NULL, null=True)
    note = models.CharField("Пояснение", max_length=500, blank=True)
    created_at = models.DateTimeField("Время", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Действие модерации"
        verbose_name_plural = "Журнал модерации"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_action_display()} — {self.created_at:%d.%m.%Y %H:%M}"


class SubmissionRecord(models.Model):
    """Факт отправки предложения. Не удаляется вместе с предложением —
    по нему считается лимит «5 в сутки», и удаление не позволяет его обойти."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Отправка предложения"
        verbose_name_plural = "Отправки предложений"


class Notification(models.Model):
    """Уведомление пользователю на сайте: смена статуса его предложения, ответ модератора."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    suggestion = models.ForeignKey(Suggestion, on_delete=models.CASCADE, null=True, related_name="+")
    text = models.CharField("Текст", max_length=300)
    is_read = models.BooleanField("Прочитано", default=False)
    created_at = models.DateTimeField("Время", auto_now_add=True)

    class Meta:
        verbose_name = "Уведомление"
        verbose_name_plural = "Уведомления"
        ordering = ["-created_at"]


class CommentReport(models.Model):
    """Жалоба пользователя на неуместный комментарий."""

    comment = models.ForeignKey(Comment, verbose_name="Комментарий", on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Кто пожаловался", on_delete=models.SET_NULL, null=True)
    reason = models.CharField("Причина", max_length=255)
    is_resolved = models.BooleanField("Рассмотрена", default=False)
    created_at = models.DateTimeField("Время", auto_now_add=True)

    class Meta:
        verbose_name = "Жалоба на комментарий"
        verbose_name_plural = "Жалобы на комментарии"
        ordering = ["is_resolved", "-created_at"]
        constraints = [models.UniqueConstraint(fields=["comment", "reporter"], name="one_report_per_user")]
