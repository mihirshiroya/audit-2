import type { DetectionRule } from '../../api/detection';

const humanize = (key: string) => key.replace(/_/g, ' ').replace(/^\w/, char => char.toUpperCase());

function formatThreshold(value: unknown) {
  if (Array.isArray(value)) return value.join(', ');
  if (typeof value === 'number' && value >= 1000) return `₹${value.toLocaleString('en-IN')}`;
  return String(value);
}

export function RuleCard({ rule, thresholds }: { rule: DetectionRule; thresholds: Record<string, unknown> }) {
  const entries = Object.entries(Object.keys(thresholds).length ? thresholds : rule.thresholds);
  return (
    <section aria-labelledby="rule-title" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <div>
        <p className="font-mono text-xs text-muted-foreground">{rule.code} · version {rule.version}</p>
        <h2 id="rule-title" className="mt-1 text-base font-semibold">{rule.name}</h2>
        {rule.description && <p className="mt-2 text-sm leading-relaxed text-muted-foreground text-pretty">{rule.description}</p>}
      </div>
      <dl className="divide-y divide-border border-y border-border text-sm">
        <div className="flex justify-between gap-4 py-2">
          <dt className="text-muted-foreground">Policy clause</dt>
          <dd className="font-mono font-medium">{rule.policyClause || '—'}</dd>
        </div>
        <div className="flex justify-between gap-4 py-2">
          <dt className="text-muted-foreground">Control</dt>
          <dd className="font-mono font-medium">{rule.controlId || '—'}</dd>
        </div>
        <div className="flex justify-between gap-4 py-2">
          <dt className="text-muted-foreground">Human review</dt>
          <dd className="font-medium">{rule.requiresHumanReview ? 'Required' : 'Optional'}</dd>
        </div>
      </dl>
      <div>
        <h3 className="text-xs font-semibold text-muted-foreground">Thresholds used</h3>
        {entries.length ? (
          <dl className="mt-2 flex flex-col gap-1.5 text-sm">
            {entries.map(([key, value]) => (
              <div key={key} className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{humanize(key)}</dt>
                <dd className="text-right font-medium tabular-nums">{formatThreshold(value)}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="mt-2 text-sm text-muted-foreground">This rule has no numeric thresholds.</p>
        )}
      </div>
    </section>
  );
}
