import numpy as np
import pytest
from django.template.loader import render_to_string

from accounts.models import User
from audits.models import AuditEvent
from detection.models import AuditRun, Finding
from detection.tests.test_runs import load_fixture, member, setup_org
from ml.features import FEATURE_NAMES
from ml.models import ModelConfiguration, RiskModel, TransactionScore
from ml.scoring import blend, drift_flags, population_stability, reference_bins
from ml.training import split_indices, train
from reports.builder import build_context

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_UPLOAD_ROOT = tmp_path / "private"


@pytest.fixture(scope="module")
def risk_model(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        model = train(rows=2500, seed=5)
    yield model
    with django_db_blocker.unblock():
        TransactionScore.objects.filter(risk_model=model).delete()
        RiskModel.objects.filter(pk=model.pk).delete()


def run_detection(auditor, engagement):
    response = auditor.post(f"/api/v1/audits/{engagement.pk}/runs", {}, format="json")
    assert response.status_code == 201, response.data
    return AuditRun.objects.get(pk=response.data["data"]["id"])


def test_grouped_chronological_split_keeps_groups_together():
    groups = ["a", "b", "a", "c", "d", "b", "e", "f", "g", "a"]
    split = split_indices(groups)
    assert sorted(np.concatenate(list(split.values())).tolist()) == list(range(len(groups)))
    seen = {}
    for name, index in split.items():
        for position in index:
            assert seen.setdefault(groups[position], name) == name
    assert set(split["train"].tolist()) >= {0, 2, 9}


def test_blend_and_psi():
    weights = {"xgb": 0.5, "isolation": 0.25, "rule": 0.25}
    assert blend(weights, np.array([1.0]), np.array([0.0]), np.array([1.0]))[0] == pytest.approx(75)
    rng = np.random.default_rng(0)
    base = rng.normal(size=(2000, len(FEATURE_NAMES)))
    reference = reference_bins(base)
    same = population_stability(reference, rng.normal(size=(2000, len(FEATURE_NAMES))))
    assert max(same.values()) < 0.1 and drift_flags(same) == []
    shifted = population_stability(reference, rng.normal(loc=2, size=(2000, len(FEATURE_NAMES))))
    assert min(shifted.values()) > 0.25
    assert drift_flags(shifted)[0]["level"] == "significant"


def test_training_produces_a_reproducible_evaluated_bundle(risk_model):
    metrics, training = risk_model.metrics, risk_model.training
    assert set(metrics["models"]) == {"logistic", "isolationForest", "xgboost", "rules", "blended"}
    test_size = training["splits"]["test"]["transactions"]
    for result in metrics["models"].values():
        assert sum(result["confusion"].values()) == test_size
    assert sum(risk_model.weights.values()) == pytest.approx(1)
    assert 1 <= risk_model.threshold <= 99
    recalls = [point["recall"] for point in metrics["prCurve"]]
    assert recalls == sorted(recalls)
    assert all(training["splits"][name]["anomalies"] > 0 for name in ("train", "validation", "test"))
    assert training["generator"] == {"rows": 2500, "seed": 5, "source": "data/generator/generate.py (synthetic)"}
    assert {item["feature"] for item in metrics["featureImportance"]} == set(FEATURE_NAMES)
    assert metrics["models"]["blended"]["recall"] >= 0.9
    # Training data is rolled back; only the model is kept.
    assert not AuditRun.objects.exists()


def test_run_scores_every_transaction_and_never_buries_rule_findings(risk_model):
    organization, auditor, engagement = setup_org()
    profile = load_fixture(auditor)
    run = run_detection(auditor, engagement)
    run.refresh_from_db()

    assert run.status == "completed"
    assert run.model_version == f"rules-v1+{risk_model.label}"
    scores = TransactionScore.objects.filter(run=run)
    assert scores.count() == profile["profile"]["files"]["transactions"]["accepted"]
    ml = run.summary["ml"]
    assert ml["scored"] == scores.count()
    assert set(ml["psi"]) == set(FEATURE_NAMES)
    assert ml["fairness"]["byDepartment"] and "disparities" in ml["fairness"]
    assert sum(ml["bands"].values()) == ml["scored"]

    for finding in Finding.objects.filter(last_run=run).select_related("rule"):
        score = scores.filter(transaction_id=finding.primary_transaction_id).first()
        if score is None:
            continue
        assert finding.risk_score >= score.risk_score
        if finding.requires_human_review:
            assert score.risk_score >= round(100 * score.rule_score)

    finding = Finding.objects.filter(last_run=run, primary_transaction__isnull=False).order_by("-risk_score").first()
    detail = auditor.get(f"/api/v1/findings/{finding.pk}").data["data"]
    ml_score = detail["mlScore"]
    assert ml_score["modelVersion"] == risk_model.label
    assert 0 <= ml_score["riskScore"] <= 100 and ml_score["band"] in {"high", "medium", "low"}
    top = ml_score["explanation"]["top"]
    assert 0 < len(top) <= 3
    assert all(item["feature"] in FEATURE_NAMES and item["label"] for item in top)
    assert [abs(item["contribution"]) for item in top] == sorted(
        (abs(item["contribution"]) for item in top), reverse=True
    )

    card = build_context(engagement, run)["model_card"]
    assert card["version"] == risk_model.label and card["scored"] == ml["scored"]
    assert card["blended"] == risk_model.metrics["models"]["blended"] and card["limitations"]
    html = render_to_string("reports/audit_report.html", {**build_context(engagement, run), "title": "Report"})
    assert f"Model risk card ({risk_model.label})" in html


def test_disabled_ml_keeps_runs_rules_only(risk_model):
    organization, auditor, engagement = setup_org()
    ModelConfiguration.objects.create(organization=organization, enabled=False)
    load_fixture(auditor)
    run = run_detection(auditor, engagement)
    run.refresh_from_db()
    assert run.model_version == "rules-v1"
    assert "ml" not in run.summary
    assert not TransactionScore.objects.filter(run=run).exists()


def test_ml_failure_does_not_fail_the_run(risk_model, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("detection.services.score_run", broken)
    organization, auditor, engagement = setup_org()
    load_fixture(auditor)
    run = run_detection(auditor, engagement)
    run.refresh_from_db()
    assert run.status == "completed"
    assert run.summary["ml"] == {"status": "failed", "error": "RuntimeError"}
    assert Finding.objects.filter(last_run=run).exists()


def test_model_settings_api(risk_model):
    organization, auditor, _engagement = setup_org()
    admin = member(organization, User.Role.ADMIN, "admin@apex.test")

    body = admin.get("/api/v1/settings/model").data["data"]
    assert body["enabled"] is True and body["useTunedWeights"] is True
    assert body["effectiveWeights"] == risk_model.weights
    assert body["model"]["version"] == risk_model.label
    assert auditor.get("/api/v1/settings/model").status_code == 403
    assert auditor.patch("/api/v1/settings/model", {"enabled": False}, format="json").status_code == 403

    bad = [
        {"weights": {"xgb": 0.5, "isolation": 0.5, "rule": 0.5}},
        {"weights": {"xgb": 1.5, "isolation": 0, "rule": 0}},
        {"bands": {"high": 40, "medium": 60}},
        {"useTunedWeights": False},
        {"version": 99},
        {},
    ]
    for payload in bad:
        assert admin.patch("/api/v1/settings/model", payload, format="json").status_code == 400, payload

    response = admin.patch(
        "/api/v1/settings/model",
        {
            "useTunedWeights": False,
            "weights": {"xgb": 0.6, "isolation": 0.1, "rule": 0.3},
            "bands": {"high": 85, "medium": 55},
        },
        format="json",
    )
    assert response.status_code == 200, response.data
    body = response.data["data"]
    assert body["effectiveWeights"] == {"xgb": 0.6, "isolation": 0.1, "rule": 0.3}
    assert body["bands"] == {"high": 85, "medium": 55} and body["version"] == 2
    event = AuditEvent.objects.get(organization=organization, action="ml.configuration.updated")
    assert event.before["useTunedWeights"] is True and event.after["useTunedWeights"] is False

    other, _other_auditor, _ = setup_org("other")
    other_admin = member(other, User.Role.ADMIN, "admin@other.test")
    assert other_admin.get("/api/v1/settings/model").data["data"]["useTunedWeights"] is True
