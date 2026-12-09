from django.urls import path

from accounts.v1_views import my_capabilities
from ai.views import AIStatusView, FindingAssessments
from audits.views import AuditLogList, EngagementDetail, EngagementListCreate, EngagementTransition
from datasets.views import DatasetListCreate, DatasetSchema, DatasetValidate, DatasetVersionDetail
from detection.views import (
    Dashboard,
    EngagementRuns,
    FindingDecisionView,
    FindingDetail,
    FindingFilters,
    FindingList,
    RuleList,
    RunDetail,
)
from ledger.views import TransactionDetail, TransactionFilters, TransactionList
from organizations.views import current_organization
from policies.views import PolicyClauses, PolicyListCreate
from reports.views import ReportDetail, ReportFile, ReportListCreate

# Audit apps register their routes here as they are added (PRD §12).
urlpatterns = [
    path("me/capabilities", my_capabilities, name="v1-my-capabilities"),
    path("organization", current_organization, name="v1-organization"),
    path("audits", EngagementListCreate.as_view(), name="v1-audits"),
    path("audits/<uuid:engagement_id>", EngagementDetail.as_view(), name="v1-audit-detail"),
    path("audits/<uuid:engagement_id>/transition", EngagementTransition.as_view(), name="v1-audit-transition"),
    path("audits/<uuid:engagement_id>/runs", EngagementRuns.as_view(), name="v1-audit-runs"),
    path("runs/<uuid:run_id>", RunDetail.as_view(), name="v1-run-detail"),
    path("rules", RuleList.as_view(), name="v1-rules"),
    path("findings", FindingList.as_view(), name="v1-findings"),
    path("findings/filters", FindingFilters.as_view(), name="v1-finding-filters"),
    path("findings/<uuid:finding_id>", FindingDetail.as_view(), name="v1-finding-detail"),
    path("findings/<uuid:finding_id>/review", FindingDecisionView.as_view(), name="v1-finding-review"),
    path("findings/<uuid:finding_id>/assessments", FindingAssessments.as_view(), name="v1-finding-assessments"),
    path("dashboard", Dashboard.as_view(), name="v1-dashboard"),
    path("policies", PolicyListCreate.as_view(), name="v1-policies"),
    path("policies/<uuid:policy_id>/clauses", PolicyClauses.as_view(), name="v1-policy-clauses"),
    path("reports", ReportListCreate.as_view(), name="v1-reports"),
    path("reports/<uuid:report_id>", ReportDetail.as_view(), name="v1-report-detail"),
    path("reports/<uuid:report_id>/file", ReportFile.as_view(), name="v1-report-file"),
    path("ai/status", AIStatusView.as_view(), name="v1-ai-status"),
    path("audit-logs", AuditLogList.as_view(), name="v1-audit-logs"),
    path("datasets", DatasetListCreate.as_view(), name="v1-datasets"),
    path("datasets/schema", DatasetSchema.as_view(), name="v1-dataset-schema"),
    path("datasets/<uuid:dataset_id>/validate", DatasetValidate.as_view(), name="v1-dataset-validate"),
    path(
        "datasets/<uuid:dataset_id>/versions/<uuid:version_id>",
        DatasetVersionDetail.as_view(),
        name="v1-dataset-version",
    ),
    path("transactions", TransactionList.as_view(), name="v1-transactions"),
    path("transactions/filters", TransactionFilters.as_view(), name="v1-transaction-filters"),
    path("transactions/<uuid:transaction_id>", TransactionDetail.as_view(), name="v1-transaction-detail"),
]
