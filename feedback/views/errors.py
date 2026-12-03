from django.shortcuts import render


def _render_error(request, template, status, **context):
    return render(request, template, context, status=status)


def permission_denied(request, exception=None):
    message = str(exception) if exception else ""
    return _render_error(request, "403.html", 403, message=message)


def page_not_found(request, exception=None):
    return _render_error(request, "404.html", 404)


def server_error(request):
    # Не используем контекстные процессоры: при ошибке 500 им нельзя доверять.
    from django.http import HttpResponseServerError
    from django.template import loader

    return HttpResponseServerError(loader.get_template("500.html").render())
