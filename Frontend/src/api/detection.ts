import api from './config';

type Envelope<T> = { success: boolean; message: string; data: T };
type Page<T> = {
  success: boolean;
  data: T[];
  pagination: { page: number; pageSize: number; total: number; totalPages: number };
};
type Ref<Extra> = ({ id: string } & Extra) | null;

export type Severity = 'high' | 'medium' | 'low';
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed';
export type FindingStatus =
  | 'open' | 'under_review' | 'submitted' | 'evidence_requested' | 'confirmed_exception' | 'false_positive'
  | 'escalated' | 'closed';
export type ReviewAction = 'submit' | 'approve' | 'return';
export type ReviewOutcome = 'confirmed_exception' | 'false_positive' | 'escalated';

export interface FindingDecision {
  id: string;
  action: 'submitted' | 'approved' | 'returned';
  actor: { id: string; name: string; role: string };
  fromStatus: FindingStatus;
  toStatus: FindingStatus;
  outcome: ReviewOutcome | null;
  comment: string;
  policyVersion: { id: string | null; label: string | null; title: string | null } | null;
  clauseCode: string | null;
  citationSource: 'ai_draft' | 'rule_mapping' | null;
  quoteVerified: boolean;
  evidenceCount: number;
  createdAt: string;
}

export interface FindingDecisionInput {
  action: ReviewAction;
  comment: string;
  outcome?: ReviewOutcome;
}

export interface RunExecution {
  rule: string;
  ruleVersion: number;
  name: string;
  status: 'completed' | 'failed' | 'skipped';
  hits: number;
  newFindings: number;
  durationMs: number;
  error: string;
}

export interface AuditRun {
  id: string;
  number: number;
  engagementId: string;
  status: RunStatus;
  progress: number;
  datasetVersion: { id: string; label: string };
  ruleVersions: Record<string, number>;
  modelVersion: string;
  summary: { findings?: number; newFindings?: number; hits?: number; failedRules?: number; transactions?: number };
  error: string;
  startedBy: { id: string; name: string } | null;
  createdAt: string;
  startedAt: string | null;
  finishedAt: string | null;
  executions?: RunExecution[];
}

export interface DetectionRule {
  id: string;
  code: string;
  version: number;
  name: string;
  category: string;
  description: string;
  severity: Severity;
  enabled: boolean;
  thresholds: Record<string, unknown>;
  conditions: unknown[];
  policyClause: string;
  controlId: string;
  requiresHumanReview: boolean;
}

export interface FindingRow {
  id: string;
  rule: { code: string; version: number; name: string };
  title: string;
  severity: Severity;
  riskScore: number;
  status: FindingStatus;
  requiresHumanReview: boolean;
  amount: string;
  exposure: string;
  occurredOn: string | null;
  department: Ref<{ code: string; name: string }>;
  vendor: Ref<{ code: string; name: string }>;
  engagement: Ref<{ name: string }>;
  createdAt: string;
  updatedAt: string;
}

export interface FindingEvidence {
  id: string;
  role: 'flagged' | 'related' | 'reference';
  entityType: string;
  entityCode: string;
  transactionId: string | null;
  label: string;
  amount: string | null;
  exposure: string;
  data: Record<string, unknown>;
}

export interface MlContribution {
  feature: string;
  label: string;
  value: number;
  contribution: number;
}

export interface MlScore {
  modelVersion: string;
  riskScore: number;
  band: 'high' | 'medium' | 'low';
  xgbProbability: number;
  isolationScore: number;
  ruleScore: number;
  threshold: number;
  explanation: { baseline: number; outputScale: string; top: MlContribution[] };
}

export interface FindingDetail extends Omit<FindingRow, 'rule'> {
  summary: string;
  rule: DetectionRule;
  thresholds: Record<string, unknown>;
  fingerprint: string;
  reviewNote: string;
  reviewedBy: { id: string; name: string } | null;
  reviewedAt: string | null;
  datasetVersion: { id: string; label: string };
  firstRun: { id: string; number: number };
  lastRun: { id: string; number: number };
  primaryTransactionId: string | null;
  mlScore: MlScore | null;
  evidence: FindingEvidence[];
  decisions: FindingDecision[];
  availableActions: ReviewAction[];
}

export interface FindingFilterOptions {
  rules: { code: string; name: string }[];
  departments: { id: string; code: string; name: string }[];
  engagements: { id: string; name: string }[];
  severities: Severity[];
  statuses: { value: FindingStatus; label: string }[];
}

export interface FindingListParams {
  page: number;
  pageSize: number;
  ordering?: string;
  engagement?: string;
  department?: string;
  rule?: string;
  control?: string;
  severity?: string;
  status?: string;
  search?: string;
}

export interface FindingReview {
  status?: 'open' | 'under_review';
  reviewNote?: string;
}

export interface DashboardTrendPoint {
  month: string;
  auditedCount: number;
  auditedAmount: string;
  flaggedCount: number;
  flaggedAmount: string;
  exposure: string;
}

export interface DashboardDepartment {
  id: string;
  code: string;
  name: string;
  transactions: number;
  auditedAmount: string;
  flaggedTransactions: number;
  flagRate: number;
  exposure: string;
  findings: number;
  highFindings: number;
}

export interface DashboardData {
  datasetVersion: { id: string; label: string } | null;
  auditedVolume?: { count: number; amount: string };
  flaggedVolume?: { count: number; amount: string; rate: number };
  potentialExposure?: { amount: string; grossAmount: string };
  findings?: {
    total: number;
    bySeverity: Record<Severity, number>;
    byStatus: Partial<Record<FindingStatus, number>>;
    byRule: { rule: string; name: string; findings: number; exposure: string }[];
  };
  trend?: DashboardTrendPoint[];
  riskByDepartment?: DashboardDepartment[];
  latestRun?: { id: string; number: number; engagementId: string; engagementName: string; finishedAt: string } | null;
}

export const detectionApi = {
  runs: async (engagementId: string, signal?: AbortSignal) =>
    (await api.get<Envelope<AuditRun[]>>(`/v1/audits/${encodeURIComponent(engagementId)}/runs`, { signal })).data.data,

  startRun: async (engagementId: string, datasetVersionId?: string) =>
    (await api.post<Envelope<AuditRun>>(
      `/v1/audits/${encodeURIComponent(engagementId)}/runs`,
      datasetVersionId ? { datasetVersionId } : {},
    )).data.data,

  run: async (runId: string, signal?: AbortSignal) =>
    (await api.get<Envelope<AuditRun>>(`/v1/runs/${encodeURIComponent(runId)}`, { signal })).data.data,

  findings: async (params: FindingListParams, signal?: AbortSignal) =>
    (await api.get<Page<FindingRow>>('/v1/findings', { params, signal })).data,

  findingFilters: async (signal?: AbortSignal) =>
    (await api.get<Envelope<FindingFilterOptions>>('/v1/findings/filters', { signal })).data.data,

  finding: async (id: string, signal?: AbortSignal) =>
    (await api.get<Envelope<FindingDetail>>(`/v1/findings/${encodeURIComponent(id)}`, { signal })).data.data,

  reviewFinding: async (id: string, review: FindingReview) =>
    (await api.patch<Envelope<FindingDetail>>(`/v1/findings/${encodeURIComponent(id)}`, review)).data.data,

  decideFinding: async (id: string, decision: FindingDecisionInput) => {
    const response = await api.post<Envelope<FindingDetail>>(
      `/v1/findings/${encodeURIComponent(id)}/review`, decision,
    );
    return { message: response.data.message, finding: response.data.data };
  },

  dashboard: async (signal?: AbortSignal) =>
    (await api.get<Envelope<DashboardData>>('/v1/dashboard', { signal })).data.data,
};
