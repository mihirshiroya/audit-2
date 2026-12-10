import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_flag(name, default=False):
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [value.strip() for value in os.getenv(name, default).split(",") if value.strip()]


DEBUG = env_flag("DJANGO_DEBUG", True)
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DJANGO_DEBUG is false.")
    SECRET_KEY = "django-insecure-local-audit-copilot-development-only"

CLIENT_URL = os.getenv("CLIENT_URL", "http://localhost:3000").rstrip("/")
SERVER_URL = os.getenv("SERVER_URL", "http://localhost:5000").rstrip("/")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
CORS_ALLOWED_ORIGINS = list(dict.fromkeys([CLIENT_URL, *env_list("CORS_ALLOWED_ORIGINS")]))
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS
CSRF_FAILURE_VIEW = "config.api.csrf_failure"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "common",
    "accounts",
    "organizations",
    "audits",
    "datasets",
    "ledger",
    "detection",
    "policies",
    "ai",
    "reports",
    "cases",
    "controls",
    "remediation",
    "ml",
    "monitoring",
    "assistant",
]
# Only used to render report documents; no context processors are needed.
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True, "OPTIONS": {}}]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "config.api.BrowserCsrfMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
APPEND_SLASH = False
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ImproperlyConfigured(
        "Set DATABASE_URL to a PostgreSQL database, e.g. "
        "postgresql://audit:local-audit-copilot@localhost:5432/audit_copilot"
    )
DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL, conn_max_age=int(os.getenv("DB_CONN_MAX_AGE", "60")), conn_health_checks=True
    )
}
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("DATABASE_URL must point to PostgreSQL.")
DATABASES["default"].setdefault("OPTIONS", {})["client_encoding"] = "UTF8"
# template0 lets the test database be UTF8 even when the server's template1 was created with another encoding.
DATABASES["default"]["TEST"] = {"CHARSET": "UTF8", "TEMPLATE": "template0"}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "accounts.hashers.LegacyBCryptPasswordHasher",
]
USE_TZ = True
TIME_ZONE = "UTC"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["accounts.authentication.CookieJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "config.api.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "common.pagination.StandardPagination",
    "PAGE_SIZE": 25,
    "NUM_PROXIES": 0,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Audit Copilot API",
    "DESCRIPTION": "Auth and user endpoints under /api/auth and /api/users; audit endpoints under /api/v1.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": [
        "rest_framework.permissions.AllowAny" if DEBUG else "rest_framework.permissions.IsAuthenticated"
    ],
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api(/v1)?",
    "ENUM_NAME_OVERRIDES": {"EngagementStatusEnum": "audits.models.AuditEngagement.Status"},
}

# Uploaded datasets live outside any served directory and are only read by the validation service.
PRIVATE_UPLOAD_ROOT = Path(os.getenv("PRIVATE_UPLOAD_ROOT", BASE_DIR / "var" / "uploads"))
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_621_440
FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_SECONDS = int(os.getenv("GEMINI_TIMEOUT_SECONDS", "30"))
GEMINI_MAX_REQUESTS_PER_RUN = int(os.getenv("GEMINI_MAX_REQUESTS_PER_RUN", "50"))

# Policy retrieval (RAG v2). Models run locally through fastembed and are downloaded once into MODEL_CACHE_DIR.
POLICY_EMBEDDINGS = os.getenv("POLICY_EMBEDDINGS", "fastembed")  # fastembed | hashing | off
POLICY_EMBEDDING_MODEL = os.getenv("POLICY_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
POLICY_RERANKER = os.getenv("POLICY_RERANKER", "fastembed")  # fastembed | off
POLICY_RERANKER_MODEL = os.getenv("POLICY_RERANKER_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
MODEL_CACHE_DIR = Path(os.getenv("MODEL_CACHE_DIR", BASE_DIR / "var" / "models"))

# Background work (PRD §FR8). With REDIS_URL set, runs and scheduled checks go to a Celery worker; without it every
# task runs inline, so the app works with only PostgreSQL. The polling API is the same either way.
REDIS_URL = os.getenv("REDIS_URL", "")
CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TASK_ALWAYS_EAGER = not REDIS_URL
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_SOFT_TIME_LIMIT = 600
CELERY_TASK_TIME_LIMIT = 660
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_BEAT_SCHEDULE = {
    "daily-detection": {
        "task": "monitoring.tasks.run_scheduled_check",
        "schedule": crontab(hour=6, minute=0),
        "args": ("daily_detection",),
    },
    "daily-remediation": {
        "task": "monitoring.tasks.run_scheduled_check",
        "schedule": crontab(hour=6, minute=15),
        "args": ("daily_remediation",),
    },
    "weekly-vendor-risk": {
        "task": "monitoring.tasks.run_scheduled_check",
        "schedule": crontab(hour=7, minute=0, day_of_week="mon"),
        "args": ("weekly_vendor_risk",),
    },
    "weekly-drift": {
        "task": "monitoring.tasks.run_scheduled_check",
        "schedule": crontab(hour=7, minute=15, day_of_week="mon"),
        "args": ("weekly_drift",),
    },
    "monthly-risk-summary": {
        "task": "monitoring.tasks.run_scheduled_check",
        "schedule": crontab(hour=8, minute=0, day_of_month="1"),
        "args": ("monthly_risk_summary",),
    },
}

# Sign-in, registration and reset attempts per client IP. The full Playwright suite signs in more often than this.
AUTH_THROTTLE_RATE = os.getenv("AUTH_THROTTLE_RATE", "10/min")

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.getenv("ACCESS_TOKEN_MINUTES", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.getenv("REFRESH_TOKEN_DAYS", "7"))),
    "SIGNING_KEY": os.getenv("JWT_SIGNING_KEY") or SECRET_KEY,
}
AUTH_COOKIE_SECURE = env_flag("AUTH_COOKIE_SECURE", not DEBUG)
AUTH_COOKIE_SAMESITE = os.getenv("AUTH_COOKIE_SAMESITE", "Lax")
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = AUTH_COOKIE_SECURE
CSRF_COOKIE_SAMESITE = SESSION_COOKIE_SAMESITE = AUTH_COOKIE_SAMESITE
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin-allow-popups"

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_CALLBACK_URL = os.getenv("GOOGLE_CALLBACK_URL", f"{SERVER_URL}/api/auth/google/callback")

EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_PASS", "")
EMAIL_USE_TLS = env_flag("EMAIL_USE_TLS", EMAIL_PORT != 465)
EMAIL_USE_SSL = env_flag("EMAIL_USE_SSL", EMAIL_PORT == 465)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.getenv("EMAIL_FROM", "Audit Copilot <noreply@audit-copilot.local>")
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend"
)
