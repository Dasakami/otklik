"""Админ-панель.

Правила безопасности:
* статус, автор, анонимность и голоса предложения в админ-панели только для чтения —
  модерация идёт только через сайт, где проверяются переходы статусов и запрет
  рассматривать собственное предложение;
* изменять предложения в админ-панели может только суперпользователь;
* журналы (история статусов, журнал модерации, голоса) — только для чтения для всех.
  Это ограничение интерфейса: при прямом доступе к файлу базы данных записи изменить можно,
  поэтому доступ к серверу и резервным копиям должен быть только у администратора.
"""
from django.contrib import admin

from .models import (
    Category,
    Comment,
    CommentReport,
    ModerationLog,
    Notification,
    StatusChange,
    Suggestion,
    Vote,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("icon", "name", "slug", "is_active", "order")
    list_editable = ("is_active", "order")
    prepopulated_fields = {"slug": ("name",)}


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0
    fields = ("author", "body", "is_official", "is_hidden", "hidden_reason", "created_at")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class HistoryInline(admin.TabularInline):
    model = StatusChange
    extra = 0
    readonly_fields = ("old_status", "new_status", "actor", "note", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Suggestion)
class SuggestionAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "status", "votes_count", "created_at")
    list_filter = ("status", "category")
    search_fields = ("title", "body")
    readonly_fields = ("author", "is_anonymous", "status", "rejection_reason", "votes_count", "moderated_by",
                       "moderated_at", "duplicate_of")  # fmt: skip
    inlines = [CommentInline, HistoryInline]

    def has_add_permission(self, request):
        return False  # предложения подаются только через сайт

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Vote)
class VoteAdmin(ReadOnlyAdmin):
    list_display = ("suggestion", "created_at")


@admin.register(StatusChange)
class StatusChangeAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "suggestion", "old_status", "new_status", "actor")


@admin.register(ModerationLog)
class ModerationLogAdmin(ReadOnlyAdmin):
    """Журнал только для чтения: в админ-панели записи нельзя добавить, изменить или удалить."""

    list_display = ("created_at", "action", "actor", "suggestion", "note")
    list_filter = ("action",)


@admin.register(CommentReport)
class CommentReportAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "comment", "reason", "is_resolved")


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "user", "text", "is_read")
