import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { toast } from 'react-toastify';
import { auditsApi } from '../../api/audits';
import { apiErrorMessage } from '../../api/errors';
import { queryKeys } from '../../api/queryKeys';
import { REPORT_FORMATS, reportsApi, type GeneratedReport, type ReportFormat } from '../../api/reports';
import { Button } from '../primitives/button';

const ENGAGEMENT_PARAMS = { page: 1, pageSize: 200, ordering: '-createdAt' };

interface GenerateReportPanelProps {
  defaultEngagement: string;
  onGenerated: (report: GeneratedReport) => void;
}

export function GenerateReportPanel({ defaultEngagement, onGenerated }: GenerateReportPanelProps) {
  const queryClient = useQueryClient();
  const engagements = useQuery({
    queryKey: queryKeys.engagements.list(ENGAGEMENT_PARAMS),
    queryFn: ({ signal }) => auditsApi.listEngagements(ENGAGEMENT_PARAMS, signal),
  });
  const [picked, setPicked] = useState(defaultEngagement);
  const [format, setFormat] = useState<ReportFormat>('pdf');
  const options = engagements.data?.data ?? [];
  const selected = options.some(item => item.id === picked) ? picked : (options[0]?.id ?? '');

  const generate = useMutation({
    mutationFn: () => reportsApi.generate(selected, format),
    onSuccess: async report => {
      toast.success(`Report v${report.version} generated in ${(report.generationMs / 1000).toFixed(1)} s`);
      await queryClient.invalidateQueries({ queryKey: queryKeys.reports.all });
      onGenerated(report);
    },
    onError: error => toast.error(apiErrorMessage(error, 'The report could not be generated.')),
  });

  return (
    <section aria-labelledby="generate-title" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <div>
        <h2 id="generate-title" className="text-base font-semibold">Generate a report</h2>
        <p className="mt-1 text-sm leading-relaxed text-muted-foreground text-pretty">
          Each export uses the engagement&apos;s latest completed run and creates a new version.
        </p>
      </div>
      <form
        className="flex flex-col gap-3"
        onSubmit={event => { event.preventDefault(); if (selected) generate.mutate(); }}
      >
        <div className="flex flex-col gap-1.5">
          <label htmlFor="report-engagement" className="text-xs font-medium text-muted-foreground">Engagement</label>
          <select
            id="report-engagement"
            value={selected}
            onChange={event => setPicked(event.target.value)}
            disabled={engagements.isPending || options.length === 0}
            className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
          >
            {engagements.isPending && <option value="">Loading engagements</option>}
            {!engagements.isPending && options.length === 0 && <option value="">No engagements yet</option>}
            {options.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="report-format" className="text-xs font-medium text-muted-foreground">File format</label>
          <select id="report-format" value={format} onChange={event => setFormat(event.target.value as ReportFormat)}
            className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground">
            {Object.entries(REPORT_FORMATS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        {engagements.isError && <p role="alert" className="text-xs text-destructive">Engagements could not be loaded.</p>}
        <Button type="submit" disabled={!selected || generate.isPending}>
          {generate.isPending ? 'Generating report' : `Generate ${format.toUpperCase()}`}
        </Button>
      </form>
    </section>
  );
}
