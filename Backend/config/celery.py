"""Celery for audit runs and scheduled monitoring. Without REDIS_URL, tasks run inline in the web process."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("audit_copilot")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
