from django.core.exceptions import ValidationError as DjangoValidationError
from django.views.generic import TemplateView
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from feedback import services
from feedback.models import Category, Suggestion

from .serializers import (
    CategorySerializer,
    CommentSerializer,
    StatusSerializer,
    SuggestionSerializer,
)


def _django_errors(exc):
    return ValidationError(exc.message_dict if hasattr(exc, "error_dict") else {"detail": exc.messages})


class IsModerator(permissions.BasePermission):
    message = "Доступно только модераторам."

    def has_permission(self, request, view):
        return services.is_moderator(request.user)


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """Категории — для чтения всем."""

    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


class SuggestionViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Предложения. Читать опубликованные может каждый, отправлять — авторизованные.

    Фильтры: ``?category=<slug>``, ``?status=``, ``?ordering=popular|new``, ``?mine=1``.
    """

    serializer_class = SuggestionSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        qs = services.visible_suggestions(self.request.user)
        p = self.request.query_params
        if p.get("category"):
            qs = qs.filter(category__slug=p["category"])
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("mine") and self.request.user.is_authenticated:
            qs = qs.filter(author=self.request.user)
        return qs.order_by("-created_at" if p.get("ordering") == "new" else "-votes_count", "-created_at")

    def perform_create(self, serializer):
        d = serializer.validated_data
        serializer.instance = services.submit(author=self.request.user, title=d["title"], body=d["body"],
                                              category=d["category"], is_anonymous=d.get("is_anonymous", False))  # fmt: skip

    @action(detail=True, methods=["post"], permission_classes=[permissions.IsAuthenticated])
    def vote(self, request, pk=None):
        suggestion = self.get_object()
        try:
            voted = services.toggle_vote(suggestion, request.user)
        except DjangoValidationError as exc:
            raise _django_errors(exc) from exc
        return Response({"voted": voted, "votes_count": suggestion.votes_count})

    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        suggestion = self.get_object()
        if request.method == "GET":
            comments = suggestion.comments.select_related("author", "suggestion")
            return Response(CommentSerializer(comments, many=True, context={"request": request}).data)
        serializer = CommentSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            comment = services.add_comment(suggestion, request.user, serializer.validated_data["body"],
                                           official=bool(request.data.get("official")))  # fmt: skip
        except DjangoValidationError as exc:
            raise _django_errors(exc) from exc
        return Response(CommentSerializer(comment, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], permission_classes=[IsModerator])
    def status(self, request, pk=None):
        suggestion = self.get_object()
        serializer = StatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            services.change_status(suggestion, serializer.validated_data["status"], request.user,
                                   serializer.validated_data.get("note", ""))  # fmt: skip
        except DjangoValidationError as exc:
            raise _django_errors(exc) from exc
        return Response(self.get_serializer(suggestion).data)


class StatsView(APIView):
    permission_classes = [IsModerator]

    def get(self, request):
        a = services.analytics()
        return Response({
            "total": a["total"], "pending": a["pending"], "implemented": a["implemented"],
            "votes": a["votes"], "comments": a["comments"], "approval_rate": a["approval_rate"],
            "avg_moderation_hours": a["avg_moderation_hours"],
            "by_status": {value: count for value, _, count, _ in a["statuses"]},
            "by_category": [{"category": c.slug, "total": c.total, "implemented": c.implemented, "votes": c.votes}
                            for c, _ in a["categories"]],
            "weekly": [{"week": w.date().isoformat(), "count": n} for w, n, _ in a["weeks"]],
        })  # fmt: skip


class MeView(APIView):
    def get(self, request):
        user = request.user
        return Response({
            "username": user.username, "full_name": user.get_full_name(),
            "is_moderator": services.is_moderator(user),
            "suggestions": Suggestion.objects.filter(author=user).count(),
            "votes": user.votes.count(),
        })  # fmt: skip


class ApiDocsView(TemplateView):
    template_name = "api/docs.html"


