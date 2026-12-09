from collections.abc import Mapping
from datetime import timedelta
from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from common.schema import documented
from config.api import AuthenticationAttemptThrottle

from .auth_mail import (
    new_verification_token,
    prepare_email_change,
    send_password_reset_email,
    send_verification_email,
    token_digest,
    valid_verification_token,
)
from .auth_serializers import (
    ChangePasswordSerializer,
    EmailSerializer,
    LoginSerializer,
    ProfileSerializer,
    RegistrationSerializer,
    ResetPasswordSerializer,
    TokenSerializer,
)
from .email_addresses import normalize_legacy_email
from .responses import failure, success, user_payload
from .sessions import (
    InvalidSession,
    active_session_count,
    clear_session_cookies,
    refresh_session,
    revoke_all_sessions,
    revoke_session,
    start_session,
)

User = get_user_model()
RESET_CONFIRMATION = "If an account with that email exists, a password reset link has been sent"


def validation_failure(serializer):
    errors = []
    for field, messages in serializer.errors.items():
        if isinstance(messages, list):
            errors.extend({"field": field, "message": str(message)} for message in messages)
        else:
            errors.append({"field": field, "message": str(messages)})
    return failure("Validation failed", errors=errors)


def read_refresh_token(request):
    token = request.COOKIES.get("refreshToken")
    if not token and isinstance(request.data, Mapping):
        token = request.data.get("refreshToken")
    return token if isinstance(token, str) and 0 < len(token) <= 4096 else None


def account_for_login_email(email):
    users = User.objects.select_for_update()
    user = users.filter(email__iexact=email).first()
    if user is not None:
        return user

    legacy_email = normalize_legacy_email(email)
    if legacy_email and legacy_email != email:
        return users.filter(email__iexact=legacy_email).first()
    return None


@documented("Register a local account", tags=["auth"], request=RegistrationSerializer)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([AuthenticationAttemptThrottle])
def register(request):
    serializer = RegistrationSerializer(data=request.data)
    if not serializer.is_valid():
        return validation_failure(serializer)

    fields = serializer.validated_data
    email = fields["email"]
    if User.objects.filter(email__iexact=email).exists():
        return failure("User already exists with this email")

    user = User(email=email, first_name=fields["firstName"], last_name=fields["lastName"])
    user.set_password(fields["password"])
    verification_token = new_verification_token(user)
    try:
        with transaction.atomic():
            user.save()
            response = success(
                "User registered successfully. Please check your email for verification.",
                data={"user": user_payload(user)},
                status=201,
            )
            response.data["data"]["tokens"] = start_session(response, user)
    except IntegrityError:
        if User.objects.filter(email__iexact=email).exists():
            return failure("User already exists with this email")
        raise

    if not send_verification_email(user, verification_token):
        response.data["message"] = "User registered successfully. Request a new verification email."
    return response


@documented("Sign in with email and password", tags=["auth"], request=LoginSerializer)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([AuthenticationAttemptThrottle])
def login(request):
    serializer = LoginSerializer(data=request.data)
    if not serializer.is_valid():
        return validation_failure(serializer)

    fields = serializer.validated_data
    with transaction.atomic():
        user = account_for_login_email(fields["email"])
        if user is None:
            make_password(fields["password"])
            return failure("Invalid credentials")
        if not user.is_active:
            return failure("Account is deactivated")
        if user.provider == User.Provider.GOOGLE and not user.has_usable_password():
            return failure("Please sign in with Google")
        if not user.check_password(fields["password"]):
            return failure("Invalid credentials")

        user.last_login = timezone.now()
        user.save(update_fields=["last_login", "updated_at"])
        response = success("Login successful", data={"user": user_payload(user)})
        response.data["data"]["tokens"] = start_session(response, user)
    return response


@documented("Rotate the refresh token", tags=["auth"])
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def refresh(request):
    token = read_refresh_token(request)
    if not token:
        return failure("Refresh token not found", status=404)

    response = success("Token refreshed successfully", data={})
    try:
        response.data["data"]["tokens"] = refresh_session(response, token)
    except InvalidSession:
        return failure("Invalid or expired refresh token", status=401)
    return response


@documented("Sign out of the current session", tags=["auth"])
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def logout(request):
    token = read_refresh_token(request)
    if token:
        revoke_session(token)
    response = success("Logout successful")
    clear_session_cookies(response)
    return response


@documented("Sign out of every session", tags=["auth"])
@api_view(["POST"])
def logout_all(request):
    revoke_all_sessions(request.user)
    response = success("Logged out from all devices")
    clear_session_cookies(response)
    return response


@documented("Confirm an email address", tags=["auth"], request=TokenSerializer)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def verify_email(request):
    serializer = TokenSerializer(data=request.data)
    if not serializer.is_valid():
        return validation_failure(serializer)

    token = serializer.validated_data["token"]
    if not valid_verification_token(token):
        return failure("Invalid or expired verification token")

    with transaction.atomic():
        user = (
            User.objects.select_for_update()
            .filter(email_verification_token=token_digest(token), is_active=True)
            .first()
        )
        if not user:
            return failure("Invalid or expired verification token")
        if user.is_email_verified:
            return success("Email is already verified", data={"user": user_payload(user)})

        user.is_email_verified = True
        user.email_verified_at = timezone.now()
        user.save(update_fields=["is_email_verified", "email_verified_at", "updated_at"])
    return success("Email verified successfully", data={"user": user_payload(user)})


@documented("Resend the verification email", tags=["auth"])
@api_view(["POST"])
@throttle_classes([AuthenticationAttemptThrottle])
def resend_verification(request):
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if user.is_email_verified:
            return failure("Email is already verified")
        verification_token = new_verification_token(user)
        user.save(update_fields=["email_verification_token", "updated_at"])

    if not send_verification_email(user, verification_token):
        return failure("Failed to send verification email", status=503)
    return success("Verification email sent successfully")


@documented("Request a password reset link", tags=["auth"], request=EmailSerializer)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([AuthenticationAttemptThrottle])
def forgot_password(request):
    serializer = EmailSerializer(data=request.data)
    if not serializer.is_valid():
        return validation_failure(serializer)

    with transaction.atomic():
        user = account_for_login_email(serializer.validated_data["email"])
        if not user or not user.is_active or not user.has_usable_password():
            return success(RESET_CONFIRMATION)

        token = token_urlsafe(32)
        user.password_reset_token = token_digest(token)
        user.password_reset_expires = timezone.now() + timedelta(minutes=10)
        user.save(update_fields=["password_reset_token", "password_reset_expires", "updated_at"])

    send_password_reset_email(user, token)
    return success(RESET_CONFIRMATION)


@documented("Reset the password with a token", tags=["auth"], request=ResetPasswordSerializer)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([AuthenticationAttemptThrottle])
def reset_password(request):
    serializer = ResetPasswordSerializer(data=request.data)
    if not serializer.is_valid():
        return validation_failure(serializer)

    fields = serializer.validated_data
    with transaction.atomic():
        user = (
            User.objects.select_for_update()
            .filter(
                password_reset_token=token_digest(fields["token"]),
                password_reset_expires__gt=timezone.now(),
                is_active=True,
            )
            .first()
        )
        if not user:
            return failure("Invalid or expired reset token")

        set_new_password(user, fields["password"])
        revoke_all_sessions(user)
    return success("Password reset successful")


def set_new_password(user, password):
    user.set_password(password)
    user.password_reset_token = None
    user.password_reset_expires = None
    user.save(update_fields=["password", "password_reset_token", "password_reset_expires", "updated_at"])


@documented("Change the current password", tags=["auth"], request=ChangePasswordSerializer)
@api_view(["POST"])
@throttle_classes([AuthenticationAttemptThrottle])
def change_password(request):
    serializer = ChangePasswordSerializer(data=request.data)
    if not serializer.is_valid():
        return validation_failure(serializer)

    fields = serializer.validated_data
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if not user.check_password(fields["currentPassword"]):
            return failure("Current password is incorrect")

        set_new_password(user, fields["newPassword"])
        revoke_all_sessions(user, except_token=request.COOKIES.get("refreshToken"))
    return success("Password changed successfully")


@documented("Read or update the current profile", tags=["auth"], request=ProfileSerializer)
@api_view(["GET", "PUT"])
def profile(request):
    if request.method == "PUT":
        return update_profile(request)

    return Response(
        {
            "success": True,
            "data": {
                "user": user_payload(request.user),
                "activeDevices": active_session_count(request.user),
            },
        }
    )


def update_profile(request):
    serializer = ProfileSerializer(data=request.data, partial=True)
    if not serializer.is_valid():
        return validation_failure(serializer)

    fields = serializer.validated_data
    changes = {
        model_name: fields[public_name]
        for public_name, model_name in (("firstName", "first_name"), ("lastName", "last_name"))
        if public_name in fields
    }
    email = fields.get("email")
    email_in_use = None
    verification_token = None
    try:
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if email and email != user.email.lower():
                email_in_use = User.objects.filter(email__iexact=email).exclude(pk=user.pk)
                if email_in_use.exists():
                    return failure("Email already in use")
                verification_token, verification_changes = prepare_email_change(user)
                changes.update(verification_changes, email=email)

            for field, value in changes.items():
                setattr(user, field, value)
            if changes:
                user.save(update_fields=[*changes, "updated_at"])
    except IntegrityError:
        if email_in_use is not None and email_in_use.exists():
            return failure("Email already in use")
        raise

    message = "Profile updated successfully"
    if verification_token and send_verification_email(user, verification_token):
        message = "Profile updated successfully. Please verify your new email address."
    elif verification_token:
        message = "Profile updated successfully. Request a new verification email."
    return success(message, data={"user": user_payload(user)})
