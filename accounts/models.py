from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Profile(models.Model):
    """Учебные данные студента: специальность, курс, группа и подтверждение почты."""

    SPECIALTIES = [
        ("ПОВТ", "Программное обеспечение вычислительной техники"),
        ("ПОАС", "Программное обеспечение автоматизированных систем"),
        ("ИС", "Информационные системы"),
        ("ЭК", "Экономика и бухгалтерский учёт"),
        ("ДР", "Другая / сотрудник колледжа"),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    specialty = models.CharField("Специальность", max_length=8, choices=SPECIALTIES, blank=True)
    course = models.PositiveSmallIntegerField("Курс", null=True, blank=True, choices=[(i, f"{i} курс") for i in range(1, 5)])
    group_name = models.CharField("Учебная группа", max_length=20, blank=True, db_index=True)
    email_confirmed = models.BooleanField("Почта подтверждена", default=False)

    class Meta:
        verbose_name = "Профиль студента"
        verbose_name_plural = "Профили студентов"

    def __str__(self):
        return f"{self.user.username} ({self.group_name or 'без группы'})"


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(user=instance)
