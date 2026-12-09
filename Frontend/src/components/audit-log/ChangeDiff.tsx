import type { AuditEvent, EngagementStatus } from '../../api/audits';
import { STATUS_LABELS, isEngagementStatus } from '../engagements/lifecycle';
import { changedFields, isSnapshot } from './changedFields';

function show(value: unknown, field: string) {
  if (value === undefined || value === null || value === '') return '—';
  if (field === 'status' && isEngagementStatus(String(value))) return STATUS_LABELS[value as EngagementStatus];
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export function ChangeDiff({ event }: { event: AuditEvent }) {
  const fields = changedFields(event);
  const comment = isSnapshot(event.metadata) && typeof event.metadata.comment === 'string' ? event.metadata.comment : '';
  const created = event.before === null;

  return (
    <div className="flex flex-col gap-3">
      <table className="w-full text-left text-xs">
        <caption className="sr-only">Changed fields</caption>
        <thead className="text-muted-foreground">
          <tr>
            <th scope="col" className="w-36 py-1.5 pr-4 font-medium">Field</th>
            {!created && <th scope="col" className="py-1.5 pr-4 font-medium">Before</th>}
            <th scope="col" className="py-1.5 font-medium">{created ? 'Value' : 'After'}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {fields.map(row => (
            <tr key={row.field} className="align-top">
              <th scope="row" className="py-2 pr-4 font-medium text-foreground">{row.label}</th>
              {!created && (
                <td className="py-2 pr-4">
                  <span className="whitespace-pre-wrap break-words font-mono text-risk-high line-through decoration-risk-high/40">{show(row.before, row.field)}</span>
                </td>
              )}
              <td className="py-2">
                <span className="whitespace-pre-wrap break-words font-mono text-risk-low">{show(row.after, row.field)}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {comment && <p className="text-xs text-muted-foreground"><span className="font-medium text-foreground">Note:</span> {comment}</p>}
    </div>
  );
}
