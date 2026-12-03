from django.urls import path

from .views import moderation as mod
from .views import public

app_name = "feedback"

urlpatterns = [
    path("", public.HomeView.as_view(), name="home"),
    path("ideas/", public.SuggestionListView.as_view(), name="list"),
    path("ideas/new/", public.SuggestionCreateView.as_view(), name="create"),
    path("ideas/mine/", public.MySuggestionsView.as_view(), name="mine"),
    path("ideas/similar/", public.SimilarView.as_view(), name="similar"),
    path("notifications/", public.NotificationsView.as_view(), name="notifications"),
    path("comments/<int:pk>/report/", public.ReportCommentView.as_view(), name="comment_report"),
    path("ideas/<int:pk>/", public.SuggestionDetailView.as_view(), name="detail"),
    path("ideas/<int:pk>/edit/", public.SuggestionUpdateView.as_view(), name="edit"),
    path("ideas/<int:pk>/delete/", public.SuggestionDeleteView.as_view(), name="delete"),
    path("ideas/<int:pk>/vote/", public.VoteView.as_view(), name="vote"),
    path("ideas/<int:pk>/comment/", public.CommentCreateView.as_view(), name="comment"),
    # Модерация
    path("moderation/", mod.QueueView.as_view(), name="queue"),
    path("moderation/publish/", mod.BulkPublishView.as_view(), name="bulk_publish"),
    path("moderation/<int:pk>/status/", mod.ChangeStatusView.as_view(), name="change_status"),
    path("moderation/comments/<int:pk>/hide/", mod.CommentHideView.as_view(), name="comment_hide"),
    path("moderation/comments/<int:pk>/restore/", mod.CommentRestoreView.as_view(), name="comment_restore"),
    path("moderation/<int:pk>/merge/", mod.MergeView.as_view(), name="merge"),
    path("moderation/comments/<int:pk>/reports/", mod.ResolveReportsView.as_view(), name="resolve_reports"),
    path("moderation/report/", mod.ReportView.as_view(), name="report"),
    path("moderation/analytics/", mod.AnalyticsView.as_view(), name="analytics"),
    path("moderation/categories/", mod.CategoryListView.as_view(), name="categories"),
    path("moderation/categories/new/", mod.CategoryCreateView.as_view(), name="category_create"),
    path("moderation/categories/<int:pk>/edit/", mod.CategoryUpdateView.as_view(), name="category_edit"),
    path("moderation/categories/<int:pk>/delete/", mod.CategoryDeleteView.as_view(), name="category_delete"),
]
