import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import User
from audits.models import AuditEvent
from detection.models import Finding, FindingDecision, ImmutableDecisionError
from detection.tests.test_runs import load_fixture, setup_org
from organizations.models import Membership, Organization

pytestmark = pytest.mark.django_db
R = User.Role


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"
    settings.GEMINI_API_KEY = ""


def person(organization, role, email):
    user = User.objects.create_user(email, "x", first_name=role.label, last_name="Person", role=role)
    Membership.objects.create(user=user, organization=organization)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


@pytest.fixture
def world():
    organization, auditor, engagement = setup_org(slug="apex-manufacturing")
    call_command("seed_policies")
    load_fixture(auditor)
    assert auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json").status_code == 201
    finding = Finding.objects.filter(organization=organization, rule_code="R-001").order_by("-risk_score").first()
    clients = {R.AUDITOR: auditor}
    users = {R.AUDITOR: User.objects.get(email="auditor@apex-manufacturing.test")}
    for role, email in (
        (R.RISK_MANAGER, "rm@apex.test"),
        (R.ADMIN, "admin@apex.test"),
        (R.BUSINESS_OWNER, "owner@apex.test"),
    ):
        users[role], clients[role] = person(organization, role, email)
    return {"org": organization, "finding": finding, "clients": clients, "users": users}


def act(client, finding, **body):
    return client.post(f"/api/v1/findings/{finding.pk}/review", body, format="json")


def submit(client, finding, outcome="confirmed_exception", comment="Same invoice paid twice; no reversal found."):
    return act(client, finding, action="submit", outcome=outcome, comment=comment)


def test_submit_and_approve_record_snapshot_policy_version_and_events(world):
    finding, clients = world["finding"], world["clients"]
    response = submit(clients[R.AUDITOR], finding)
    assert response.status_code == 200, response.data
    data = response.data["data"]
    assert data["status"] == "submitted" and data["availableActions"] == []

    decision = FindingDecision.objects.get(finding=finding)
    assert (decision.action, decision.outcome, decision.actor_role) == ("submitted", "confirmed_exception", R.AUDITOR)
    assert decision.policy_version.label == "1.0" and decision.clause_code == "6.2"
    snapshot = decision.evidence_snapshot
    assert snapshot["citation"]["source"] == "rule_mapping" and snapshot["finding"]["ruleCode"] == "R-001"
    assert len(snapshot["evidence"]) == finding.evidence.count() > 0
    event = AuditEvent.objects.get(action="finding.submitted", entity_id=str(finding.pk))
    assert event.before == {"status": "open"} and event.after["status"] == "submitted"
    assert event.metadata["policyVersionLabel"] == "1.0" and event.metadata["decisionId"] == str(decision.pk)

    detail = clients[R.RISK_MANAGER].get(f"/api/v1/findings/{finding.pk}").data["data"]
    assert detail["availableActions"] == ["approve", "return"]

    approved = act(clients[R.RISK_MANAGER], finding, action="approve", comment="Agreed.")
    assert approved.status_code == 200, approved.data
    body = approved.data["data"]
    assert body["status"] == "confirmed_exception" and body["reviewedBy"]["name"] == "Risk Manager Person"
    assert [d["action"] for d in body["decisions"]] == ["submitted", "approved"]
    assert body["decisions"][1]["policyVersion"]["label"] == "1.0" and body["decisions"][1]["evidenceCount"] > 0
    event = AuditEvent.objects.get(action="finding.approved", entity_id=str(finding.pk))
    assert event.after["outcome"] == "confirmed_exception" and event.actor_email == "rm@apex.test"


def test_return_requires_a_comment_then_resubmission_can_be_approved(world):
    finding, clients = world["finding"], world["clients"]
    submit(clients[R.AUDITOR], finding)
    assert act(clients[R.RISK_MANAGER], finding, action="return", comment="  ").status_code == 400
    returned = act(clients[R.RISK_MANAGER], finding, action="return", comment="Check the reversal journal first.")
    assert returned.status_code == 200 and returned.data["data"]["status"] == "under_review"
    assert returned.data["data"]["decisions"][-1]["comment"] == "Check the reversal journal first."

    assert submit(clients[R.AUDITOR], finding, outcome="false_positive", comment="Reversal found.").status_code == 200
    assert act(clients[R.RISK_MANAGER], finding, action="approve").status_code == 200
    finding.refresh_from_db()
    assert finding.status == Finding.Status.FALSE_POSITIVE
    actions = list(FindingDecision.objects.filter(finding=finding).values_list("action", flat=True))
    assert actions == ["submitted", "returned", "submitted", "approved"]


@pytest.mark.parametrize(
    ("role", "expected"),
    [(R.AUDITOR, 200), (R.RISK_MANAGER, 403), (R.ADMIN, 403), (R.BUSINESS_OWNER, 403)],
)
def test_only_auditors_can_submit(world, role, expected):
    response = submit(world["clients"][role], world["finding"])
    assert response.status_code == expected
    if expected != 200:
        world["finding"].refresh_from_db()
        assert world["finding"].status == Finding.Status.OPEN
        assert not FindingDecision.objects.exists()


@pytest.mark.parametrize("action", ["approve", "return"])
@pytest.mark.parametrize(
    ("role", "expected"),
    [(R.RISK_MANAGER, 200), (R.AUDITOR, 403), (R.ADMIN, 403), (R.BUSINESS_OWNER, 403)],
)
def test_only_risk_managers_can_approve_or_return(world, role, expected, action):
    finding = world["finding"]
    submit(world["clients"][R.AUDITOR], finding)
    response = act(world["clients"][role], finding, action=action, comment="Decision note.")
    assert response.status_code == expected
    finding.refresh_from_db()
    if expected == 200:
        assert finding.status == ("confirmed_exception" if action == "approve" else "under_review")
    else:
        assert finding.status == Finding.Status.SUBMITTED
        assert FindingDecision.objects.filter(finding=finding).count() == 1


def test_available_actions_per_role(world):
    finding, clients = world["finding"], world["clients"]

    def actions(role):
        return clients[role].get(f"/api/v1/findings/{finding.pk}").data["data"]["availableActions"]

    assert actions(R.AUDITOR) == ["submit"]
    assert actions(R.RISK_MANAGER) == [] and actions(R.ADMIN) == []
    assert clients[R.BUSINESS_OWNER].get(f"/api/v1/findings/{finding.pk}").status_code == 403


def test_nobody_approves_their_own_submission(world):
    finding, clients, users = world["finding"], world["clients"], world["users"]
    submit(clients[R.AUDITOR], finding)
    auditor = users[R.AUDITOR]
    auditor.role = R.RISK_MANAGER
    auditor.save(update_fields=["role"])
    promoted = APIClient()
    promoted.force_authenticate(User.objects.get(pk=auditor.pk))

    assert promoted.get(f"/api/v1/findings/{finding.pk}").data["data"]["availableActions"] == []
    response = act(promoted, finding, action="approve")
    assert response.status_code == 403 and "own submission" in response.data["message"]
    finding.refresh_from_db()
    assert finding.status == Finding.Status.SUBMITTED


def test_invalid_transitions_and_inputs(world):
    finding, clients = world["finding"], world["clients"]
    assert act(clients[R.RISK_MANAGER], finding, action="approve").status_code == 409
    assert act(clients[R.AUDITOR], finding, action="submit", comment="x").status_code == 400
    assert act(clients[R.AUDITOR], finding, action="submit", outcome="confirmed_exception").status_code == 400
    assert act(clients[R.AUDITOR], finding, action="submit", outcome="closed", comment="x").status_code == 400
    assert act(clients[R.AUDITOR], finding, action="approve", outcome="false_positive").status_code == 400
    assert submit(clients[R.AUDITOR], finding, comment="ok").status_code == 200
    body = {"action": "submit", "outcome": "false_positive", "comment": "x", "status": "closed"}
    assert clients[R.AUDITOR].post(f"/api/v1/findings/{finding.pk}/review", body, format="json").status_code == 400

    assert submit(clients[R.AUDITOR], finding).status_code == 409
    patch = clients[R.AUDITOR].patch(f"/api/v1/findings/{finding.pk}", {"status": "open"}, format="json")
    assert patch.status_code == 409 and patch.data["message"] == "This finding is awaiting approval."

    act(clients[R.RISK_MANAGER], finding, action="approve")
    assert submit(clients[R.AUDITOR], finding).status_code == 409
    assert act(clients[R.RISK_MANAGER], finding, action="return", comment="late").status_code == 409


def test_decisions_are_append_only(world):
    submit(world["clients"][R.AUDITOR], world["finding"])
    decision = FindingDecision.objects.get()
    decision.comment = "edited"
    with pytest.raises(ImmutableDecisionError):
        decision.save()
    with pytest.raises(ImmutableDecisionError):
        decision.delete()
    with pytest.raises(ImmutableDecisionError):
        FindingDecision.objects.update(comment="edited")
    with pytest.raises(ImmutableDecisionError):
        FindingDecision.objects.all().delete()


def test_other_organizations_cannot_review(world):
    other = Organization.objects.create(name="Other", slug="other")
    _user, outsider = person(other, R.RISK_MANAGER, "rm@other.test")
    _user, outsider_auditor = person(other, R.AUDITOR, "auditor@other.test")
    finding = world["finding"]
    assert submit(outsider_auditor, finding).status_code == 404
    submit(world["clients"][R.AUDITOR], finding)
    assert act(outsider, finding, action="approve").status_code == 404
    finding.refresh_from_db()
    assert finding.status == Finding.Status.SUBMITTED
