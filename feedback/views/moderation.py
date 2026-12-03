from django.contrib import messages
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    ListView,
    TemplateView,
    UpdateView,
)

from .. import reports, services
from ..forms import CategoryForm, MergeForm, StatusForm
from ..models import (
    Category,
    Comment,
    CommentReport,
    ModerationLog,
    StatusChange,
    Suggestion,
)

Status = Suggestion.Status


class ModeratorRequiredMixin(AccessMixin):
    """Только модераторы (группа «Модераторы» или администратор). Аноним — на вход, остальные — 403."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not services.is_moderator(request.user):
            raise PermissionDenied("Раздел доступен только модераторам.")
        return super().dispatch(request, *args, **kwargs)


class QueueView(ModeratorRequiredMixin, ListView):
    """Очередь модерации и все предложения с фильтром по статусу."""

    template_name = "moderation/queue.html"
    context_object_name = "suggestions"
    paginate_by = 15

    def get_queryset(self):
        self.status = self.request.GET.get("status", Status.PENDING)
        qs = Suggestion.objects.select_related("category", "author").annotate(comments_total=Count("comments"))
        if self.status in Status.values:
            qs = qs.filter(status=self.status)
        return qs.order_by("created_at" if self.status == Status.PENDING else "-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        counts = dict(Suggestion.objects.values_list("status").annotate(n=Count("pk")))
        context.update(
            current=self.status,
            tabs=[(v, label, counts.get(v, 0)) for v, label in Status.choices],
            query_string=f"status={self.status}",
            reports_open=CommentReport.objects.filter(is_resolved=False).select_related("comment", "comment__suggestion")[:20],
            recent=StatusChange.objects.exclude(old_status="").select_related("actor", "suggestion")[:8],
        )
        return context


class ChangeStatusView(ModeratorRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        suggestion = get_object_or_404(Suggestion, pk=pk)
        form = StatusForm(request.POST, suggestion=suggestion)
        if form.is_valid():
            try:
                services.change_status(suggestion, form.cleaned_data["status"], request.user, form.cleaned_data["note"],
                                       expected_status=form.cleaned_data.get("expected_status") or None)  # fmt: skip
            except ValidationError as exc:
                for msgs in exc.message_dict.values():
                    messages.error(request, " ".join(msgs))
            else:
                messages.success(request, f"Статус изменён: «{suggestion.get_status_display()}».")
        else:
            messages.error(request, "Выберите допустимый статус.")
        return redirect(request.POST.get("next") or suggestion.get_absolute_url())


class BulkPublishView(ModeratorRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        ids = [i for i in request.POST.getlist("ids") if i.isdigit()]
        count = services.bulk_publish(Suggestion.objects.filter(pk__in=ids), request.user)
        if count:
            messages.success(request, f"Опубликовано предложений: {count}.")
        else:
            messages.info(request, "Отметьте предложения, которые нужно опубликовать.")
        return redirect("feedback:queue")


class CommentHideView(ModeratorRequiredMixin, View):
    """Скрытие комментария с причиной (вместо удаления — текст и след остаются)."""

    http_method_names = ["post"]

    def post(self, request, pk):
        comment = get_object_or_404(Comment, pk=pk)
        try:
            services.hide_comment(comment, request.user, request.POST.get("reason", ""))
        except ValidationError as exc:
            messages.error(request, " ".join(m for msgs in exc.message_dict.values() for m in msgs))
        else:
            messages.success(request, "Комментарий скрыт. Причина видна всем, текст — только модераторам.")
        return redirect(comment.suggestion.get_absolute_url() + "#comments")


class CommentRestoreView(ModeratorRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        comment = get_object_or_404(Comment, pk=pk)
        services.restore_comment(comment, request.user)
        messages.success(request, "Комментарий снова виден.")
        return redirect(comment.suggestion.get_absolute_url() + "#comments")


class MergeView(ModeratorRequiredMixin, View):
    """Объединение дубля с исходным предложением."""

    http_method_names = ["post"]

    def post(self, request, pk):
        duplicate = get_object_or_404(Suggestion, pk=pk)
        form = MergeForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Укажите номер исходного предложения.")
            return redirect(duplicate)
        original = Suggestion.objects.filter(pk=form.cleaned_data["original"]).first()
        if original is None:
            messages.error(request, "Предложение с таким номером не найдено.")
            return redirect(duplicate)
        try:
            moved = services.merge_duplicate(duplicate, original, request.user)
        except ValidationError as exc:
            messages.error(request, " ".join(m for msgs in exc.message_dict.values() for m in msgs))
            return redirect(duplicate)
        messages.success(request, f"Предложения объединены, перенесено голосов: {moved}.")
        return redirect(original)


class ResolveReportsView(ModeratorRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        comment = get_object_or_404(Comment, pk=pk)
        hide = request.POST.get("decision") == "hide"
        services.resolve_reports(comment, request.user, hide, request.POST.get("reason", ""))
        messages.success(request, "Жалобы рассмотрены" + (", комментарий скрыт." if hide else ": нарушений нет."))
        return redirect(request.POST.get("next") or "feedback:queue")


class ReportView(ModeratorRequiredMixin, TemplateView):
    """Отчёт за месяц / семестр / учебный год; ?format=xlsx — выгрузка в Excel."""

    template_name = "moderation/report.html"

    def get(self, request, *args, **kwargs):
        period = request.GET.get("period", "month")
        if period not in dict(reports.PERIODS):
            period = "month"
        self.report = reports.build_report(period)
        if request.GET.get("format") == "xlsx":
            response = HttpResponse(
                reports.report_xlsx(self.report),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="otklik-report-{period}-{self.report["end"]:%Y%m%d}.xlsx"'
            return response
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(r=self.report, periods=reports.PERIODS, **kwargs)


class AnalyticsView(ModeratorRequiredMixin, TemplateView):
    template_name = "moderation/analytics.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(a=services.analytics(), **kwargs)


# --- Категории ---------------------------------------------------------------------


class CategoryListView(ModeratorRequiredMixin, ListView):
    template_name = "moderation/categories.html"
    context_object_name = "categories"

    def get_queryset(self):
        return Category.objects.annotate(total=Count("suggestions"))


class CategoryFormMixin(ModeratorRequiredMixin):
    model = Category
    form_class = CategoryForm
    template_name = "moderation/category_form.html"
    success_url = reverse_lazy("feedback:categories")

    def form_valid(self, form):
        messages.success(self.request, f"Категория «{form.cleaned_data['name']}» сохранена.")
        return super().form_valid(form)


class CategoryCreateView(CategoryFormMixin, CreateView):
    pass


class CategoryUpdateView(CategoryFormMixin, UpdateView):
    pass


class CategoryDeleteView(ModeratorRequiredMixin, DeleteView):
    model = Category
    template_name = "moderation/category_delete.html"
    success_url = reverse_lazy("feedback:categories")
    context_object_name = "category"

    def form_valid(self, form):
        name = self.object.name
        try:
            self.object.delete()
            ModerationLog.objects.create(action=ModerationLog.Action.CATEGORY_DELETED, actor=self.request.user,
                                         note=f"Категория «{name}»")  # fmt: skip
        except ProtectedError:
            messages.error(self.request, "В категории есть предложения — её нельзя удалить. Отключите приём предложений.")
        else:
            messages.success(self.request, "Категория удалена.")
        return redirect(self.success_url)
