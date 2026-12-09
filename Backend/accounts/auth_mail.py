import hashlib
import logging
from datetime import timedelta
from secrets import token_urlsafe
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail

logger = logging.getLogger(__name__)
VERIFICATION_SALT = "audit-copilot.email-verification"
VERIFICATION_MAX_AGE = timedelta(days=1)


def token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_verification_token(user):
    token = signing.TimestampSigner(salt=VERIFICATION_SALT).sign(token_urlsafe(32))
    user.email_verification_token = token_digest(token)
    return token


def prepare_email_change(user):
    token = new_verification_token(user)
    return token, {
        "is_email_verified": False,
        "email_verified_at": None,
        "email_verification_token": user.email_verification_token,
        "password_reset_token": None,
        "password_reset_expires": None,
    }


def valid_verification_token(token):
    try:
        signing.TimestampSigner(salt=VERIFICATION_SALT).unsign(token, max_age=VERIFICATION_MAX_AGE)
    except signing.BadSignature:
        return False
    return True


def send_account_email(user, token, *, subject, page, instructions):
    query = urlencode({"token": token})
    url = f"{settings.CLIENT_URL.rstrip('/')}/{page}?{query}"
    name = user.first_name or "there"
    try:
        return bool(
            send_mail(
                subject,
                f"Hi {name},\n\n{instructions}\n\n{url}\n",
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
            )
        )
    except (OSError, ValueError) as error:
        logger.warning("Account email could not be delivered (%s)", type(error).__name__)
        return False


def send_verification_email(user, token):
    return send_account_email(
        user,
        token,
        subject="Verify your Audit Copilot email address",
        page="verify-email",
        instructions="Follow this link within 24 hours to verify your email address.",
    )


def send_password_reset_email(user, token):
    return send_account_email(
        user,
        token,
        subject="Reset your Audit Copilot password",
        page="reset-password",
        instructions="Follow this link within 10 minutes to reset your password.",
    )
