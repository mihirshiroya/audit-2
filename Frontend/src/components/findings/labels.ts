import type { FindingStatus, Severity } from '../../api/detection';

export const FINDING_FILTER_KEYS = ['search', 'engagement', 'rule', 'severity', 'status', 'department'] as const;
export type FindingFilterKey = (typeof FINDING_FILTER_KEYS)[number];

export const SEVERITY_LABELS: Record<Severity, string> = { high: 'High', medium: 'Medium', low: 'Low' };
export const SEVERITY_TONE = { high: 'danger', medium: 'warning', low: 'success' } as const;

export const FINDING_STATUS_LABELS: Record<FindingStatus, string> = {
  open: 'Open',
  under_review: 'Under review',
  evidence_requested: 'Evidence requested',
  confirmed_exception: 'Confirmed exception',
  false_positive: 'False positive',
  escalated: 'Escalated',
  closed: 'Closed',
};

export const FINDING_STATUS_TONE = {
  open: 'info',
  under_review: 'warning',
  evidence_requested: 'warning',
  confirmed_exception: 'danger',
  false_positive: 'neutral',
  escalated: 'danger',
  closed: 'neutral',
} as const;
