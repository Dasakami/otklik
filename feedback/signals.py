from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Suggestion, Vote


@receiver(post_delete, sender=Vote)
def vote_deleted(sender, instance, **kwargs):
    """Голос удалён (в том числе вместе с аккаунтом пользователя) — пересчитываем счётчик."""
    from .services import recount_votes

    suggestion = Suggestion.objects.filter(pk=instance.suggestion_id).first()
    if suggestion is not None:
        recount_votes(suggestion)
