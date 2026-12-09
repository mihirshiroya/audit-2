from uuid import UUID

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .sessions import active_sessions


class CookieJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        header = self.get_header(request)
        token = self.get_raw_token(header) if header is not None else None
        token = token or request.COOKIES.get("accessToken")
        if token is None:
            return None

        validated = self.get_validated_token(token)
        user = self.get_user(validated)
        try:
            session_id = UUID(validated["sid"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AuthenticationFailed("Session expired. Sign in again.") from exc
        if not active_sessions(user).filter(pk=session_id).exists():
            raise AuthenticationFailed("Session expired. Sign in again.")
        return user, validated
