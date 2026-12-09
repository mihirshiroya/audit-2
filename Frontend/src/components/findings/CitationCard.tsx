import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CircleAlert, FileText, Sparkles, TriangleAlert } from 'lucide-react';
import { toast } from 'react-toastify';
import { apiErrorMessage } from '../../api/errors';
import { assessmentsApi, type FindingAssessments, type PolicyAssessment } from '../../api/policies';
import { queryKeys } from '../../api/queryKeys';
import { formatDateTime, formatDay } from '../../lib/format';
import { ClauseText } from '../policies/ClauseText';
import { AI_STATUS_LABELS, VERDICT_LABELS, VERDICT_TONE, effectiveRange } from '../policies/quote';
import { Button } from '../primitives/button';
import { ErrorState } from '../workspace/Feedback';
import { StatusBadge } from '../workspace/StatusBadge';

type Clause = FindingAssessments['applicableClauses'][number];

function ClauseSource({ title, label, clauseId, page, from, to }: {
  title: string; label: string; clauseId: string; page: number | null; from: string; to: string | null;
}) {
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
      <FileText className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="font-medium text-foreground">{title} v{label}</span>
      <span aria-hidden="true">·</span>
      <span className="font-mono">Clause {clauseId}</span>
      {page != null && <><span aria-hidden="true">·</span><span>Page {page}</span></>}
      <span aria-hidden="true">·</span>
      <span>In force {effectiveRange(from, to, formatDay)}</span>
    </p>
  );
}

function ApplicableClause({ clause }: { clause: Clause }) {
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border bg-background px-4 py-3">
      <ClauseSource
        title={clause.policyVersion.policyTitle}
        label={clause.policyVersion.label}
        clauseId={clause.clauseId}
        page={clause.page}
        from={clause.policyVersion.effectiveFrom}
        to={clause.policyVersion.effectiveTo}
      />
      <ClauseText text={clause.text} />
    </div>
  );
}

function StatusNotice({ assessment }: { assessment: PolicyAssessment }) {
  return (
    <div role="status" className="flex gap-3 rounded-md border border-risk-medium/30 bg-risk-medium/5 px-4 py-3 text-sm">
      <CircleAlert className="mt-0.5 size-4 shrink-0 text-risk-medium" aria-hidden="true" />
      <div>
        <p className="font-semibold text-foreground">{AI_STATUS_LABELS[assessment.aiStatus]}</p>
        <p className="mt-0.5 leading-relaxed text-muted-foreground">
          {assessment.message} The finding and its evidence can still be reviewed without AI.
        </p>
      </div>
    </div>
  );
}

function Draft({ assessment }: { assessment: PolicyAssessment }) {
  const { clause, policyVersion } = assessment;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        {assessment.verdict && (
          <StatusBadge tone={VERDICT_TONE[assessment.verdict]}>{VERDICT_LABELS[assessment.verdict]}</StatusBadge>
        )}
        {assessment.confidence != null && (
          <span className="text-xs text-muted-foreground">
            Confidence <span className="font-medium tabular-nums text-foreground">{Math.round(assessment.confidence * 100)}%</span>
          </span>
        )}
        {clause && (
          <StatusBadge tone={assessment.quoteVerified ? 'success' : 'danger'}>
            {assessment.quoteVerified ? 'Quote verified' : 'Quote not verified'}
          </StatusBadge>
        )}
      </div>

      {clause && policyVersion ? (
        <figure className="flex flex-col gap-2 rounded-md border border-border bg-background px-4 py-3">
          <figcaption>
            <ClauseSource
              title={policyVersion.policyTitle}
              label={policyVersion.label}
              clauseId={clause.clauseId}
              page={clause.page}
              from={policyVersion.effectiveFrom}
              to={policyVersion.effectiveTo}
            />
          </figcaption>
          <blockquote>
            <ClauseText text={clause.text} quote={assessment.quoteVerified ? assessment.quote : null} />
          </blockquote>
        </figure>
      ) : assessment.clauseCode ? (
        <p className="text-sm text-muted-foreground">
          The draft cites clause <span className="font-mono">{assessment.clauseCode}</span>, which is not one of the clauses provided.
        </p>
      ) : null}

      {assessment.quote && !assessment.quoteVerified && (
        <div className="rounded-md border border-risk-high/25 bg-risk-high/5 px-4 py-3 text-sm">
          <p className="font-semibold text-risk-high">Unverified quotation. Do not cite it.</p>
          <p className="mt-1 leading-relaxed text-muted-foreground">&ldquo;{assessment.quote}&rdquo;</p>
        </div>
      )}

      {assessment.reasoning && (
        <div>
          <h3 className="text-xs font-semibold text-muted-foreground">Draft reasoning</h3>
          <p className="mt-1 text-sm leading-relaxed text-pretty">{assessment.reasoning}</p>
        </div>
      )}

      {assessment.reviewReasons.length > 0 && (
        <div className="flex gap-3 rounded-md border border-risk-medium/30 bg-risk-medium/5 px-4 py-3">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-risk-medium" aria-hidden="true" />
          <div className="text-sm">
            <p className="font-semibold text-foreground">Look closely before relying on this draft</p>
            <ul className="mt-1 list-disc pl-5 leading-relaxed text-muted-foreground">
              {assessment.reviewReasons.map(reason => <li key={reason.code}>{reason.message}</li>)}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}

export function CitationCard({ findingId }: { findingId: string }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: queryKeys.findings.assessments(findingId),
    queryFn: ({ signal }) => assessmentsApi.forFinding(findingId, signal),
  });

  const draft = useMutation({
    mutationFn: () => assessmentsApi.draft(findingId),
    onSuccess: ({ message, data }) => {
      queryClient.setQueryData(queryKeys.findings.assessments(findingId), data);
      const latest = data.assessments[0];
      if (latest?.aiStatus === 'ok') toast.success(message);
      else toast.warn(message);
    },
    onError: error => toast.error(apiErrorMessage(error, 'The draft could not be created.')),
  });

  if (query.isPending) {
    return (
      <section aria-labelledby="citation-title" className="rounded-lg border border-border bg-card p-5" aria-busy="true">
        <h2 id="citation-title" className="text-lg font-semibold tracking-tight">Policy assessment</h2>
        <div aria-hidden="true" className="mt-4 h-24 rounded bg-muted motion-safe:animate-pulse" />
      </section>
    );
  }
  if (query.isError) {
    return <ErrorState title="Unable to load the policy assessment" onRetry={() => void query.refetch()} />;
  }

  const { ai, applicableClauses, assessments } = query.data;
  const latest = assessments[0];
  const disabled = ai.status === 'disabled';
  const budgetLeft = Math.max(ai.runBudget - ai.runRequestsUsed, 0);

  return (
    <section aria-labelledby="citation-title" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="citation-title" className="text-lg font-semibold tracking-tight">Policy assessment</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Gemini drafts a verdict from masked evidence and the clause in force on the finding date.
          </p>
        </div>
        {latest?.aiStatus === 'ok' && <StatusBadge tone="warning">AI draft — needs review</StatusBadge>}
      </div>

      {disabled && (!latest || latest.aiStatus !== 'disabled') && (
        <p role="status" className="rounded-md bg-muted px-4 py-3 text-sm text-muted-foreground">
          <span className="font-semibold text-foreground">AI disabled.</span> Drafts need a Gemini API key on the server.
          Rules, evidence and review keep working.
        </p>
      )}

      {latest ? (
        latest.aiStatus === 'ok' ? <Draft assessment={latest} /> : <StatusNotice assessment={latest} />
      ) : (
        <p className="text-sm text-muted-foreground">No draft yet.</p>
      )}

      {(!latest || latest.aiStatus !== 'ok' || !latest.clause) && (
        applicableClauses.length ? (
          <div className="flex flex-col gap-2">
            <h3 className="text-xs font-semibold text-muted-foreground">Applicable clause</h3>
            {applicableClauses.filter(clause => clause.source === 'rule_mapping').slice(0, 1).map(clause => (
              <ApplicableClause key={clause.id} clause={clause} />
            ))}
            {!applicableClauses.some(clause => clause.source === 'rule_mapping') && (
              <p className="text-sm text-muted-foreground">The rule&apos;s clause is not in force on this date. Keyword matches only.</p>
            )}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No policy clause in force on the finding date matches this rule.</p>
        )
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
        <p className="text-xs text-muted-foreground">
          {latest
            ? `${latest.createdBy?.name ?? 'Someone'} · ${formatDateTime(latest.createdAt)}${latest.attempts ? ` · ${latest.model}, ${latest.attempts} ${latest.attempts === 1 ? 'call' : 'calls'}` : ''}`
            : `${budgetLeft} of ${ai.runBudget} Gemini requests left for this run`}
        </p>
        <Button
          type="button"
          size="sm"
          variant={latest ? 'outline' : 'default'}
          disabled={disabled || draft.isPending}
          onClick={() => draft.mutate()}
        >
          <Sparkles aria-hidden="true" className="size-4" />
          {draft.isPending ? 'Drafting…' : latest ? 'Draft again' : 'Draft assessment'}
        </Button>
      </div>

      {assessments.length > 1 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-xs font-medium text-muted-foreground hover:text-foreground">
            {assessments.length - 1} earlier {assessments.length === 2 ? 'draft' : 'drafts'}
          </summary>
          <ul className="mt-2 divide-y divide-border rounded-md border border-border">
            {assessments.slice(1).map(item => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs">
                <span className="flex items-center gap-2">
                  {item.aiStatus === 'ok' && item.verdict
                    ? <StatusBadge tone={VERDICT_TONE[item.verdict]}>{VERDICT_LABELS[item.verdict]}</StatusBadge>
                    : <StatusBadge>{AI_STATUS_LABELS[item.aiStatus]}</StatusBadge>}
                  {item.clauseCode && <span className="font-mono">Clause {item.clauseCode}</span>}
                  {item.clause && !item.quoteVerified && <span className="text-risk-high">quote not verified</span>}
                </span>
                <span className="text-muted-foreground">{formatDateTime(item.createdAt)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
