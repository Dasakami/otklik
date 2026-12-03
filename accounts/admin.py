from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "specialty", "course", "group_name", "email_confirmed")
    list_filter = ("specialty", "course", "email_confirmed")
    search_fields = ("user__username", "user__last_name", "group_name")
