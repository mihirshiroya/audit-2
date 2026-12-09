from io import StringIO

import pytest
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_openapi_schema_lists_auth_users_and_v1_routes():
    response = APIClient().get("/api/schema/", HTTP_ACCEPT="application/vnd.oai.openapi+json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    for expected in [
        "/api/auth/login",
        "/api/auth/refresh-token",
        "/api/auth/google/status",
        "/api/users",
        "/api/v1/me/capabilities",
        "/api/v1/organization",
        "/api/v1/audits",
        "/api/v1/audits/{engagement_id}",
        "/api/v1/audits/{engagement_id}/transition",
        "/api/v1/audit-logs",
    ]:
        assert expected in paths, expected


@override_settings(GEMINI_API_KEY="")
def test_gemini_smoke_reports_ai_disabled_without_key():
    out = StringIO()
    call_command("gemini_smoke", stdout=out)
    assert "AI disabled" in out.getvalue()
