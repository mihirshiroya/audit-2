import base64
import hashlib
import secrets
from collections.abc import Mapping
from functools import partial
from time import time
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import HttpResponseRedirect
from django.utils import timezone
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny

from common.schema import GoogleCredential, documented
from config.api import AuthenticationAttemptThrottle

from .authentication import CookieJWTAuthentication
from .email_addresses import GMAIL_DOMAINS, normalize_legacy_email
from .models import User
from .responses import failure, success, user_payload
from .sessions import start_session

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FLOW_SESSION_KEY = "google_oauth_flow"
FLOW_MAX_AGE = 600
HTTP_TIMEOUT = 10


class GoogleSignInError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _popup_redirect(flow_id, error=None):
    query = {"flow": flow_id} if flow_id else {}
    if error:
        query["error"] = error
    url = f"{settings.CLIENT_URL.rstrip('/')}/auth/success"
    if query:
        url = f"{url}?{urlencode(query)}"
    response = HttpResponseRedirect(url)
    response["Cache-Control"] = "no-store"
    return response


def _start_oauth(request, user=None):
    flow_id = request.query_params.get("flow", "")
    if len(flow_id) > 64 or not all(c.isascii() and (c.isalnum() or c == "-") for c in flow_id):
        flow_id = ""
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        return _popup_redirect(flow_id, "Google sign-in is not configured.")

    verifier = secrets.token_urlsafe(48)
    flow = {
        "state": secrets.token_urlsafe(32),
        "nonce": secrets.token_urlsafe(32),
        "verifier": verifier,
        "started": time(),
        "link_user_id": str(user.pk) if user else None,
        "flow_id": flow_id,
    }
    request.session[FLOW_SESSION_KEY] = flow
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_CALLBACK_URL,
            "response_type": "code",
            "scope": "openid email profile",
            "state": flow["state"],
            "nonce": flow["nonce"],
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return HttpResponseRedirect(f"{AUTHORIZATION_URL}?{query}")


def _verify_google_token(credential, *, nonce=None):
    if not settings.GOOGLE_CLIENT_ID:
        raise GoogleSignInError("Google sign-in is not configured.", 503)
    if not isinstance(credential, str) or not credential or len(credential) > 16384:
        raise GoogleSignInError("Google authentication data is required")

    try:
        with requests.Session() as session:
            verify_request = partial(GoogleRequest(session=session), timeout=HTTP_TIMEOUT)
            claims = id_token.verify_oauth2_token(
                credential,
                verify_request,
                settings.GOOGLE_CLIENT_ID,
            )
        token_nonce = claims.get("nonce", "")
        if nonce is not None and (
            not isinstance(token_nonce, str) or not secrets.compare_digest(token_nonce.encode(), nonce.encode())
        ):
            raise ValueError("Missing or incorrect OAuth nonce")
        validate_email(claims["email"])
        subject = claims.get("sub")
        if (
            claims.get("email_verified") is not True
            or not isinstance(subject, str)
            or not subject
            or len(subject) > User._meta.get_field("google_id").max_length
            or len(claims["email"]) > User._meta.get_field("email").max_length
        ):
            raise ValueError("Verified Google identity required")
    except (requests.RequestException, TransportError) as exc:
        raise GoogleSignInError("Google authentication is temporarily unavailable", 503) from exc
    except (GoogleAuthError, KeyError, TypeError, ValidationError, ValueError) as exc:
        raise GoogleSignInError("Google authentication failed") from exc

    return claims


def _posted_credential(request):
    data = request.data
    return (data.get("googleToken") or data.get("credential")) if isinstance(data, Mapping) else None


def _exchange_code(code, flow):
    try:
        response = requests.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_CALLBACK_URL,
                "grant_type": "authorization_code",
                "code_verifier": flow["verifier"],
            },
            timeout=HTTP_TIMEOUT,
        )
        response.raise_for_status()
        credential = response.json()["id_token"]
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        raise GoogleSignInError("Google authentication failed") from exc
    return _verify_google_token(credential, nonce=flow["nonce"])


def _google_is_email_authority(claims):
    return claims["email"].lower().rpartition("@")[2] in GMAIL_DOMAINS or bool(claims.get("hd"))


def _matches_email(account_email, google_email):
    if account_email.lower() == google_email.lower():
        return True
    account_domain = account_email.lower().rpartition("@")[2]
    google_domain = google_email.lower().rpartition("@")[2]
    return (
        account_domain in GMAIL_DOMAINS
        and google_domain in GMAIL_DOMAINS
        and (normalize_legacy_email(google_email) == account_email.lower())
    )


def _mark_email_verified(user, claims):
    if _matches_email(user.email, claims["email"]) and _google_is_email_authority(claims):
        user.is_email_verified = True
        user.email_verified_at = user.email_verified_at or timezone.now()
        user.email_verification_token = None


@transaction.atomic
def _sign_in(claims):
    now = timezone.now()
    email = claims["email"].lower()
    google_id = claims["sub"]
    picture = claims.get("picture", "") or ""
    max_avatar_length = User._meta.get_field("avatar").max_length
    avatar = (
        picture
        if picture.startswith("https://") and (max_avatar_length is None or len(picture) <= max_avatar_length)
        else None
    )
    user = User.objects.select_for_update().filter(google_id=google_id).first()

    if user is None:
        user = User.objects.select_for_update().filter(email__iexact=email).first()
        if user is None:
            verified = _google_is_email_authority(claims)
            return User.objects.create_user(
                email=email,
                google_id=google_id,
                first_name=claims.get("given_name", "")[: User._meta.get_field("first_name").max_length],
                last_name=claims.get("family_name", "")[: User._meta.get_field("last_name").max_length],
                provider=User.Provider.GOOGLE,
                is_email_verified=verified,
                email_verified_at=now if verified else None,
                avatar=avatar,
                last_login=now,
            ), True
        if user.google_id or not user.is_email_verified or not _google_is_email_authority(claims):
            raise GoogleSignInError("Sign in to your existing account and connect Google from Profile.")
        user.google_id = google_id

    if not user.is_active:
        raise GoogleSignInError("Account is deactivated")
    if user.legacy_google_link and not _matches_email(user.email, email):
        raise GoogleSignInError("Sign in to your existing account and connect Google from Profile.")

    user.legacy_google_link = False
    user.last_login = now
    if avatar:
        user.avatar = avatar
    _mark_email_verified(user, claims)
    user.save(
        update_fields=[
            "google_id",
            "legacy_google_link",
            "last_login",
            "avatar",
            "is_email_verified",
            "email_verified_at",
            "email_verification_token",
            "updated_at",
        ]
    )
    return user, False


@transaction.atomic
def _link_account(user_id, claims):
    user = User.objects.select_for_update().get(pk=user_id, is_active=True)
    google_id = claims["sub"]
    if user.google_id and user.google_id != google_id and not user.legacy_google_link:
        raise GoogleSignInError("Disconnect your current Google account first.")
    if User.objects.filter(google_id=google_id).exclude(pk=user.pk).exists():
        raise GoogleSignInError("This Google account is already linked to another account")
    user.google_id = google_id
    user.legacy_google_link = False
    _mark_email_verified(user, claims)
    user.save(
        update_fields=[
            "google_id",
            "legacy_google_link",
            "is_email_verified",
            "email_verified_at",
            "email_verification_token",
            "updated_at",
        ]
    )
    return user


@documented("Start the Google OAuth popup flow", tags=["google"])
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def google_start(request):
    return _start_oauth(request)


@documented("Google OAuth callback", tags=["google"])
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def google_callback(request):
    flow = request.session.pop(FLOW_SESSION_KEY, None)
    flow_id = flow.get("flow_id") if flow else None
    state = request.query_params.get("state", "")
    code = request.query_params.get("code")
    try:
        if (
            not flow
            or not code
            or request.query_params.get("error")
            or time() - flow["started"] > FLOW_MAX_AGE
            or not secrets.compare_digest(flow["state"].encode(), state.encode())
        ):
            raise GoogleSignInError("Google sign-in was cancelled or expired.")

        if flow["link_user_id"]:
            try:
                authenticated = CookieJWTAuthentication().authenticate(request)
            except AuthenticationFailed:
                authenticated = None
            if not authenticated or str(authenticated[0].pk) != flow["link_user_id"]:
                raise GoogleSignInError("Sign in again to connect your Google account.")
            _link_account(authenticated[0].pk, _exchange_code(code, flow))
            return _popup_redirect(flow_id)

        user, _ = _sign_in(_exchange_code(code, flow))
        response = _popup_redirect(flow_id)
        start_session(response, user)
        return response
    except GoogleSignInError as exc:
        return _popup_redirect(flow_id, str(exc))
    except (IntegrityError, User.DoesNotExist):
        return _popup_redirect(flow_id, "Google authentication failed")


@documented("Sign in with a Google ID token", tags=["google"], request=GoogleCredential)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([AuthenticationAttemptThrottle])
def google_register_login(request):
    try:
        claims = _verify_google_token(_posted_credential(request))
        user, created = _sign_in(claims)
    except GoogleSignInError as exc:
        return failure(str(exc), status=exc.status)
    except IntegrityError:
        return failure("Google authentication failed. Please try again.", status=409)

    response = success(
        "User registered successfully with Google" if created else "Login successful",
        data={"user": user_payload(user), "isNewUser": created},
        status=201 if created else 200,
    )
    response.data["data"]["tokens"] = start_session(response, user)
    return response


@documented("Link a Google account", tags=["google"], request=GoogleCredential)
@api_view(["GET", "POST"])
def google_link(request):
    if request.method == "GET":
        return _start_oauth(request, request.user)

    try:
        claims = _verify_google_token(_posted_credential(request))
        user = _link_account(request.user.pk, claims)
    except GoogleSignInError as exc:
        return failure(str(exc), status=exc.status)
    except (IntegrityError, User.DoesNotExist):
        return failure("Failed to link Google account", status=409)

    return success("Google account linked successfully", data={"user": user_payload(user)})


@documented("Unlink the Google account", tags=["google"])
@api_view(["DELETE"])
@transaction.atomic
def google_unlink(request):
    user = User.objects.select_for_update().get(pk=request.user.pk)
    if not user.has_usable_password():
        return failure("Cannot unlink Google account. Please set a password first to maintain account access.")

    user.google_id = None
    user.legacy_google_link = False
    user.provider = User.Provider.LOCAL
    user.save(update_fields=["google_id", "legacy_google_link", "provider", "updated_at"])
    return success("Google account unlinked successfully", data={"user": user_payload(user)})


@documented("Google link status", tags=["google"])
@api_view(["GET"])
def google_status(request):
    user = request.user
    return success(
        "Google account status",
        data={
            "isLinked": bool(user.google_id),
            "provider": user.provider,
            "hasPassword": user.has_usable_password(),
            "canUnlink": user.has_usable_password(),
        },
    )
