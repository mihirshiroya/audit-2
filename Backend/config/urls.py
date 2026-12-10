from django.conf import settings
from django.db import connection
from django.db.utils import DatabaseError
from django.http import JsonResponse
from django.urls import include, path
from django.utils import timezone
from django.views.decorators.http import require_GET
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from .api import csrf_token


@require_GET
def index(request):
    return JsonResponse({"success": True, "message": "Audit Copilot API"})


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SHOW server_encoding")
            encoding = cursor.fetchone()[0]
    except DatabaseError:
        return JsonResponse({"success": False, "message": "Database unavailable"}, status=503)
    if encoding.upper() not in {"UTF8", "UTF-8"}:
        return JsonResponse(
            {"success": False, "message": f"Database uses {encoding} encoding; UTF8 is required"}, status=503
        )
    return JsonResponse(
        {"success": True, "message": "Server is running", "databaseEncoding": encoding, "timestamp": timezone.now()}
    )


urlpatterns = [
    path("", index),
    path("health", health),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/auth/csrf", csrf_token),
    path("api/auth/", include("accounts.auth_urls")),
    path("api/auth/", include("accounts.google_urls")),
    path("api/v1/", include("config.api_v1")),
    path("", include("accounts.user_urls")),
]

if settings.DEBUG:
    urlpatterns.append(path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"))
