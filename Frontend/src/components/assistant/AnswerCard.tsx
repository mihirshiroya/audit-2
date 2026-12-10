import { Database, FileText, TriangleAlert, Workflow } from 'lucide-react';
import { Fragment } from 'react';
import { Link } from 'react-router-dom';
import type { AgentRun, Citation } from '../../api/assistant';
import { formatDateTime } from '../../lib/format';
import { ClauseText } from '../policies/ClauseText';
import { StatusBadge } from '../workspace/StatusBadge';

const AI_STATUS: Record<AgentRun['aiStatus'], { label: string; tone: 'neutral' | 'success' | 'warning' }> = {
  ok: { label: 'Gemini draft', tone: 'success' },
  disabled: { label: 'AI disabled · data summary', tone: 'neutral' },
  unavailable: { label: 'AI unavailable · data summary', tone: 'warning' },
  quota_exceeded: { label: 'AI quota reached · data summary', tone: 'warning' },
};

const MARKER = /\[(S\d{1,2})\]/g;

function AnswerText({ text, citations }: { text: string; citations: Citation[] }) {
  const known = new Set(citations.map(citation => citation.id));
  const parts = text.split(MARKER);
  return (
    <p className="whitespace-pre-wrap text-sm leading-relaxed text-foreground">
      {parts.map((part, index) => index % 2 === 1 && known.has(part)
        ? <a key={index} href={`#cite-${part}`} className="mx-0.5 rounded-sm bg-primary/10 px-1 font-mono text-xs text-primary hover:underline">{part}</a>
        : <Fragment key={index}>{part}</Fragment>)}
    </p>
  );
}

function CitationItem({ citation, runId }: { citation: Citation; runId: string }) {
  const Icon = citation.kind === 'policy' ? FileText : Database;
  return (
    <li id={`cite-${citation.id}`} className="grid gap-2 rounded-md border border-border bg-background p-3 target:ring-2 target:ring-ring">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-mono text-xs text-primary">{citation.id}</span>
        <Icon aria-hidden="true" className="size-4 text-muted-foreground" />
        {citation.link
          ? <Link to={citation.link} className="font-medium text-primary underline-offset-4 hover:underline">{citation.label}</Link>
          : <span className="font-medium">{citation.label}</span>}
      </div>
      {citation.kind === 'policy' ? (
        <div className="grid gap-1">
          <p className="text-xs text-muted-foreground">Clause {citation.clauseId} · {citation.title} · {citation.policyVersion}</p>
          <ClauseText text={citation.text} quote={citation.quote} />
        </div>
      ) : (
        <p className="font-mono text-xs text-muted-foreground">
          {citation.tool}({Object.entries(citation.arguments).map(([key, value]) => `${key}=${value}`).join(', ')})
          <span className="sr-only"> from run {runId}</span>
        </p>
      )}
    </li>
  );
}

export function AnswerCard({ run }: { run: AgentRun }) {
  const status = AI_STATUS[run.aiStatus];
  return (
    <article aria-label={`Answer to: ${run.question}`} className="grid gap-4 rounded-lg border border-border bg-card p-5">
      <header className="grid gap-2">
        <p className="text-pretty font-semibold">{run.question}</p>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
          {run.needsReview && <StatusBadge tone="warning">Needs review</StatusBadge>}
          <span>{formatDateTime(run.createdAt)} · {run.latencyMs} ms{run.model ? ` · ${run.model}` : ''}</span>
          <Link to={`/assistant/runs/${run.id}`} className="inline-flex items-center gap-1 font-medium text-primary underline-offset-4 hover:underline">
            <Workflow aria-hidden="true" className="size-3.5" /> View trace
          </Link>
        </div>
      </header>
      {run.status === 'failed'
        ? <p role="alert" className="text-sm text-destructive">The assistant could not finish this run ({run.error ?? 'unknown error'}).</p>
        : <AnswerText text={run.answer} citations={run.citations} />}
      {run.reviewReasons.length > 0 && (
        <ul className="grid gap-1 rounded-md bg-risk-medium/10 p-3 text-sm text-risk-medium">
          {run.reviewReasons.map(reason => (
            <li key={reason.code + reason.message} className="flex gap-2">
              <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />{reason.message}
            </li>
          ))}
        </ul>
      )}
      {run.citations.length > 0 && (
        <section aria-label="Sources" className="grid gap-2">
          <h3 className="font-mono text-[11px] tracking-[0.12em] text-muted-foreground uppercase">Sources</h3>
          <ol className="grid gap-2">{run.citations.map(citation => <CitationItem key={citation.id} citation={citation} runId={run.id} />)}</ol>
        </section>
      )}
    </article>
  );
}
