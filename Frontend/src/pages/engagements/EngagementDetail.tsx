import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, Pencil } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { toast } from 'react-toastify';
import { auditsApi, type Engagement, type EngagementStatus } from '../../api/audits';
import { queryKeys } from '../../api/queryKeys';
import { EngagementStatusBadge } from '../../components/engagements/EngagementStatusBadge';
import { LifecycleStepper } from '../../components/engagements/LifecycleStepper';
import { STATUS_LABELS, formatDate, formatPeriod, stageIndex } from '../../components/engagements/lifecycle';
import { Button } from '../../components/primitives/button';
import { RunPanel } from '../../components/engagements/RunPanel';
import { ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { useCapabilities } from '../../hooks/useCapabilities';

function StageControls({ engagement }: { engagement: Engagement }) {
  const queryClient = useQueryClient();
  const [comment, setComment] = useState('');
  const current = stageIndex(engagement.status);
  const next = engagement.allowedTransitions.find(status => stageIndex(status) > current);
  const previous = engagement.allowedTransitions.find(status => stageIndex(status) < current);

  const move = useMutation({
    mutationFn: (status: EngagementStatus) => auditsApi.transitionEngagement(engagement.id, status, comment.trim()),
    onSuccess: async saved => {
      queryClient.setQueryData(queryKeys.engagements.detail(saved.id), saved);
      setComment('');
      toast.success(`Moved to ${STATUS_LABELS[saved.status].toLowerCase()}`);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.engagements.all, refetchType: 'none' }),
        queryClient.invalidateQueries({ queryKey: queryKeys.auditLogs.all }),
      ]);
    },
  });

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 sm:flex-row sm:items-end">
      <label className="flex flex-1 flex-col gap-1.5 text-xs font-medium text-muted-foreground">
        <span>Note for the audit log (optional)</span>
        <input
          value={comment}
          maxLength={1000}
          onChange={event => setComment(event.target.value)}
          placeholder="Why the engagement is moving"
          className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground"
        />
      </label>
      <div className="flex flex-wrap gap-2">
        {previous && (
          <Button type="button" variant="outline" disabled={move.isPending} onClick={() => move.mutate(previous)}>
            <ArrowLeft aria-hidden="true" /> Back to {STATUS_LABELS[previous].toLowerCase()}
          </Button>
        )}
        {next ? (
          <Button type="button" disabled={move.isPending} onClick={() => move.mutate(next)}>
            Move to {STATUS_LABELS[next].toLowerCase()} <ArrowRight aria-hidden="true" />
          </Button>
        ) : (
          <p className="self-center text-sm text-muted-foreground">Reporting is the final stage.</p>
        )}
      </div>
    </div>
  );
}

function Facts({ engagement }: { engagement: Engagement }) {
  const rows: [string, ReactNode][] = [
    ['Department', engagement.department.name],
    ['Process', engagement.process],
    ['Period', <span className="tabular-nums">{formatPeriod(engagement.periodStart, engagement.periodEnd)}</span>],
    ['Auditors', engagement.auditors.length
      ? engagement.auditors.map(person => `${person.firstName} ${person.lastName}`).join(', ')
      : 'Unassigned'],
    ['Policy versions', engagement.policyVersions.length
      ? <ul className="flex flex-wrap justify-end gap-1.5">{engagement.policyVersions.map(label => (
          <li key={label} className="rounded bg-muted px-2 py-0.5 font-mono text-xs">{label}</li>
        ))}</ul>
      : 'None listed'],
    ['Created', `${formatDate(engagement.createdAt.slice(0, 10))}${engagement.createdBy ? ` by ${engagement.createdBy.firstName} ${engagement.createdBy.lastName}` : ''}`],
  ];
  return (
    <dl className="divide-y divide-border rounded-lg border border-border bg-card text-sm">
      {rows.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-3.5">
          <dt className="text-muted-foreground">{term}</dt>
          <dd className="text-right font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function EngagementDetail() {
  const { id = '' } = useParams();
  const access = useCapabilities();
  const canRun = access.data?.capabilities.includes('run_audit') ?? false;
  const engagement = useQuery({
    queryKey: queryKeys.engagements.detail(id),
    queryFn: ({ signal }) => auditsApi.getEngagement(id, signal),
  });

  if (engagement.isPending) return <PageSkeleton label="Loading engagement" rows={6} />;
  if (engagement.isError) {
    return (
      <ErrorState
        title="Unable to load this engagement"
        description="It may not exist, or it may belong to another organization."
        onRetry={() => void engagement.refetch()}
      />
    );
  }
  const data = engagement.data;

  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="mb-2"><EngagementStatusBadge status={data.status} /></div>
          <h1 className="text-3xl font-semibold tracking-tight text-balance">{data.name}</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            {data.department.name} · <span className="tabular-nums">{formatPeriod(data.periodStart, data.periodEnd)}</span>
          </p>
        </div>
        <Button asChild variant="outline"><Link to={`/engagements/${data.id}/edit`}><Pencil aria-hidden="true" /> Edit details</Link></Button>
      </header>

      <section aria-labelledby="lifecycle-title" className="flex flex-col gap-3">
        <h2 id="lifecycle-title" className="text-lg font-semibold tracking-tight">Lifecycle</h2>
        <LifecycleStepper status={data.status} />
        <StageControls engagement={data} />
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <section aria-labelledby="scope-title" className="flex flex-col gap-3">
          <h2 id="scope-title" className="text-lg font-semibold tracking-tight">Scope</h2>
          <Facts engagement={data} />
          <div className="rounded-lg border border-border bg-card px-5 py-4">
            <h3 className="text-sm font-semibold">Objectives</h3>
            <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-muted-foreground">
              {data.objectives || 'No objectives recorded yet.'}
            </p>
          </div>
        </section>

        <section aria-labelledby="runs-title" className="flex flex-col gap-3">
          <h2 id="runs-title" className="text-lg font-semibold tracking-tight">Run history</h2>
          <RunPanel engagementId={data.id} canRun={canRun} />
        </section>
      </div>
    </article>
  );
}
