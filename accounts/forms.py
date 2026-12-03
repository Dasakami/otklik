import re

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)

from common.forms import StyledFormMixin

from . import security
from .models import Profile

User = get_user_model()
GROUP_RE = re.compile(r"^[А-ЯЁA-Z]{2,6}-\d-\d{2}$")


class LoginForm(StyledFormMixin, AuthenticationForm):
    """Вход с ограничением попыток: после 5 ошибок подряд вход блокируется на 15 минут."""

    error_messages = {
        **AuthenticationForm.error_messages,
        "locked": "Слишком много неудачных попыток входа. Попробуйте через %(minutes)s минут или восстановите пароль.",
        "inactive": "Аккаунт не активирован: перейдите по ссылке из письма, отправленного на вашу почту.",
    }

    def clean(self):
        username = self.cleaned_data.get("username") or ""
        ip = security.client_ip(self.request) if self.request else "unknown"
        if security.login_locked(username, ip):
            raise forms.ValidationError(self.error_messages["locked"], code="locked",
                                        params={"minutes": security.LOGIN_LOCK_MINUTES})  # fmt: skip
        user = User.objects.filter(username__iexact=username).first()
        if user and not user.is_active and user.check_password(self.cleaned_data.get("password") or ""):
            raise forms.ValidationError(self.error_messages["inactive"], code="inactive")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            security.register_login_failure(username, ip)
            raise
        security.reset_login_failures(username, ip)
        return cleaned


class RegistrationForm(StyledFormMixin, UserCreationForm):
    first_name = forms.CharField(label="Имя", max_length=150)
    last_name = forms.CharField(label="Фамилия", max_length=150)
    email = forms.EmailField(label="Электронная почта", help_text="На неё придёт ссылка для подтверждения.")
    specialty = forms.ChoiceField(label="Специальность", choices=[("", "— выберите —")] + Profile.SPECIALTIES)
    course = forms.TypedChoiceField(label="Курс", coerce=int, choices=[("", "—")] + [(i, f"{i} курс") for i in range(1, 5)])
    group_name = forms.CharField(label="Учебная группа", max_length=20, help_text="Например: ПОВТ-4-24")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        domains = getattr(settings, "ALLOWED_EMAIL_DOMAINS", [])
        if domains and email.rsplit("@", 1)[-1] not in domains:
            raise forms.ValidationError("Регистрация доступна только с почтой колледжа: " + ", ".join("@" + d for d in domains))
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Пользователь с такой почтой уже зарегистрирован.")
        return email

    def clean_group_name(self):
        group = self.cleaned_data["group_name"].strip().upper().replace(" ", "")
        if not GROUP_RE.match(group):
            raise forms.ValidationError("Укажите группу в виде ПОВТ-4-24: буквы, курс, год поступления.")
        return group

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_active = False  # активируется по ссылке из письма
        if commit:
            user.save()
            Profile.objects.filter(user=user).update(specialty=self.cleaned_data["specialty"],
                                                     course=self.cleaned_data["course"],
                                                     group_name=self.cleaned_data["group_name"])  # fmt: skip
        return user


class StyledPasswordResetForm(StyledFormMixin, PasswordResetForm):
    pass


class StyledSetPasswordForm(StyledFormMixin, SetPasswordForm):
    pass
