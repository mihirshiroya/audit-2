"""Phase 9 milestone benchmark (PRD §15, §21): generate a seeded dataset, load it through the API, run detection
and report timing, recall, false-positive rate, citation accuracy and p95 API latency.

Everything runs inside one transaction against an isolated benchmark organization and is rolled back at the end
(unless --keep), so it is safe to run against the local development database.
"""

import importlib.util
import json
import statistics
import sys
import tempfile
import time
from datetime import date
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User
from ai.models import AIStatus, PolicyAssessment
from ai.provider import ai_enabled
from ai.services import draft_assessment
from datasets.services import MAX_FILE_BYTES, MAX_TOTAL_BYTES
from detection.evaluation import evaluate_run
from detection.models import AuditRun, Finding
from organizations.models import Department, Membership, Organization
from policies.retrieval import clauses_for_finding

ROOT = Path(settings.BASE_DIR).parent
GENERATOR = ROOT / "data" / "generator" / "generate.py"
DEPARTMENTS = ("PROC", "FIN", "AP", "PROD", "QA", "SCM", "WH", "MNT", "SALES", "HR", "IT", "RND")
DETECTION_TARGET_S = 60
LATENCY_TARGET_MS = 500
REPORT_TARGET_S = 15


class Rollback(Exception):
    pass


def load_generator():
    spec = importlib.util.spec_from_file_location("p2p_generator", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def p95(samples: list[float]) -> float:
    return statistics.quantiles(samples, n=20)[18] if len(samples) >= 20 else max(samples)


class Command(BaseCommand):
    help = "Benchmark detection end to end on a generated dataset (default 10,000 rows) and print the metrics."

    def add_arguments(self, parser):
        parser.add_argument("--rows", type=int, default=10_000)
        parser.add_argument("--seed", type=int, default=7)
        parser.add_argument("--latency-rounds", type=int, default=5)
        parser.add_argument(
            "--ai-sample", type=int, default=0, help="Draft this many Gemini assessments (needs GEMINI_API_KEY)."
        )
        parser.add_argument("--out", type=Path, help="Also write the metrics JSON to this file.")
        parser.add_argument("--keep", action="store_true", help="Commit the benchmark organization instead.")

    def handle(self, *args, **options):
        if options["rows"] < 100:
            raise CommandError("--rows must be at least 100.")
        with tempfile.TemporaryDirectory(prefix="audit-bench-") as scratch:
            scratch = Path(scratch)
            started = time.perf_counter()
            load_generator().generate(options["rows"], options["seed"], scratch / "data")
            generation_s = time.perf_counter() - started
            sizes = [path.stat().st_size for path in (scratch / "data").glob("*.csv")]
            # The 100k synthetic benchmark intentionally exceeds the normal browser-upload limit.
            with override_settings(
                PRIVATE_UPLOAD_ROOT=scratch / "private",
                DATASET_MAX_CSV_BYTES=max(MAX_FILE_BYTES, *sizes),
                DATASET_MAX_TOTAL_BYTES=max(MAX_TOTAL_BYTES, sum(sizes)),
            ):
                metrics = self._run(scratch / "data", options)
        metrics["generationSeconds"] = round(generation_s, 2)

        text = json.dumps(metrics, indent=2)
        self.stdout.write(text)
        if options["out"]:
            options["out"].parent.mkdir(parents=True, exist_ok=True)
            options["out"].write_text(text + "\n", encoding="utf-8")
        failed = [name for name, ok in metrics["targets"].items() if ok is False]
        if failed:
            self.stderr.write(self.style.WARNING(f"Missed targets: {', '.join(failed)}"))
        else:
            self.stdout.write(self.style.SUCCESS("All measured targets met."))

    def _run(self, directory: Path, options) -> dict:
        result: dict = {}
        try:
            with transaction.atomic():
                result = self._measure(directory, options)
                if not options["keep"]:
                    raise Rollback
        except Rollback:
            pass
        return result

    def _measure(self, directory: Path, options) -> dict:
        stamp = int(time.time())
        organization = Organization.objects.create(name=f"Benchmark {stamp}", slug=f"benchmark-{stamp}")
        for code in DEPARTMENTS:
            Department.objects.create(organization=organization, code=code, name=code)
        users = {}
        for role in (User.Role.ADMIN, User.Role.AUDITOR, User.Role.RISK_MANAGER):
            user = User.objects.create_user(
                f"{role.lower()}-{stamp}@benchmark.test", None, first_name=role.label, last_name="Bench", role=role
            )
            Membership.objects.create(user=user, organization=organization)
            users[role] = user
        call_command("seed_policies", organization=organization.slug, stdout=StringIO())

        auditor = APIClient(SERVER_NAME="localhost")
        auditor.force_authenticate(users[User.Role.AUDITOR])

        files = [
            SimpleUploadedFile(path.name, path.read_bytes(), content_type="text/csv")
            for path in sorted(directory.glob("*.csv"))
        ]
        started = time.perf_counter()
        created = auditor.post("/api/v1/datasets", {"name": "Benchmark", "files": files}, format="multipart")
        if created.status_code != 201:
            raise CommandError(f"Upload failed: {created.data}")
        dataset_id = created.data["data"]["datasetId"]
        validated = auditor.post(f"/api/v1/datasets/{dataset_id}/validate", {}, format="json")
        ingestion_s = time.perf_counter() - started
        if validated.data["data"]["status"] != "loaded":
            raise CommandError(f"Validation did not load the dataset: {validated.data['data']['status']}")
        accepted = validated.data["data"]["profile"]["files"]["transactions"]["accepted"]

        engagement = auditor.post(
            "/api/v1/audits",
            {
                "name": "Benchmark engagement",
                "departmentId": str(Department.objects.get(organization=organization, code="PROC").pk),
                "process": "Procure to pay",
                "periodStart": "2025-04-01",
                "periodEnd": "2026-03-31",
                "objectives": "Phase 9 milestone benchmark.",
            },
            format="json",
        )
        if engagement.status_code != 201:
            raise CommandError(f"Engagement creation failed: {engagement.data}")
        engagement_id = engagement.data["data"]["id"]

        started = time.perf_counter()
        run_response = auditor.post(f"/api/v1/audits/{engagement_id}/runs", {}, format="json")
        detection_s = time.perf_counter() - started
        run = AuditRun.objects.get(pk=run_response.data["data"]["id"])
        evaluation = evaluate_run(run, directory / "ground_truth" / "labels.csv")
        executions = {
            item["rule"]: {"status": item["status"], "hits": item["hits"], "ms": item["durationMs"]}
            for item in run_response.data["data"].get("executions", [])
        }

        findings = list(Finding.objects.filter(last_run=run).select_related("rule", "organization"))
        citation = self._citations(findings, users[User.Role.AUDITOR], options["ai_sample"])
        latency = self._latency(auditor, findings, options["latency_rounds"], middle_page=max(1, accepted // 50))

        started = time.perf_counter()
        report = auditor.post("/api/v1/reports", {"engagementId": engagement_id}, format="json")
        report_s = time.perf_counter() - started

        evaluation.pop("missed", None)
        evaluation.pop("hardNegativesFlagged", None)
        return {
            "date": date.today().isoformat(),
            "rows": options["rows"],
            "seed": options["seed"],
            "acceptedTransactions": accepted,
            "ingestionSeconds": round(ingestion_s, 2),
            "detectionSeconds": round(detection_s, 2),
            "runStatus": run.status,
            "findings": len(findings),
            "evaluation": evaluation,
            "ruleExecutions": executions,
            "ml": (run.summary or {}).get("ml"),
            "citation": citation,
            "latency": latency,
            "report": {
                "status": report.status_code,
                "seconds": round(report_s, 2),
                "pages": report.data["data"]["pageCount"] if report.status_code == 201 else None,
            },
            "targets": {
                "detectionUnder60s": detection_s < DETECTION_TARGET_S,
                "recallAtLeast0.9": (evaluation["recall"] or 0) >= 0.9,
                "falsePositiveRateUnder5pct": (evaluation["falsePositiveRate"] or 0) < 0.05,
                "apiP95Under500ms": latency["overallP95Ms"] < LATENCY_TARGET_MS,
                "reportUnder15s": report.status_code == 201 and report_s < REPORT_TARGET_S,
                "citationAccuracy": citation["ai"]["accuracy"] >= 0.9 if citation["ai"]["evaluated"] else None,
            },
        }

    def _citations(self, findings, actor, ai_sample: int) -> dict:
        """Deterministic: does each rule's mapped clause resolve in the policy version in force on the finding date?
        AI (optional): of the drafted verdicts that cite a clause, how many quote it verbatim."""
        resolved = 0
        for finding in findings:
            mapped = next((item for item in clauses_for_finding(finding) if item.source == "rule_mapping"), None)
            if mapped and mapped.clause.clause_id == finding.rule.policy_clause:
                resolved += 1
        deterministic = round(resolved / len(findings), 4) if findings else None

        ai = {"evaluated": 0, "verified": 0, "accuracy": None, "status": "disabled"}
        if ai_sample and ai_enabled():
            sample = sorted(findings, key=lambda item: -item.risk_score)[:ai_sample]
            statuses = []
            for finding in sample:
                assessment: PolicyAssessment = draft_assessment(finding, actor)
                statuses.append(assessment.ai_status)
                if assessment.ai_status == AIStatus.OK and assessment.clause_id:
                    ai["evaluated"] += 1
                    ai["verified"] += int(assessment.quote_verified)
            ai["status"] = max(set(statuses), key=statuses.count) if statuses else "ok"
            if ai["evaluated"]:
                ai["accuracy"] = round(ai["verified"] / ai["evaluated"], 4)
        elif ai_sample:
            ai["status"] = "disabled (GEMINI_API_KEY not set)"
        return {"ruleMappingResolved": deterministic, "findingsChecked": len(findings), "ai": ai}

    def _latency(self, client, findings, rounds: int, middle_page: int) -> dict:
        finding_ids = [str(item.pk) for item in findings[:5]]
        endpoints = {
            "transactions": [
                ("/api/v1/transactions", {}),
                ("/api/v1/transactions", {"pageSize": 100}),
                ("/api/v1/transactions", {"page": middle_page}),
                ("/api/v1/transactions", {"amountMin": 50000}),
                ("/api/v1/transactions", {"search": "pump"}),
                ("/api/v1/transactions", {"ordering": "amount"}),
            ],
            "findings": [
                ("/api/v1/findings", {}),
                ("/api/v1/findings", {"severity": "high"}),
                ("/api/v1/findings", {"ordering": "-riskScore", "pageSize": 100}),
                *[(f"/api/v1/findings/{finding_id}", {}) for finding_id in finding_ids],
            ],
            "dashboard": [("/api/v1/dashboard", {})],
        }
        samples: dict[str, list[float]] = {name: [] for name in endpoints}
        for _ in range(rounds):
            for name, calls in endpoints.items():
                for path, params in calls:
                    started = time.perf_counter()
                    response = client.get(path, params)
                    samples[name].append((time.perf_counter() - started) * 1000)
                    if response.status_code != 200:
                        raise CommandError(f"GET {path} returned {response.status_code}")
        overall = [value for values in samples.values() for value in values]
        return {
            "requests": len(overall),
            "overallP95Ms": round(p95(overall), 1),
            **{f"{name}P95Ms": round(p95(values), 1) for name, values in samples.items()},
        }
