import pytest
from rest_framework.test import APIClient, APIRequestFactory

from accounts.models import User
from accounts.permissions import Capability, HasCapability, capabilities_for

C = Capability
R = User.Role

# Expected matrix from PRD §3. Every role × capability pair is asserted, including denials.
EXPECTED = {
    R.ADMIN: {C.MANAGE_USERS, C.UPLOAD_DATA, C.RUN_AUDIT, C.INVESTIGATE, C.VIEW_REPORTS},
    R.AUDITOR: {C.UPLOAD_DATA, C.RUN_AUDIT, C.INVESTIGATE, C.SUBMIT_FINDING, C.ASSIGN_REMEDIATION, C.VIEW_REPORTS},
    R.RISK_MANAGER: {C.RUN_AUDIT, C.INVESTIGATE, C.APPROVE_FINDING, C.ASSIGN_REMEDIATION, C.VIEW_REPORTS},
    R.BUSINESS_OWNER: {C.SUBMIT_EVIDENCE, C.VIEW_REPORTS},
    R.USER: set(),
    R.MODERATOR: set(),
}

MATRIX = [(role, capability, capability in granted) for role, granted in EXPECTED.items() for capability in C]


def test_matrix_covers_every_role():
    assert set(EXPECTED) == set(User.Role)


@pytest.mark.parametrize(("role", "capability", "allowed"), MATRIX, ids=lambda v: str(v))
def test_role_capability(role, capability, allowed):
    user = User(email=f"{role.lower()}@example.test", role=role, is_active=True)
    assert (capability in capabilities_for(user)) is allowed

    request = APIRequestFactory().get("/")
    request.user = user
    assert HasCapability(capability)().has_permission(request, None) is allowed


def test_inactive_and_anonymous_users_have_no_capabilities():
    from django.contrib.auth.models import AnonymousUser

    assert capabilities_for(User(role=R.ADMIN, is_active=False)) == frozenset()
    assert capabilities_for(AnonymousUser()) == frozenset()


def test_has_capability_requires_all_listed():
    request = APIRequestFactory().get("/")
    request.user = User(role=R.AUDITOR, is_active=True)
    assert HasCapability(C.UPLOAD_DATA, C.RUN_AUDIT)().has_permission(request, None)
    assert not HasCapability(C.UPLOAD_DATA, C.APPROVE_FINDING)().has_permission(request, None)


@pytest.mark.django_db
@pytest.mark.parametrize("role", list(EXPECTED))
def test_capabilities_endpoint(role):
    user = User.objects.create_user(f"{role.lower()}@example.test", "x", first_name="T", last_name="U", role=role)
    client = APIClient()
    client.force_authenticate(user)

    response = client.get("/api/v1/me/capabilities")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["role"] == role
    assert set(data["capabilities"]) == {c.value for c in EXPECTED[role]}
    assert data["reportsScoped"] is (role == R.BUSINESS_OWNER)


@pytest.mark.django_db
def test_capabilities_endpoint_requires_authentication():
    assert APIClient().get("/api/v1/me/capabilities").status_code == 401
