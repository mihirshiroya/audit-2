from datetime import UTC, datetime
from hashlib import sha256
from secrets import compare_digest
from uuid import UUID, uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .models import RefreshSession, User


class InvalidSession(Exception):
    pass


def _hash(token):
    return sha256(token.encode("utf-8")).hexdigest()


def _refresh_identity(token):
    try:
        refresh = RefreshToken(token)
        return refresh["user_id"], UUID(refresh["sid"])
    except (TokenError, KeyError, ValueError, TypeError) as exc:
        raise InvalidSession from exc


def _token_pair(user, session_id):
    refresh = RefreshToken.for_user(user)
    refresh["sid"] = str(session_id)
    return {
        "accessToken": str(refresh.access_token),
        "refreshToken": str(refresh),
    }, datetime.fromtimestamp(refresh["exp"], tz=UTC)


def _set_session_cookies(response, tokens):
    for cookie, lifetime in (
        ("accessToken", "ACCESS_TOKEN_LIFETIME"),
        ("refreshToken", "REFRESH_TOKEN_LIFETIME"),
    ):
        response.set_cookie(
            cookie,
            tokens[cookie],
            max_age=int(settings.SIMPLE_JWT[lifetime].total_seconds()),
            httponly=True,
            secure=settings.AUTH_COOKIE_SECURE,
            samesite=settings.AUTH_COOKIE_SAMESITE,
        )
    response["Cache-Control"] = "no-store"


def clear_session_cookies(response):
    for cookie in ("accessToken", "refreshToken"):
        response.delete_cookie(cookie, samesite=settings.AUTH_COOKIE_SAMESITE)
    response["Cache-Control"] = "no-store"


def active_sessions(user):
    return RefreshSession.objects.filter(user=user, expires_at__gt=timezone.now(), revoked_at__isnull=True)


def active_session_count(user):
    return active_sessions(user).count()


def start_session(response, user):
    session_id = uuid4()
    tokens, expires_at = _token_pair(user, session_id)
    RefreshSession.objects.create(
        id=session_id,
        user=user,
        token_hash=_hash(tokens["refreshToken"]),
        expires_at=expires_at,
    )
    _set_session_cookies(response, tokens)
    return tokens


def refresh_session(response, token):
    user_id, session_id = _refresh_identity(token)
    with transaction.atomic():
        # Account operations also lock the user before updating its sessions.
        user = User.objects.select_for_update().filter(pk=user_id, is_active=True).first()
        if user is None:
            raise InvalidSession
        session = active_sessions(user).select_for_update().filter(pk=session_id).first()
        if session is None or not compare_digest(session.token_hash, _hash(token)):
            raise InvalidSession
        tokens, expires_at = _token_pair(user, session_id)
        session.token_hash = _hash(tokens["refreshToken"])
        session.expires_at = expires_at
        session.rotated_at = timezone.now()
        session.save(update_fields=["token_hash", "expires_at", "rotated_at"])
    _set_session_cookies(response, tokens)
    return tokens


def revoke_session(token):
    try:
        user_id, session_id = _refresh_identity(token)
    except InvalidSession:
        return False
    return bool(
        RefreshSession.objects.filter(
            pk=session_id,
            user_id=user_id,
            token_hash=_hash(token),
            revoked_at__isnull=True,
        ).update(revoked_at=timezone.now())
    )


def revoke_all_sessions(user, except_token=None):
    sessions = active_sessions(user)
    if except_token:
        try:
            user_id, session_id = _refresh_identity(except_token)
        except InvalidSession:
            pass
        else:
            if user_id == user.pk and sessions.filter(pk=session_id, token_hash=_hash(except_token)).exists():
                sessions = sessions.exclude(pk=session_id)
    return sessions.update(revoked_at=timezone.now())


def revoke_session_id(user, session_id):
    return bool(active_sessions(user).filter(pk=session_id).update(revoked_at=timezone.now()))


def current_session(request):
    try:
        return UUID(request.auth["sid"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
