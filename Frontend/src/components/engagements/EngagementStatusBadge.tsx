import type { EngagementStatus } from '../../api/audits';
import { StatusBadge } from '../workspace/StatusBadge';
import { STATUS_LABELS } from './lifecycle';

export function EngagementStatusBadge({ status }: { status: EngagementStatus }) {
  const tone = status === 'planning' ? 'neutral' : status === 'reporting' ? 'success' : 'info';
  return <StatusBadge tone={tone}>{STATUS_LABELS[status]}</StatusBadge>;
}
