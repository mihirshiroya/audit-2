import type { FindingStatus, ReviewOutcome, Severity } from '../../api/detection';

export const FINDING_FILTER_KEYS = ['search', 'engagement', 'rule', 'severity', 'status', 'department', 'control'] as const;
export type FindingFilterKey = (typeof FINDING_FILTER_KEYS)[number];

export const SEVERITY_LABELS: Record<Severity, string> = { high: 'High', medium: 'Medium', low: 'Low' };
export const SEVERITY_TONE = { high: 'danger', medium: 'warning', low: 'success' } as const;

export const FINDING_STATUS_LABELS: Record<FindingStatus, string> = {
  open: 'Open',
  under_review: 'Under review',
  submitted: 'Awaiting approval',
  evidence_requested: 'Evidence requested',
  confirmed_exception: 'Confirmed exception',
  false_positive: 'False positive',
  escalated: 'Escalated',
  closed: 'Closed',
};

export const REVIEW_OUTCOMES: { value: ReviewOutcome; label: string; hint: string }[] = [
  { value: 'confirmed_exception', label: 'Confirmed exception', hint: 'The evidence shows a real policy breach.' },
  { value: 'false_positive', label: 'False positive', hint: 'The rule fired, but the activity is legitimate.' },
  { value: 'escalated', label: 'Escalate', hint: 'Needs investigation beyond this review.' },
];

export const DECISION_LABELS = {
  submitted: 'Submitted for approval',
  approved: 'Approved',
  returned: 'Returned for rework',
} as const;

export const ROLE_LABELS: Record<string, string> = {
  ADMIN: 'Admin',
  AUDITOR: 'Auditor',
  RISK_MANAGER: 'Risk Manager',
  BUSINESS_OWNER: 'Business Owner',
};

export const FINDING_STATUS_TONE = {
  open: 'info',
  under_review: 'warning',
  submitted: 'info',
  evidence_requested: 'warning',
  confirmed_exception: 'danger',
  false_positive: 'neutral',
  escalated: 'danger',
  closed: 'neutral',
} as const;
