from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth import views as auth_views
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sites.shortcuts import get_current_site
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views import View
from django.views.generic import CreateView

from . import security
from .forms import (
    LoginForm,
    RegistrationForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
)
from .models import Profile

User = get_user_model()


class UserLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def send_activation_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = request.build_absolute_uri(reverse("accounts:activate", args=[uid, token]))
    body = render_to_string("accounts/email/activation.txt", {"user": user, "link": link,
                                                               "site": get_current_site(request).name})  # fmt: skip
    send_mail("Подтверждение регистрации на платформе «Отклик»", body, None, [user.email])


class RegisterView(CreateView):
    template_name = "accounts/register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("feedback:home")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(self.success_url)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if not security.registration_allowed(security.client_ip(self.request)):
            form.add_error(None, "С этого адреса уже было несколько регистраций за последний час. Попробуйте позже.")
            return self.form_invalid(form)
        user = form.save()
        send_activation_email(self.request, user)
        return render(self.request, "accounts/check_email.html", {"email": user.email})


class ActivateView(View):
    def get(self, request, uidb64, token):
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            user = None
        if user is None or not default_token_generator.check_token(user, token):
            messages.error(request, "Ссылка подтверждения недействительна или устарела. Зарегистрируйтесь ещё раз.")
            return redirect("accounts:login")
        user.is_active = True
        user.save(update_fields=["is_active"])
        Profile.objects.filter(user=user).update(email_confirmed=True)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Почта подтверждена, аккаунт активирован. Поделитесь первой идеей!")
        return redirect("feedback:home")


class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/email/password_reset.txt"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy("accounts:password_reset_done")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy("accounts:password_reset_complete")


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"
