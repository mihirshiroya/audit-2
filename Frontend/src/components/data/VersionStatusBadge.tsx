import type { DatasetVersionStatus } from '../../api/datasets';
import { StatusBadge } from '../workspace/StatusBadge';

const STATUS: Record<DatasetVersionStatus, { label: string; tone: 'neutral' | 'info' | 'success' | 'danger' }> = {
  uploaded: { label: 'Needs validation', tone: 'neutral' },
  validated: { label: 'Validated', tone: 'info' },
  rejected: { label: 'Rejected', tone: 'danger' },
  loaded: { label: 'Loaded', tone: 'success' },
};

export function VersionStatusBadge({ status }: { status: DatasetVersionStatus }) {
  const { label, tone } = STATUS[status] ?? STATUS.uploaded;
  return <StatusBadge tone={tone}>{label}</StatusBadge>;
}
