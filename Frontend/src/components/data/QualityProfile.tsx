import { CircleAlert, CircleCheck } from 'lucide-react';
import type { QualityProfile as Profile } from '../../api/datasets';
import { formatCount, formatDay } from '../../lib/format';

const MAX_SHOWN = 100;

function Stat({ label, value, tone }: { label: string; value: string; tone?: 'danger' | 'success' }) {
  const color = tone === 'danger' ? 'text-risk-high' : tone === 'success' ? 'text-risk-low' : 'text-foreground';
  return (
    <div className="flex flex-col gap-1 px-5 py-4">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={`text-xl font-semibold tabular-nums ${color}`}>{value}</dd>
    </div>
  );
}

export function QualityProfile({ profile }: { profile: Profile }) {
  const files = Object.entries(profile.files);
  const reasons = Object.entries(profile.reasonCounts).sort((a, b) => b[1] - a[1]);
  const currencies = Object.entries(profile.currencies).map(([code, count]) => `${code} ${formatCount(count)}`).join(', ');
  const passed = profile.structuralErrors.length === 0;

  return (
    <section aria-labelledby="profile-title" className="flex flex-col gap-4">
      <h2 id="profile-title" className="text-lg font-semibold tracking-tight">Quality profile</h2>

      {passed ? (
        <p role="status" className="flex items-center gap-2 rounded-md border border-risk-low/25 bg-risk-low/5 px-4 py-3 text-sm text-risk-low">
          <CircleCheck className="size-4 shrink-0" aria-hidden="true" />
          Structural checks passed. Accepted rows were loaded; rejected rows were skipped.
        </p>
      ) : (
        <div role="alert" className="rounded-md border border-risk-high/25 bg-risk-high/5 px-4 py-3 text-sm text-risk-high">
          <p className="flex items-center gap-2 font-semibold"><CircleAlert className="size-4" aria-hidden="true" /> Nothing was loaded</p>
          <ul className="mt-1 list-disc pl-6 leading-relaxed">
            {profile.structuralErrors.map(error => <li key={error}>{error}</li>)}
          </ul>
        </div>
      )}

      <dl className="grid grid-cols-2 divide-x divide-y divide-border rounded-lg border border-border bg-card sm:grid-cols-4 sm:divide-y-0">
        <Stat label="Rows checked" value={formatCount(profile.totals.rows)} />
        <Stat label="Accepted" value={formatCount(profile.totals.accepted)} tone="success" />
        <Stat label="Rejected" value={formatCount(profile.totals.rejected)} tone={profile.totals.rejected ? 'danger' : undefined} />
        <Stat
          label="Posting dates"
          value={profile.dateRange ? `${formatDay(profile.dateRange.from)} – ${formatDay(profile.dateRange.to)}` : '—'}
        />
      </dl>
      {currencies && <p className="text-xs text-muted-foreground">Transaction currencies: <span className="tabular-nums">{currencies}</span></p>}

      {files.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-border bg-card">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Rows by file</caption>
            <thead className="bg-muted/65 text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-5 py-2.5 font-semibold">File</th>
                <th scope="col" className="px-5 py-2.5 text-right font-semibold">Rows</th>
                <th scope="col" className="px-5 py-2.5 text-right font-semibold">Accepted</th>
                <th scope="col" className="px-5 py-2.5 text-right font-semibold">Rejected</th>
                <th scope="col" className="px-5 py-2.5 font-semibold">Empty values</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {files.map(([kind, stats]) => {
                const nulls = Object.entries(stats.nullCounts).filter(([, count]) => count > 0);
                return (
                  <tr key={kind}>
                    <th scope="row" className="px-5 py-2.5 font-mono text-xs font-normal">{kind}.csv</th>
                    <td className="px-5 py-2.5 text-right tabular-nums">{formatCount(stats.rows)}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums">{formatCount(stats.accepted)}</td>
                    <td className={`px-5 py-2.5 text-right tabular-nums ${stats.rejected ? 'font-semibold text-risk-high' : ''}`}>
                      {formatCount(stats.rejected)}
                    </td>
                    <td className="px-5 py-2.5 text-xs text-muted-foreground">
                      {nulls.length ? nulls.map(([column, count]) => `${column} ${count}`).join(', ') : 'None'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {reasons.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,16rem)_minmax(0,1fr)]">
          <div className="rounded-lg border border-border bg-card p-4">
            <h3 className="text-sm font-semibold">Rejection reasons</h3>
            <ul className="mt-3 flex flex-col gap-2 text-sm">
              {reasons.map(([reason, count]) => (
                <li key={reason} className="flex justify-between gap-3">
                  <span className="text-muted-foreground">{reason}</span>
                  <span className="font-semibold tabular-nums">{formatCount(count)}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full text-left text-sm">
              <caption className="px-5 pt-4 pb-2 text-left text-sm font-semibold">Rejected rows</caption>
              <thead className="bg-muted/65 text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-5 py-2.5 font-semibold">File</th>
                  <th scope="col" className="px-5 py-2.5 text-right font-semibold">Line</th>
                  <th scope="col" className="px-5 py-2.5 font-semibold">Column</th>
                  <th scope="col" className="px-5 py-2.5 font-semibold">Value (masked)</th>
                  <th scope="col" className="px-5 py-2.5 font-semibold">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {profile.rejectedRows.slice(0, MAX_SHOWN).map(row => (
                  <tr key={`${row.kind}-${row.row}-${row.column}`}>
                    <td className="px-5 py-2 font-mono text-xs">{row.kind}</td>
                    <td className="px-5 py-2 text-right tabular-nums">{row.row}</td>
                    <td className="px-5 py-2 font-mono text-xs">{row.column}</td>
                    <td className="max-w-48 truncate px-5 py-2 font-mono text-xs text-muted-foreground">{row.value || '(empty)'}</td>
                    <td className="px-5 py-2">{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {(profile.rejectedRows.length > MAX_SHOWN || profile.rejectedRowsTruncated) && (
              <p className="border-t border-border px-5 py-3 text-xs text-muted-foreground">
                Showing the first {Math.min(MAX_SHOWN, profile.rejectedRows.length)} of {formatCount(profile.totals.rejected)} rejected rows.
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
