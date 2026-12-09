import { useQuery } from '@tanstack/react-query';
import { FileText } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { queryKeys } from '../../api/queryKeys';
import { reportsApi, type GeneratedReport } from '../../api/reports';
import { GenerateReportPanel } from '../../components/reports/GenerateReportPanel';
import { ReportList } from '../../components/reports/ReportList';
import { ReportPreview } from '../../components/reports/ReportPreview';
import { DemoDataBanner, EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { useCapabilities } from '../../hooks/useCapabilities';

export default function Reports() {
  const access = useCapabilities();
  const canGenerate = Boolean(access.data?.capabilities.includes('run_audit'));
  const [params, setParams] = useSearchParams();
  const engagement = params.get('engagement') ?? '';

  const reports = useQuery({
    queryKey: queryKeys.reports.list(engagement),
    queryFn: ({ signal }) => reportsApi.list(engagement, signal),
  });

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next, { replace: true });
  };

  const list = reports.data?.reports ?? [];
  const selected = list.find(report => report.id === params.get('report')) ?? list[0];
  const engagementOptions = [...new Map(list.map(report => [report.engagement.id, report.engagement.name]))];

  const onGenerated = (report: GeneratedReport) =>
    update({ report: report.id, engagement: engagement && engagement !== report.engagement.id ? '' : engagement });

  const emptyDescription = reports.data?.scoped
    ? 'Reports covering your remediation assignments will appear here once they are published.'
    : canGenerate
      ? 'Run detection on an engagement, review its findings, then generate the first PDF.'
      : 'An Auditor or Risk Manager generates reports from completed audit runs.';

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">Reports</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted-foreground text-pretty">
          Versioned audit reports with the reviewed findings, their evidence and policy citations. Only approved
          exceptions count toward confirmed results.
        </p>
      </header>
      <DemoDataBanner>Reports are generated from synthetic data for a fictional company.</DemoDataBanner>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          {canGenerate && <GenerateReportPanel defaultEngagement={engagement} onGenerated={onGenerated} />}
          {engagementOptions.length > 1 || engagement ? (
            <div className="flex flex-col gap-1.5">
              <label htmlFor="report-filter" className="text-xs font-medium text-muted-foreground">Filter by engagement</label>
              <select
                id="report-filter"
                value={engagement}
                onChange={event => update({ engagement: event.target.value, report: '' })}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="">All engagements</option>
                {engagementOptions.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </div>
          ) : null}
          {reports.isPending ? (
            <PageSkeleton label="Loading reports" rows={3} />
          ) : reports.isError ? (
            <ErrorState title="Unable to load reports" onRetry={() => void reports.refetch()} />
          ) : list.length > 0 ? (
            <ReportList reports={list} selectedId={selected?.id ?? ''} onSelect={report => update({ report })} />
          ) : null}
        </div>

        {selected ? (
          <ReportPreview key={selected.id} report={selected} />
        ) : !reports.isPending && !reports.isError ? (
          <div className="rounded-lg border border-border bg-card">
            <EmptyState icon={FileText} title="No reports yet" description={emptyDescription} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
