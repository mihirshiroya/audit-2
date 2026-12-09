from django.conf import settings
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware, get_token
from django.views.decorators.http import require_GET
from rest_framework.exceptions import ValidationError
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import exception_handler


def _csrf_subject(request):
    """Mark API views for CSRF checks even though DRF exempts its views by default."""


class BrowserCsrfMiddleware(CsrfViewMiddleware):
    def process_view(self, request, callback, callback_args, callback_kwargs):
        if request.path_info.startswith("/api/"):
            authorization = request.headers.get("Authorization", "")
            if authorization.lower().startswith("bearer ") and not (
                "accessToken" in request.COOKIES or "refreshToken" in request.COOKIES
            ):
                return None
            callback = _csrf_subject
        return super().process_view(request, callback, callback_args, callback_kwargs)


def csrf_failure(request, reason=""):
    return JsonResponse({"success": False, "message": "CSRF verification failed"}, status=403)


@require_GET
def csrf_token(request):
    response = JsonResponse({"success": True, "data": {"csrfToken": get_token(request)}})
    response["Cache-Control"] = "no-store"
    return response


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError) and isinstance(response.data, dict):
        response.data = {
            "success": False,
            "message": "Validation failed",
            "errors": [
                {"field": field, "message": str(message)}
                for field, messages in response.data.items()
                for message in (messages if isinstance(messages, list) else [messages])
            ],
        }
    elif isinstance(response.data, dict) and "detail" in response.data:
        response.data = {"success": False, "message": str(response.data["detail"])}
    return response


class AuthenticationAttemptThrottle(SimpleRateThrottle):
    scope = "authentication"

    def get_rate(self):
        return settings.AUTH_THROTTLE_RATE

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
