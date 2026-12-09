import { CheckCircle2, CornerUpLeft, Send } from 'lucide-react';
import type { FindingDecision } from '../../api/detection';
import { formatDateTime } from '../../lib/format';
import { DECISION_LABELS, FINDING_STATUS_LABELS, ROLE_LABELS } from './labels';

const ICONS = { submitted: Send, approved: CheckCircle2, returned: CornerUpLeft };
const ICON_TONE = {
  submitted: 'text-primary',
  approved: 'text-risk-low',
  returned: 'text-risk-medium',
};

function citation(decision: FindingDecision) {
  if (!decision.policyVersion?.label) return null;
  const clause = decision.clauseCode ? `clause ${decision.clauseCode}, ` : '';
  const source = decision.citationSource === 'ai_draft'
    ? decision.quoteVerified ? 'verified AI draft' : 'unverified AI draft'
    : 'rule mapping';
  return `${decision.policyVersion.title ?? 'Policy'} ${decision.policyVersion.label} (${clause}${source})`;
}

export function ReviewTimeline({ decisions }: { decisions: FindingDecision[] }) {
  return (
    <section aria-labelledby="history-title" className="flex flex-col gap-3">
      <h2 id="history-title" className="text-lg font-semibold tracking-tight">Review history</h2>
      {decisions.length === 0 ? (
        <p className="rounded-lg border border-border bg-card px-5 py-4 text-sm text-muted-foreground">
          No decisions yet. Each submission, approval and return is recorded here with the evidence and policy version
          it relied on.
        </p>
      ) : (
        <ol aria-label="Review history" className="flex flex-col rounded-lg border border-border bg-card">
          {decisions.map(decision => {
            const Icon = ICONS[decision.action];
            const cited = citation(decision);
            return (
              <li key={decision.id} className="flex gap-3 border-b border-border px-5 py-4 last:border-b-0">
                <Icon aria-hidden="true" className={`mt-0.5 size-4 shrink-0 ${ICON_TONE[decision.action]}`} />
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <p className="text-sm font-medium">
                      {DECISION_LABELS[decision.action]}
                      {decision.outcome && (
                        <span className="text-muted-foreground"> · {FINDING_STATUS_LABELS[decision.outcome]}</span>
                      )}
                    </p>
                    <time dateTime={decision.createdAt} className="text-xs text-muted-foreground">
                      {formatDateTime(decision.createdAt)}
                    </time>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {decision.actor.name}, {ROLE_LABELS[decision.actor.role] ?? decision.actor.role}
                  </p>
                  {decision.comment && (
                    <p className="text-sm leading-relaxed text-pretty">{decision.comment}</p>
                  )}
                  <p className="text-xs text-muted-foreground">
                    Snapshot of {decision.evidenceCount} evidence record{decision.evidenceCount === 1 ? '' : 's'}
                    {cited ? ` · ${cited}` : ' · no policy clause cited'}
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
