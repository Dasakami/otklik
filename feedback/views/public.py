from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    ListView,
    TemplateView,
    UpdateView,
)

from .. import services
from ..forms import CommentForm, FilterForm, MergeForm, StatusForm, SuggestionForm
from ..models import Category, Comment, Notification, Suggestion, Vote

Status = Suggestion.Status


class HomeView(TemplateView):
    template_name = "home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        public = Suggestion.objects.filter(status__in=Suggestion.PUBLIC_STATUSES)
        context.update(
            top=public.select_related("category").order_by("-votes_count")[:3],
            implemented=public.filter(status=Status.IMPLEMENTED).select_related("category").order_by("-updated_at")[:3],
            categories=Category.objects.filter(is_active=True).annotate(
                n=Count("suggestions", filter=Q(suggestions__status__in=Suggestion.PUBLIC_STATUSES))
            ),
            stats={
                "total": public.count(),
                "implemented": public.filter(status=Status.IMPLEMENTED).count(),
                "votes": Vote.objects.count(),
            },
        )
        return context


class VotedMixin:
    def voted_ids(self):
        user = self.request.user
        return set(Vote.objects.filter(user=user).values_list("suggestion_id", flat=True)) if user.is_authenticated else set()


class SuggestionListView(VotedMixin, ListView):
    template_name = "feedback/list.html"
    context_object_name = "suggestions"
    paginate_by = 10

    def get_queryset(self):
        self.filter_form = FilterForm(self.request.GET or None, statuses=Suggestion.PUBLIC_STATUSES)
        qs = Suggestion.objects.filter(status__in=Suggestion.PUBLIC_STATUSES).select_related("category", "author")
        return self.filter_form.apply(qs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        context.update(filter_form=self.filter_form, query_string=params.urlencode(), voted=self.voted_ids(),
                       categories=Category.objects.all())  # fmt: skip
        return context


class MySuggestionsView(LoginRequiredMixin, VotedMixin, ListView):
    template_name = "feedback/mine.html"
    context_object_name = "suggestions"
    paginate_by = 10

    def get_queryset(self):
        return Suggestion.objects.filter(author=self.request.user).select_related("category").annotate(
            comments_total=Count("comments")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["voted"] = self.voted_ids()
        context["voted_suggestions"] = (
            Suggestion.objects.filter(votes__user=self.request.user).select_related("category").order_by("-votes__created_at")[:5]
        )
        return context


def own_moderation_blocked(user, suggestion) -> bool:
    return suggestion.author_id == user.id and not user.is_superuser


class SuggestionDetailView(VotedMixin, TemplateView):
    template_name = "feedback/detail.html"

    def get_suggestion(self):
        return get_object_or_404(services.visible_suggestions(self.request.user), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        s = self.get_suggestion()
        moderator = services.is_moderator(self.request.user)
        can_moderate = moderator and not own_moderation_blocked(self.request.user, s)
        context.update(
            suggestion=s,
            comments=s.comments.select_related("author").annotate(open_reports=Count("reports", filter=Q(reports__is_resolved=False))),
            comment_form=kwargs.get("comment_form") or CommentForm(),
            status_form=StatusForm(suggestion=s) if moderator and not own_moderation_blocked(self.request.user, s) else None,
            own_suggestion=s.author_id == self.request.user.id,
            mod_log=s.mod_log.select_related("actor") if moderator else None,
            history=s.history.select_related("actor") if (moderator or s.author_id == self.request.user.id) else None,
            can_edit=services.can_edit(self.request.user, s),
            has_voted=s.pk in self.voted_ids(),
            can_vote=s.is_public and s.status != Status.IMPLEMENTED and s.author_id != self.request.user.id,
            merge_form=MergeForm() if can_moderate and s.status != Status.REJECTED else None,
            similar=services.similar_suggestions(s.title, s.body, exclude_pk=s.pk, limit=4) if can_moderate else None,
        )
        return context


class SuggestionCreateView(LoginRequiredMixin, CreateView):
    template_name = "feedback/form.html"
    form_class = SuggestionForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_initial(self):
        return {"category": Category.objects.filter(slug=self.request.GET.get("category")).first()}

    def form_valid(self, form):
        data = form.cleaned_data
        suggestion = services.submit(author=self.request.user, title=data["title"], body=data["body"],
                                     category=data["category"], is_anonymous=data["is_anonymous"])  # fmt: skip
        messages.success(self.request, "Спасибо! Предложение отправлено на модерацию — обычно это занимает до суток.")
        return redirect(suggestion)


class AuthorOwnMixin(LoginRequiredMixin):
    """Автор правит/удаляет своё предложение, пока оно на модерации."""

    model = Suggestion
    context_object_name = "suggestion"

    def get_object(self, queryset=None):
        suggestion = get_object_or_404(services.visible_suggestions(self.request.user), pk=self.kwargs["pk"])
        if not services.can_edit(self.request.user, suggestion):
            raise PermissionDenied("Изменять можно только своё предложение, пока оно на модерации.")
        return suggestion


class SuggestionUpdateView(AuthorOwnMixin, UpdateView):
    template_name = "feedback/form.html"
    form_class = SuggestionForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form):
        before = Suggestion.objects.values("title", "body", "category_id", "is_anonymous").get(pk=self.object.pk)
        response = super().form_valid(form)
        services.log_author_edit(self.object, before, self.request.user)
        messages.success(self.request, "Изменения сохранены.")
        return response


class SuggestionDeleteView(AuthorOwnMixin, DeleteView):
    template_name = "feedback/confirm_delete.html"

    def form_valid(self, form):
        self.object.delete()
        messages.success(self.request, "Предложение удалено.")
        return redirect("feedback:mine")


class VoteView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        suggestion = get_object_or_404(services.visible_suggestions(request.user), pk=pk)
        try:
            voted = services.toggle_vote(suggestion, request.user)
        except ValidationError as exc:
            if request.headers.get("x-requested-with") == "fetch":
                return JsonResponse({"error": exc.messages[0]}, status=400)
            messages.error(request, exc.messages[0])
            return redirect(suggestion)
        if request.headers.get("x-requested-with") == "fetch":
            return JsonResponse({"voted": voted, "votes": suggestion.votes_count})
        return redirect(request.POST.get("next") or suggestion.get_absolute_url())


class CommentCreateView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        suggestion = get_object_or_404(services.visible_suggestions(request.user), pk=pk)
        form = CommentForm(request.POST)
        if form.is_valid():
            try:
                services.add_comment(suggestion, request.user, form.cleaned_data["body"],
                                     official=bool(request.POST.get("official")))  # fmt: skip
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
            else:
                messages.success(request, "Комментарий добавлен.")
            return redirect(suggestion.get_absolute_url() + "#comments")
        view = SuggestionDetailView(request=request, kwargs={"pk": pk})
        return view.render_to_response(view.get_context_data(comment_form=form))


class SimilarView(View):
    """Подсказка при подаче: похожие по смыслу опубликованные предложения (JSON)."""

    def get(self, request):
        title, body = request.GET.get("title", "")[:150], request.GET.get("body", "")[:2000]
        found = [s for s in services.similar_suggestions(title, body) if s.is_public] if len(title) >= 5 else []
        return JsonResponse({"results": [
            {"id": s.pk, "title": s.title, "url": s.get_absolute_url(), "votes": s.votes_count,
             "status": s.get_status_display()} for s in found
        ]})  # fmt: skip


class ReportCommentView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        comment = get_object_or_404(Comment.objects.select_related("suggestion"), pk=pk)
        suggestion = get_object_or_404(services.visible_suggestions(request.user), pk=comment.suggestion_id)
        try:
            services.report_comment(comment, request.user, request.POST.get("reason", ""))
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            messages.success(request, "Жалоба отправлена модератору. Спасибо!")
        return redirect(suggestion.get_absolute_url() + "#comments")


class NotificationsView(LoginRequiredMixin, ListView):
    template_name = "feedback/notifications.html"
    context_object_name = "notifications"
    paginate_by = 20

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user).select_related("suggestion")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Отмечаем прочитанными после того, как список выбран (на странице видно, что было новым)
        context["unread_ids"] = set(
            Notification.objects.filter(user=self.request.user, is_read=False).values_list("pk", flat=True)
        )
        Notification.objects.filter(user=self.request.user, is_read=False).update(is_read=True)
        return context
