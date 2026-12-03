from .models import CommentReport, Notification, Suggestion
from .services import is_moderator


def site(request):
    moderator = is_moderator(request.user)
    user = request.user
    return {
        "BRAND": "Отклик",
        "is_moderator": moderator,
        "pending_count": Suggestion.objects.filter(status=Suggestion.Status.PENDING).count() if moderator else 0,
        "reports_count": CommentReport.objects.filter(is_resolved=False).count() if moderator else 0,
        "unread_count": Notification.objects.filter(user=user, is_read=False).count() if user.is_authenticated else 0,
    }
