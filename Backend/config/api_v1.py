from django.urls import path

from accounts.v1_views import my_capabilities
from ai.views import AIEvaluation, AIStatusView, FindingAssessments
from assistant import views as assistant
from audits.views import AuditLogList, EngagementDetail, EngagementListCreate, EngagementTransition
from cases import views as cases
from controls import views as controls
from datasets.views import DatasetListCreate, DatasetSchema, DatasetValidate, DatasetVersionDetail
from detection.settings_views import RuleSettings, RuleSettingsDetail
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
from ledger.vendor_views import VendorList, VendorRisk
from ledger.views import TransactionDetail, TransactionFilters, TransactionList
from ml.views import ModelSettings
from monitoring import views as monitoring
from organizations.views import current_organization
from policies.views import PolicyClauses, PolicyListCreate
from remediation import views as remediation
from reports.views import ReportDetail, ReportFile, ReportJobDetail, ReportListCreate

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
    path("settings/rules", RuleSettings.as_view(), name="v1-rule-settings"),
    path("settings/rules/<str:code>", RuleSettingsDetail.as_view(), name="v1-rule-settings-detail"),
    path("settings/model", ModelSettings.as_view(), name="v1-model-settings"),
    path("findings", FindingList.as_view(), name="v1-findings"),
    path("findings/filters", FindingFilters.as_view(), name="v1-finding-filters"),
    path("findings/<uuid:finding_id>", FindingDetail.as_view(), name="v1-finding-detail"),
    path("findings/<uuid:finding_id>/review", FindingDecisionView.as_view(), name="v1-finding-review"),
    path("findings/<uuid:finding_id>/assessments", FindingAssessments.as_view(), name="v1-finding-assessments"),
    path("dashboard", Dashboard.as_view(), name="v1-dashboard"),
    path("policies", PolicyListCreate.as_view(), name="v1-policies"),
    path("policies/<uuid:policy_id>/clauses", PolicyClauses.as_view(), name="v1-policy-clauses"),
    path("reports", ReportListCreate.as_view(), name="v1-reports"),
    path("reports/jobs/<uuid:job_id>", ReportJobDetail.as_view(), name="v1-report-job"),
    path("reports/<uuid:report_id>", ReportDetail.as_view(), name="v1-report-detail"),
    path("reports/<uuid:report_id>/file", ReportFile.as_view(), name="v1-report-file"),
    path("ai/status", AIStatusView.as_view(), name="v1-ai-status"),
    path("ai/evaluation", AIEvaluation.as_view(), name="v1-ai-evaluation"),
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
    path("vendors", VendorList.as_view(), name="v1-vendors"),
    path("vendors/<uuid:vendor_id>/risk", VendorRisk.as_view(), name="v1-vendor-risk"),
    path("cases", cases.CaseListCreate.as_view(), name="v1-cases"),
    path("cases/options", cases.CaseOptions.as_view(), name="v1-case-options"),
    path("cases/<uuid:case_id>", cases.CaseDetail.as_view(), name="v1-case-detail"),
    path("cases/<uuid:case_id>/transition", cases.CaseTransition.as_view(), name="v1-case-transition"),
    path("cases/<uuid:case_id>/comments", cases.CaseComments.as_view(), name="v1-case-comments"),
    path("cases/<uuid:case_id>/attachments", cases.CaseAttachments.as_view(), name="v1-case-attachments"),
    path("cases/<uuid:case_id>/attachments/<uuid:attachment_id>", cases.CaseAttachmentFile.as_view()),
    path("remediation", remediation.ActionListCreate.as_view(), name="v1-remediation"),
    path("remediation/options", remediation.ActionOptions.as_view(), name="v1-remediation-options"),
    path("remediation/<uuid:action_id>", remediation.ActionDetail.as_view(), name="v1-remediation-detail"),
    path("remediation/<uuid:action_id>/start", remediation.ActionStart.as_view(), name="v1-remediation-start"),
    path("remediation/<uuid:action_id>/evidence", remediation.ActionEvidence.as_view(), name="v1-remediation-evidence"),
    path("remediation/<uuid:action_id>/evidence/<uuid:evidence_id>", remediation.ActionEvidenceFile.as_view()),
    path("remediation/<uuid:action_id>/review", remediation.ActionReview.as_view(), name="v1-remediation-review"),
    path("notifications", monitoring.NotificationList.as_view(), name="v1-notifications"),
    path("notifications/read-all", monitoring.NotificationReadAll.as_view(), name="v1-notifications-read-all"),
    path(
        "notifications/<uuid:notification_id>/read", monitoring.NotificationRead.as_view(), name="v1-notification-read"
    ),
    path("monitoring/checks", monitoring.MonitoringChecks.as_view(), name="v1-monitoring-checks"),
    path("ai/chat", assistant.AssistantChat.as_view(), name="v1-ai-chat"),
    path("ai/runs", assistant.AgentRunList.as_view(), name="v1-ai-runs"),
    path("ai/runs/<uuid:run_id>/trace", assistant.AgentRunTrace.as_view(), name="v1-ai-run-trace"),
    path("controls/rcm", controls.ControlMatrix.as_view(), name="v1-control-matrix"),
    path("controls/<uuid:control_id>/tests", controls.ControlTests.as_view(), name="v1-control-tests"),
]
