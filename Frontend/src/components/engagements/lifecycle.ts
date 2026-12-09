import type { EngagementStatus } from '../../api/audits';

export const LIFECYCLE: { status: EngagementStatus; label: string; summary: string }[] = [
  { status: 'planning', label: 'Planning', summary: 'Scope, period and team agreed.' },
  { status: 'data_collection', label: 'Data collection', summary: 'Ledgers and masters requested and loaded.' },
  { status: 'analysis', label: 'Analysis', summary: 'Detection rules run on the data.' },
  { status: 'investigation', label: 'Investigation', summary: 'Exceptions traced to evidence.' },
  { status: 'management_review', label: 'Management review', summary: 'Findings reviewed and approved.' },
  { status: 'remediation', label: 'Remediation', summary: 'Owners close corrective actions.' },
  { status: 'reporting', label: 'Reporting', summary: 'The report is issued.' },
];

export const STATUS_LABELS = Object.fromEntries(LIFECYCLE.map(stage => [stage.status, stage.label])) as Record<EngagementStatus, string>;

export const isEngagementStatus = (value: string | undefined): value is EngagementStatus =>
  LIFECYCLE.some(stage => stage.status === value);

export const stageIndex = (status: EngagementStatus) => LIFECYCLE.findIndex(stage => stage.status === status);

const dateFormat = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

export const formatDate = (value: string) => dateFormat.format(new Date(`${value}T00:00:00`));

export const formatPeriod = (start: string, end: string) => `${formatDate(start)} – ${formatDate(end)}`;
