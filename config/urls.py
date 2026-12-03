from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("api/", include("api.urls")),
    path("", include("feedback.urls")),
]

handler403 = "feedback.views.errors.permission_denied"
handler404 = "feedback.views.errors.page_not_found"
handler500 = "feedback.views.errors.server_error"

admin.site.site_header = "Отклик — администрирование"
admin.site.site_title = "Отклик"
admin.site.index_title = "Предложения, модерация и категории"
