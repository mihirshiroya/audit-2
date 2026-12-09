import { useQuery } from '@tanstack/react-query';
import { Download } from 'lucide-react';
import { useEffect, useMemo } from 'react';
import { queryKeys } from '../../api/queryKeys';
import { reportsApi, type GeneratedReport } from '../../api/reports';
import { formatCount, formatMoney } from '../../lib/format';
import { Button } from '../primitives/button';
import { ErrorState, PageSkeleton } from '../workspace/Feedback';

function useObjectUrl(blob: Blob | undefined) {
  const url = useMemo(() => (blob ? URL.createObjectURL(blob) : ''), [blob]);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  return url;
}

const fileName = (report: GeneratedReport) =>
  `${report.engagement.name.slice(0, 80).replace(/[\\/:*?"<>|]/g, '')} report v${report.version}.${report.format}`;

export function ReportPreview({ report }: { report: GeneratedReport }) {
  const file = useQuery({
    queryKey: queryKeys.reports.file(report.id),
    queryFn: ({ signal }) => reportsApi.file(report.id, signal),
    staleTime: Infinity,
  });
  const url = useObjectUrl(file.data);
  const summary = report.summary;
  const downloadLabel = `Download ${report.format.toUpperCase()}`;

  const facts: [string, string][] = [
    ['Findings in scope', formatCount(summary.findings ?? 0)],
    ['Approved exceptions', formatCount(summary.approvedExceptions ?? 0)],
    ['Awaiting decision', formatCount(summary.pending ?? 0)],
    ['Potential exposure', formatMoney(summary.potentialExposure)],
    ['Approved exposure', formatMoney(summary.approvedExposure)],
  ];

  return (
    <section aria-labelledby="preview-title" className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="preview-title" className="text-lg font-semibold tracking-tight text-balance">
            {report.title} <span className="font-mono text-sm font-normal text-muted-foreground">v{report.version}</span>
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Run {report.run.number} on {summary.datasetVersion ?? 'the loaded dataset'} · built in{' '}
            {(report.generationMs / 1000).toFixed(1)} s · SHA-256 <span className="font-mono">{report.sha256.slice(0, 12)}</span>
          </p>
        </div>
        {url ? (
          <Button asChild variant="outline" size="sm">
            <a href={url} download={fileName(report)}>
              <Download aria-hidden="true" /> {downloadLabel}
            </a>
          </Button>
        ) : (
          <Button variant="outline" size="sm" disabled><Download aria-hidden="true" /> {downloadLabel}</Button>
        )}
      </div>

      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-border bg-border text-sm sm:grid-cols-5">
        {facts.map(([term, value]) => (
          <div key={term} className="flex flex-col gap-1 bg-card px-4 py-3">
            <dt className="text-xs text-muted-foreground">{term}</dt>
            <dd className="font-medium tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs leading-relaxed text-muted-foreground">
        Potential exposure is the value at risk across flagged findings. It is shown separately from confirmed loss,
        which needs recovery evidence.
      </p>

      {file.isPending ? (
        <PageSkeleton label="Loading report file" rows={4} />
      ) : file.isError ? (
        <ErrorState title="Unable to load the report file" onRetry={() => void file.refetch()} />
      ) : report.format === 'pdf' ? (
        <iframe
          title={`Preview of ${report.title} v${report.version}`}
          src={url}
          className="h-[70vh] min-h-96 w-full rounded-lg border border-border bg-muted"
        />
      ) : null}
    </section>
  );
}
