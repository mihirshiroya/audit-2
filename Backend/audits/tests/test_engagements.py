from datetime import date

import pytest
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from accounts.models import User
from audits.models import AuditEngagement, AuditEvent, ImmutableAuditEventError
from audits.services import LIFECYCLE, allowed_transitions
from organizations.models import Department, Membership, Organization

R = User.Role
S = AuditEngagement.Status
pytestmark = pytest.mark.django_db


def make_user(email, role, organization=None, **extra):
    user = User.objects.create_user(email, "x", first_name=role.label, last_name="Test", role=role, **extra)
    if organization:
        Membership.objects.create(user=user, organization=organization)
    return user


@pytest.fixture
def org():
    organization = Organization.objects.create(name="Apex", slug="apex")
    Department.objects.create(organization=organization, code="PROC", name="Procurement")
    Department.objects.create(organization=organization, code="FIN", name="Finance")
    return organization


@pytest.fixture
def other_org():
    organization = Organization.objects.create(name="Other", slug="other")
    Department.objects.create(organization=organization, code="PROC", name="Procurement")
    return organization


@pytest.fixture
def people(org):
    return {
        role: make_user(f"{role.lower()}@apex.test", role, org)
        for role in (R.ADMIN, R.AUDITOR, R.RISK_MANAGER, R.BUSINESS_OWNER)
    }


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def payload(org, **overrides):
    body = {
        "name": "FY26 P2P review",
        "departmentId": str(org.departments.get(code="PROC").pk),
        "process": "Procure-to-Pay",
        "periodStart": "2025-04-01",
        "periodEnd": "2026-03-31",
        "objectives": "Test duplicate payments and approval limits.",
        "auditorIds": [],
        "policyVersions": ["P2P Policy v3.2"],
    }
    body.update(overrides)
    return body


def create(user, org, **overrides):
    return client_for(user).post("/api/v1/audits", payload(org, **overrides), format="json")


def engagement_in(organization, **fields):
    return AuditEngagement.objects.create(
        organization=organization,
        name=fields.pop("name", "Seeded engagement"),
        department=organization.departments.first(),
        process="Procure-to-Pay",
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
        **fields,
    )


# Create, read and scope


@pytest.mark.parametrize("role", [R.ADMIN, R.AUDITOR, R.RISK_MANAGER])
def test_run_audit_roles_create_engagements_and_an_event(org, people, role):
    auditor = people[R.AUDITOR]
    response = create(people[role], org, auditorIds=[auditor.pk])

    assert response.status_code == 201, response.data
    data = response.data["data"]
    assert data["status"] == "planning"
    assert data["allowedTransitions"] == ["data_collection"]
    assert [person["id"] for person in data["auditors"]] == [auditor.pk]
    event = AuditEvent.objects.get(entity_id=data["id"])
    assert event.action == "engagement.created"
    assert event.actor_email == people[role].email
    assert event.before is None
    assert event.after["auditors"] == [auditor.email]


def test_business_owner_cannot_create_or_list(org, people):
    owner = client_for(people[R.BUSINESS_OWNER])
    assert owner.post("/api/v1/audits", payload(org), format="json").status_code == 403
    assert owner.get("/api/v1/audits").status_code == 403
    assert not AuditEvent.objects.exists()


def test_user_without_organization_is_denied(org):
    loner = make_user("loner@example.test", R.AUDITOR)
    response = client_for(loner).get("/api/v1/audits")
    assert response.status_code == 403
    assert response.data["message"] == "Your account is not assigned to an organization"


def test_unauthenticated_requests_are_rejected():
    assert APIClient().get("/api/v1/audits").status_code == 401


def test_list_and_detail_are_scoped_to_the_organization(org, other_org, people):
    mine = engagement_in(org, name="Mine")
    theirs = engagement_in(other_org, name="Theirs")
    client = client_for(people[R.AUDITOR])

    listing = client.get("/api/v1/audits")
    assert [row["name"] for row in listing.data["data"]] == ["Mine"]
    assert listing.data["pagination"]["total"] == 1
    assert client.get(f"/api/v1/audits/{mine.pk}").status_code == 200
    assert client.get(f"/api/v1/audits/{theirs.pk}").status_code == 404
    assert client.patch(f"/api/v1/audits/{theirs.pk}", {"name": "x"}, format="json").status_code == 404
    assert client.post(f"/api/v1/audits/{theirs.pk}/transition", {"status": "data_collection"}).status_code == 404


def test_list_filters_and_ordering(org, people):
    engagement_in(org, name="Bravo")
    engagement_in(org, name="Alpha", status=S.ANALYSIS)
    client = client_for(people[R.AUDITOR])

    assert [r["name"] for r in client.get("/api/v1/audits?ordering=name").data["data"]] == ["Alpha", "Bravo"]
    assert [r["name"] for r in client.get("/api/v1/audits?status=analysis").data["data"]] == ["Alpha"]
    assert [r["name"] for r in client.get("/api/v1/audits?search=brav").data["data"]] == ["Bravo"]
    assert client.get("/api/v1/audits?status=closed").status_code == 400
    assert client.get("/api/v1/audits?department=not-a-uuid").status_code == 400


# Validation


def test_department_and_auditors_must_belong_to_the_organization(org, other_org, people):
    outsider = make_user("outsider@other.test", R.AUDITOR, other_org)
    user = people[R.AUDITOR]

    foreign_department = str(other_org.departments.first().pk)
    assert create(user, org, departmentId=foreign_department).status_code == 400
    assert create(user, org, auditorIds=[outsider.pk]).status_code == 400
    assert create(user, org, auditorIds=[people[R.BUSINESS_OWNER].pk]).status_code == 400
    assert not AuditEngagement.objects.exists()


def test_period_must_not_end_before_it_starts(org, people):
    response = create(people[R.AUDITOR], org, periodStart="2026-04-01", periodEnd="2026-03-31")
    assert response.status_code == 400
    assert response.data["errors"][0]["field"] == "periodEnd"


@pytest.mark.parametrize("field", ["status", "organization", "createdBy"])
def test_non_writable_fields_are_rejected(org, people, field):
    engagement = engagement_in(org)
    response = client_for(people[R.AUDITOR]).patch(f"/api/v1/audits/{engagement.pk}", {field: "x"}, format="json")
    assert response.status_code == 400
    engagement.refresh_from_db()
    assert engagement.status == S.PLANNING


# Update


def test_update_records_only_the_changed_fields(org, people):
    engagement = engagement_in(org, name="Before")
    client = client_for(people[R.RISK_MANAGER])

    response = client.patch(f"/api/v1/audits/{engagement.pk}", {"name": "After"}, format="json")

    assert response.status_code == 200
    assert response.data["data"]["name"] == "After"
    event = AuditEvent.objects.get(action="engagement.updated")
    assert event.before == {"name": "Before"}
    assert event.after == {"name": "After"}
    assert event.entity_label == "After"


def test_update_without_changes_writes_no_event(org, people):
    engagement = engagement_in(org, name="Same")
    client_for(people[R.AUDITOR]).patch(f"/api/v1/audits/{engagement.pk}", {"name": "Same"}, format="json")
    assert not AuditEvent.objects.exists()


def test_put_is_not_allowed(org, people):
    engagement = engagement_in(org)
    response = client_for(people[R.AUDITOR]).put(f"/api/v1/audits/{engagement.pk}", payload(org), format="json")
    assert response.status_code == 405


# Lifecycle


def test_lifecycle_moves_one_stage_forward_or_back():
    assert allowed_transitions(S.PLANNING) == [S.DATA_COLLECTION]
    assert allowed_transitions(S.ANALYSIS) == [S.INVESTIGATION, S.DATA_COLLECTION]
    assert allowed_transitions(S.REPORTING) == [S.REMEDIATION]
    assert [stage.value for stage in LIFECYCLE] == [
        "planning",
        "data_collection",
        "analysis",
        "investigation",
        "management_review",
        "remediation",
        "reporting",
    ]


def test_full_lifecycle_records_each_transition(org, people):
    engagement = engagement_in(org)
    client = client_for(people[R.AUDITOR])

    for stage in LIFECYCLE[1:]:
        response = client.post(f"/api/v1/audits/{engagement.pk}/transition", {"status": stage}, format="json")
        assert response.status_code == 200, response.data

    events = AuditEvent.objects.filter(action="engagement.transitioned").order_by("created_at")
    assert [event.after["status"] for event in events] == [stage.value for stage in LIFECYCLE[1:]]
    assert events.first().before == {"status": "planning"}


def test_illegal_transitions_are_refused(org, people):
    engagement = engagement_in(org)
    client = client_for(people[R.AUDITOR])

    skip = client.post(f"/api/v1/audits/{engagement.pk}/transition", {"status": "analysis"}, format="json")
    same = client.post(f"/api/v1/audits/{engagement.pk}/transition", {"status": "planning"}, format="json")
    unknown = client.post(f"/api/v1/audits/{engagement.pk}/transition", {"status": "closed"}, format="json")

    assert skip.status_code == 409
    assert "cannot move to analysis" in skip.data["message"]
    assert same.status_code == 409
    assert unknown.status_code == 400
    engagement.refresh_from_db()
    assert engagement.status == S.PLANNING
    assert not AuditEvent.objects.exists()


def test_transition_comment_is_kept_on_the_event(org, people):
    engagement = engagement_in(org, status=S.ANALYSIS)
    client_for(people[R.AUDITOR]).post(
        f"/api/v1/audits/{engagement.pk}/transition",
        {"status": "data_collection", "comment": "Vendor master was incomplete."},
        format="json",
    )
    assert AuditEvent.objects.get().metadata == {"comment": "Vendor master was incomplete."}


def test_business_owner_cannot_transition(org, people):
    engagement = engagement_in(org)
    response = client_for(people[R.BUSINESS_OWNER]).post(
        f"/api/v1/audits/{engagement.pk}/transition", {"status": "data_collection"}, format="json"
    )
    assert response.status_code == 403


# Audit log


def test_audit_log_is_admin_only_and_scoped(org, other_org, people):
    create(people[R.AUDITOR], org)
    outsider_admin = make_user("admin@other.test", R.ADMIN, other_org)
    create(outsider_admin, other_org)

    response = client_for(people[R.ADMIN]).get("/api/v1/audit-logs")
    assert response.status_code == 200
    assert response.data["pagination"]["total"] == 1
    entry = response.data["data"][0]
    assert entry["action"] == "engagement.created"
    assert entry["actor"]["email"] == people[R.AUDITOR].email
    assert entry["entityLabel"] == "FY26 P2P review"

    for role in (R.AUDITOR, R.RISK_MANAGER, R.BUSINESS_OWNER):
        assert client_for(people[role]).get("/api/v1/audit-logs").status_code == 403


def test_audit_log_filters(org, people):
    first = create(people[R.AUDITOR], org, name="First").data["data"]["id"]
    create(people[R.RISK_MANAGER], org, name="Second")
    client = client_for(people[R.ADMIN])

    by_entity = client.get(f"/api/v1/audit-logs?entityId={first}").data["data"]
    by_search = client.get("/api/v1/audit-logs?search=risk_manager@").data["data"]
    assert [row["entityLabel"] for row in by_entity] == ["First"]
    assert [row["entityLabel"] for row in by_search] == ["Second"]


def test_audit_event_survives_actor_deletion(org, people):
    create(people[R.AUDITOR], org)
    people[R.AUDITOR].delete()
    assert AuditEvent.objects.get().actor_email == "auditor@apex.test"


# Append-only guarantees


def test_audit_events_cannot_be_changed_through_the_orm(org, people):
    create(people[R.AUDITOR], org)
    event = AuditEvent.objects.get()

    event.action = "tampered"
    with pytest.raises(ImmutableAuditEventError):
        event.save()
    with pytest.raises(ImmutableAuditEventError):
        event.delete()
    with pytest.raises(ImmutableAuditEventError):
        AuditEvent.objects.filter(pk=event.pk).update(action="tampered")
    with pytest.raises(ImmutableAuditEventError):
        AuditEvent.objects.all().delete()


@pytest.mark.parametrize("statement", ["UPDATE audits_auditevent SET action = 'x'", "DELETE FROM audits_auditevent"])
def test_database_trigger_blocks_raw_changes(org, people, statement):
    create(people[R.AUDITOR], org)
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(statement)
    assert AuditEvent.objects.get().action == "engagement.created"


# Organization endpoint and seed


def test_organization_lists_departments_and_assignable_auditors(org, people):
    response = client_for(people[R.AUDITOR]).get("/api/v1/organization")
    assert response.status_code == 200
    data = response.data["data"]
    assert [department["name"] for department in data["departments"]] == ["Finance", "Procurement"]
    assert {person["role"] for person in data["auditors"]} == {R.ADMIN, R.AUDITOR, R.RISK_MANAGER}
    assert client_for(people[R.BUSINESS_OWNER]).get("/api/v1/organization").status_code == 403


def test_seed_organization_is_idempotent():
    demo = make_user("auditor@audit-copilot.test", R.AUDITOR)
    other = make_user("someone@example.test", R.AUDITOR)

    call_command("seed_organization")
    call_command("seed_organization")

    apex = Organization.objects.get(slug="apex-manufacturing")
    assert apex.name == "Apex Manufacturing Pvt. Ltd."
    assert apex.departments.count() == 12
    assert Membership.objects.get(user=demo).organization == apex
    assert not Membership.objects.filter(user=other).exists()

    call_command("seed_organization", "--email", "someone@example.test")
    assert Membership.objects.get(user=other).organization == apex
