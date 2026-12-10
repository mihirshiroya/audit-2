import { useQuery } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { detectionApi, type FindingDetail as Finding } from '../../api/detection';
import { queryKeys } from '../../api/queryKeys';
import { CitationCard } from '../../components/findings/CitationCard';
import { EvidenceTable } from '../../components/findings/EvidenceTable';
import { FINDING_STATUS_LABELS, FINDING_STATUS_TONE, SEVERITY_LABELS, SEVERITY_TONE } from '../../components/findings/labels';
import { DecisionPanel } from '../../components/findings/DecisionPanel';
import { MlScorePanel } from '../../components/findings/MlScorePanel';
import { ReviewPanel } from '../../components/findings/ReviewPanel';
import { ReviewTimeline } from '../../components/findings/ReviewTimeline';
import { RuleCard } from '../../components/findings/RuleCard';
import { TransactionDetailPanel } from '../../components/transactions/TransactionDetailPanel';
import { Button } from '../../components/primitives/button';
import { DemoDataBanner, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { RiskScore } from '../../components/workspace/RiskScore';
import { SideSheet } from '../../components/workspace/SideSheet';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { useCapabilities } from '../../hooks/useCapabilities';
import { formatDay, formatMoney } from '../../lib/format';

function Facts({ finding }: { finding: Finding }) {
  const rows: [string, ReactNode][] = [
    ['Amount', <span className="tabular-nums">{formatMoney(finding.amount)}</span>],
    ['Potential exposure', <span className="tabular-nums">{formatMoney(finding.exposure)}</span>],
    ['Department', finding.department?.name ?? '—'],
    ['Vendor', finding.vendor ? <Link to={`/vendors/${finding.vendor.id}`} className="text-primary hover:underline">
      {finding.vendor.name} ({finding.vendor.code})
    </Link> : '—'],
    ['Date', formatDay(finding.occurredOn)],
    ['Engagement', finding.engagement
      ? <Link to={`/engagements/${finding.engagement.id}`} className="text-primary underline-offset-4 hover:underline">{finding.engagement.name}</Link>
      : '—'],
    ['Dataset', finding.datasetVersion.label],
    ['Detected', `Run ${finding.firstRun.number}${finding.lastRun.number !== finding.firstRun.number ? `, last seen in run ${finding.lastRun.number}` : ''}`],
  ];
  return (
    <dl className="divide-y divide-border rounded-lg border border-border bg-card text-sm">
      {rows.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-3">
          <dt className="text-muted-foreground">{term}</dt>
          <dd className="text-right font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function FindingDetail() {
  const capabilities = useCapabilities();
  const { id = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const selected = searchParams.get('txn') ?? '';
  const setSelected = (txn?: string) => {
    const next = new URLSearchParams(searchParams);
    if (txn) next.set('txn', txn);
    else next.delete('txn');
    setSearchParams(next, { preventScrollReset: true });
  };

  const finding = useQuery({
    queryKey: queryKeys.findings.detail(id),
    queryFn: ({ signal }) => detectionApi.finding(id, signal),
  });

  if (finding.isPending) return <PageSkeleton label="Loading finding" rows={6} />;
  if (finding.isError) {
    return (
      <ErrorState
        title="Unable to load this finding"
        description="It may not exist, or it may belong to another organization."
        onRetry={() => void finding.refetch()}
      />
    );
  }
  const data = finding.data;
  const flagged = data.evidence.filter(item => item.role === 'flagged').length;
  const selectedCode = data.evidence.find(item => item.transactionId === selected)?.entityCode;

  return (
    <article className="flex flex-col gap-6">
      <Link to="/findings" className="inline-flex items-center gap-1.5 self-start text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft aria-hidden="true" className="size-4" /> All findings
      </Link>
      <header className="flex flex-wrap items-start justify-between gap-6">
        <div className="min-w-0 max-w-3xl">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <StatusBadge tone={SEVERITY_TONE[data.severity]}>{SEVERITY_LABELS[data.severity]} severity</StatusBadge>
            <StatusBadge tone={FINDING_STATUS_TONE[data.status]}>{FINDING_STATUS_LABELS[data.status]}</StatusBadge>
            {data.requiresHumanReview && <StatusBadge tone="warning">Needs human review</StatusBadge>}
          </div>
          <h1 className="text-3xl font-semibold tracking-tight text-balance">{data.title}</h1>
          <p className="mt-2 font-mono text-xs text-muted-foreground">{data.rule.code} · {data.rule.name}</p>
          <Link to={`/assistant?finding=${data.id}`} className="mt-3 inline-flex text-sm font-medium text-primary underline-offset-4 hover:underline">
            Ask the assistant about this finding
          </Link>
        </div>
        <div className="w-56"><RiskScore score={data.riskScore} /></div>
      </header>
      <DemoDataBanner>This finding was raised on synthetic data for a fictional company.</DemoDataBanner>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <section aria-labelledby="conclusion-title" className="flex flex-col gap-3">
            <h2 id="conclusion-title" className="text-lg font-semibold tracking-tight">What the rule found</h2>
            <p className="rounded-lg border border-border bg-card px-5 py-4 text-sm leading-relaxed text-pretty">{data.summary}</p>
          </section>
          <CitationCard findingId={data.id} />
          <section aria-labelledby="evidence-title" className="flex flex-col gap-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="evidence-title" className="text-lg font-semibold tracking-tight">Evidence</h2>
              <p className="text-xs text-muted-foreground">
                {flagged} flagged of {data.evidence.length} records. Personal fields are masked.
              </p>
            </div>
            <EvidenceTable evidence={data.evidence} onOpenTransaction={txn => setSelected(txn)} />
          </section>
          <section aria-labelledby="facts-title" className="flex flex-col gap-3">
            <h2 id="facts-title" className="text-lg font-semibold tracking-tight">Details</h2>
            <Facts finding={data} />
          </section>
          <ReviewTimeline decisions={data.decisions} />
        </div>
        <aside className="flex min-w-0 flex-col gap-6" aria-label="Rule and review">
          <RuleCard rule={data.rule} thresholds={data.thresholds} />
          {data.mlScore && <MlScorePanel score={data.mlScore} />}
          <div className="grid gap-2">
            <Button asChild variant="outline"><Link to={`/investigations/new?finding=${data.id}`}>Open investigation</Link></Button>
            {capabilities.data?.capabilities.includes('assign_remediation') &&
              <Button asChild variant="outline"><Link to={`/remediation/new?finding=${data.id}`}>Assign corrective action</Link></Button>}
          </div>
          <DecisionPanel key={`decision-${data.updatedAt}`} finding={data} />
          <ReviewPanel key={data.updatedAt} finding={data} />
          {data.primaryTransactionId && (
            <Button type="button" variant="outline" onClick={() => setSelected(data.primaryTransactionId!)}>
              Open primary transaction
            </Button>
          )}
        </aside>
      </div>

      <SideSheet
        open={Boolean(selected)}
        onOpenChange={open => { if (!open) setSelected(); }}
        title={selectedCode ?? 'Transaction'}
        description="Related procure-to-pay records"
      >
        {selected && <TransactionDetailPanel id={selected} />}
      </SideSheet>
    </article>
  );
}
