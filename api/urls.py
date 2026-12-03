from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import views

app_name = "api"

router = DefaultRouter()
router.register("categories", views.CategoryViewSet, basename="category")
router.register("suggestions", views.SuggestionViewSet, basename="suggestion")

urlpatterns = [
    path("docs/", views.ApiDocsView.as_view(), name="docs"),
    path("auth/token/", obtain_auth_token, name="token"),
    path("me/", views.MeView.as_view(), name="me"),
    path("stats/", views.StatsView.as_view(), name="stats"),
    path("", include(router.urls)),
]
