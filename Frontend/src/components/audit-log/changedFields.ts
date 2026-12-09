import type { AuditEvent } from '../../api/audits';

type Snapshot = Record<string, unknown>;

export const isSnapshot = (value: unknown): value is Snapshot =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const FIELD_LABELS: Record<string, string> = {
  name: 'Name',
  department: 'Department',
  process: 'Process',
  periodStart: 'Period start',
  periodEnd: 'Period end',
  objectives: 'Objectives',
  auditors: 'Auditors',
  policyVersions: 'Policy versions',
  status: 'Stage',
};

export function changedFields(event: AuditEvent) {
  const before = isSnapshot(event.before) ? event.before : {};
  const after = isSnapshot(event.after) ? event.after : {};
  return [...new Set([...Object.keys(before), ...Object.keys(after)])].map(field => ({
    field,
    label: FIELD_LABELS[field] ?? field,
    before: event.before === null ? undefined : before[field],
    after: after[field],
  }));
}
