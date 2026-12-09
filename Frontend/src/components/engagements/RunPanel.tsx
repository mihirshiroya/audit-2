import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, History, Play } from 'lucide-react';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import { detectionApi, type AuditRun, type RunStatus } from '../../api/detection';
import { apiErrorMessage } from '../../api/errors';
import { queryKeys } from '../../api/queryKeys';
import { formatCount, formatDateTime } from '../../lib/format';
import { Button } from '../primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from '../workspace/Feedback';
import { StatusBadge } from '../workspace/StatusBadge';

const ACTIVE: RunStatus[] = ['queued', 'running'];
const statusTone = { queued: 'neutral', running: 'info', completed: 'success', failed: 'danger' } as const;

function ProgressBar({ value, label, indeterminate }: { value: number; label: string; indeterminate?: boolean }) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={indeterminate ? undefined : value}
      className="h-1.5 w-full overflow-hidden rounded-full bg-muted"
    >
      <span
        className={`block h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none ${indeterminate ? 'w-1/3 motion-safe:animate-pulse' : ''}`}
        style={indeterminate ? undefined : { width: `${value}%` }}
      />
    </div>
  );
}

function RunRow({ run, engagementId }: { run: AuditRun; engagementId: string }) {
  const active = ACTIVE.includes(run.status);
  return (
    <li className="flex flex-col gap-3 px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-semibold">Run {run.number}</span>
          <StatusBadge tone={statusTone[run.status]}>{run.status}</StatusBadge>
        </div>
        <time dateTime={run.finishedAt ?? run.createdAt} className="text-xs tabular-nums text-muted-foreground">
          {formatDateTime(run.finishedAt ?? run.createdAt)}
        </time>
      </div>
      {active && <ProgressBar value={run.progress} label={`Run ${run.number} progress`} />}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-4">
        <div><dt className="text-muted-foreground">Dataset</dt><dd className="truncate font-medium">{run.datasetVersion.label}</dd></div>
        <div><dt className="text-muted-foreground">Findings</dt><dd className="font-medium tabular-nums">{formatCount(run.summary.findings ?? 0)}</dd></div>
        <div><dt className="text-muted-foreground">New</dt><dd className="font-medium tabular-nums">{formatCount(run.summary.newFindings ?? 0)}</dd></div>
        <div><dt className="text-muted-foreground">Rules</dt><dd className="font-medium tabular-nums">{Object.keys(run.ruleVersions).length} · {run.modelVersion}</dd></div>
      </dl>
      {run.error && <p className="text-xs text-destructive">{run.error}</p>}
      {run.status === 'completed' && (run.summary.findings ?? 0) > 0 && (
        <Link
          to={`/findings?engagement=${engagementId}`}
          className="inline-flex items-center gap-1 self-start text-sm font-medium text-primary underline-offset-4 hover:underline"
        >
          View findings <ArrowRight aria-hidden="true" className="size-3.5" />
        </Link>
      )}
    </li>
  );
}

export function RunPanel({ engagementId, canRun }: { engagementId: string; canRun: boolean }) {
  const queryClient = useQueryClient();
  const runs = useQuery({
    queryKey: queryKeys.runs.forEngagement(engagementId),
    queryFn: ({ signal }) => detectionApi.runs(engagementId, signal),
    refetchInterval: query => (query.state.data?.some(run => ACTIVE.includes(run.status)) ? 1500 : false),
  });

  const start = useMutation({
    mutationFn: () => detectionApi.startRun(engagementId),
    onSuccess: async run => {
      toast.success(`Run ${run.number} finished with ${formatCount(run.summary.findings ?? 0)} findings`);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.runs.forEngagement(engagementId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.findings.all }),
        queryClient.invalidateQueries({ queryKey: queryKeys.dashboard }),
      ]);
    },
    onError: error => toast.error(apiErrorMessage(error, 'The run could not be started.')),
  });

  return (
    <div className="flex flex-col rounded-lg border border-border bg-card">
      {canRun && (
        <div className="flex flex-col gap-3 border-b border-border px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-xs text-sm leading-relaxed text-muted-foreground">
              Runs every detection rule over the latest loaded dataset. Re-running updates existing findings.
            </p>
            <Button type="button" disabled={start.isPending} onClick={() => start.mutate()}>
              <Play aria-hidden="true" /> {start.isPending ? 'Running rules' : 'Run detection'}
            </Button>
          </div>
          {start.isPending && <ProgressBar value={0} label="Run in progress" indeterminate />}
        </div>
      )}
      {runs.isPending ? (
        <div className="p-4"><PageSkeleton label="Loading run history" rows={2} /></div>
      ) : runs.isError ? (
        <div className="p-4"><ErrorState title="Unable to load run history" onRetry={() => void runs.refetch()} /></div>
      ) : runs.data.length ? (
        <ol aria-label="Run history" className="divide-y divide-border">
          {runs.data.map(run => <RunRow key={run.id} run={run} engagementId={engagementId} />)}
        </ol>
      ) : (
        <EmptyState
          icon={History}
          title="No audit runs yet"
          description="Load a validated dataset on the Data page, then run detection to produce findings."
        />
      )}
    </div>
  );
}
