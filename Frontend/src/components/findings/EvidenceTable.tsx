import { Fragment, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { FindingEvidence } from '../../api/detection';
import { formatMoney } from '../../lib/format';
import { StatusBadge } from '../workspace/StatusBadge';

const ROLE_LABELS = { flagged: 'Flagged', related: 'Related', reference: 'Reference' } as const;
const ROLE_TONE = { flagged: 'danger', related: 'info', reference: 'neutral' } as const;

const humanize = (key: string) => key.replace(/_/g, ' ').replace(/^\w/, char => char.toUpperCase());

function formatValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return String(value);
}

interface EvidenceTableProps {
  evidence: FindingEvidence[];
  onOpenTransaction: (id: string) => void;
}

export function EvidenceTable({ evidence, onOpenTransaction }: EvidenceTableProps) {
  const [expanded, setExpanded] = useState<string | null>(null);

  return (
    <div className="overflow-x-auto rounded-lg border border-border bg-card">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Evidence</caption>
        <thead className="bg-muted/65 text-xs text-muted-foreground">
          <tr className="border-b border-border">
            <th scope="col" className="w-8 px-3 py-3"><span className="sr-only">Details</span></th>
            <th scope="col" className="px-3 py-3 font-semibold">Record</th>
            <th scope="col" className="px-3 py-3 font-semibold">What it shows</th>
            <th scope="col" className="px-3 py-3 text-right font-semibold">Amount</th>
            <th scope="col" className="px-3 py-3 text-right font-semibold">Exposure</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {evidence.map(item => {
            const open = expanded === item.id;
            const fields = Object.entries(item.data);
            return (
              <Fragment key={item.id}>
                <tr className="hover:bg-muted/45">
                  <td className="px-3 py-2.5">
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-label={`${open ? 'Hide' : 'Show'} fields for ${item.entityCode}`}
                      onClick={() => setExpanded(open ? null : item.id)}
                      className="grid size-7 place-items-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
                    >
                      {open ? <ChevronDown aria-hidden="true" className="size-4" /> : <ChevronRight aria-hidden="true" className="size-4" />}
                    </button>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5">
                    <div className="flex flex-col items-start gap-1">
                      <span className="flex items-center gap-2">
                        <StatusBadge tone={ROLE_TONE[item.role]}>{ROLE_LABELS[item.role]}</StatusBadge>
                        <span className="text-xs text-muted-foreground">{humanize(item.entityType)}</span>
                      </span>
                      {item.transactionId ? (
                        <button
                          type="button"
                          onClick={() => onOpenTransaction(item.transactionId!)}
                          className="font-mono text-xs font-medium text-primary underline-offset-4 hover:underline"
                        >
                          {item.entityCode}
                        </button>
                      ) : (
                        <span className="font-mono text-xs">{item.entityCode}</span>
                      )}
                    </div>
                  </td>
                  <td className="min-w-40 px-3 py-2.5 text-muted-foreground">{item.label}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{formatMoney(item.amount)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">
                    {Number(item.exposure) > 0 ? formatMoney(item.exposure) : '—'}
                  </td>
                </tr>
                {open && (
                  <tr className="bg-muted/30">
                    <td />
                    <td colSpan={4} className="px-3 pb-4 pt-1">
                      <dl className="grid gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2">
                        {fields.map(([key, value]) => (
                          <div key={key} className="flex justify-between gap-4 border-b border-border/60 py-1">
                            <dt className="text-muted-foreground">{humanize(key)}</dt>
                            <dd className="break-all text-right font-medium">{formatValue(value)}</dd>
                          </div>
                        ))}
                      </dl>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
