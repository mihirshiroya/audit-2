import { useQuery } from '@tanstack/react-query';
import { ChartNoAxesCombined } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { detectionApi, type DashboardData } from '../../api/detection';
import { queryKeys } from '../../api/queryKeys';
import { formatCompactMoney, formatCount, formatMoney } from '../../lib/format';
import { Button } from '../primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from '../workspace/Feedback';

const CHART = {
  primary: '#3d6047',
  high: '#9e322e',
  medium: '#8b510c',
  low: '#32613f',
  grid: '#dfe4dc',
  axis: '#556054',
};

const monthLabel = new Intl.DateTimeFormat('en-IN', { month: 'short', year: '2-digit' });
const formatMonth = (value: string) => monthLabel.format(new Date(`${value}-01T00:00:00`));

function Kpi({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-card px-5 py-4">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="text-2xl font-semibold tracking-tight tabular-nums">{value}</dd>
      {detail && <dd className="text-xs leading-relaxed text-muted-foreground">{detail}</dd>}
    </div>
  );
}

function Panel({ id, title, description, children }: { id: string; title: string; description?: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="flex min-w-0 flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <div>
        <h3 id={id} className="text-sm font-semibold">{title}</h3>
        {description && <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{description}</p>}
      </div>
      {children}
    </section>
  );
}

function Charts({ data }: { data: Required<DashboardData> }) {
  const trend = data.trend.map(point => ({
    month: formatMonth(point.month),
    flagged: point.flaggedCount,
    exposure: Number(point.exposure),
  }));
  const departments = data.riskByDepartment.slice(0, 8).map(dept => ({
    name: dept.name,
    exposure: Number(dept.exposure),
    findings: dept.findings,
  }));
  const severity = data.findings.bySeverity;
  const total = Math.max(1, severity.high + severity.medium + severity.low);

  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Panel id="trend-title" title="Flagged transactions by month" description="Bars count flagged postings; the line is deduplicated exposure.">
        <div className="h-64" role="img" aria-label="Flagged transactions and exposure by month">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={trend} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
              <CartesianGrid stroke={CHART.grid} vertical={false} />
              <XAxis dataKey="month" tick={{ fill: CHART.axis, fontSize: 11 }} tickLine={false} axisLine={false} interval="preserveStartEnd" />
              <YAxis yAxisId="count" allowDecimals={false} tick={{ fill: CHART.axis, fontSize: 11 }} tickLine={false} axisLine={false} width={28} />
              <YAxis yAxisId="money" orientation="right" tickFormatter={formatCompactMoney} tick={{ fill: CHART.axis, fontSize: 11 }} tickLine={false} axisLine={false} width={56} />
              <Tooltip
                formatter={(value, name) => (name === 'Exposure' ? formatMoney(Number(value)) : formatCount(Number(value)))}
                contentStyle={{ borderRadius: 8, borderColor: CHART.grid, fontSize: 12 }}
              />
              <Bar yAxisId="count" dataKey="flagged" name="Flagged" fill={CHART.primary} radius={[3, 3, 0, 0]} maxBarSize={22} />
              <Line yAxisId="money" dataKey="exposure" name="Exposure" stroke={CHART.high} strokeWidth={2} dot={false} type="monotone" />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </Panel>

      <Panel id="dept-title" title="Exposure by department" description="Highest deduplicated exposure first.">
        <div className="h-64" role="img" aria-label="Exposure by department">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={departments} layout="vertical" margin={{ top: 0, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid stroke={CHART.grid} horizontal={false} />
              <XAxis type="number" tickFormatter={formatCompactMoney} tick={{ fill: CHART.axis, fontSize: 11 }} tickLine={false} axisLine={false} />
              <YAxis type="category" dataKey="name" width={110} tick={{ fill: CHART.axis, fontSize: 11 }} tickLine={false} axisLine={false} />
              <Tooltip
                formatter={value => formatMoney(Number(value))}
                contentStyle={{ borderRadius: 8, borderColor: CHART.grid, fontSize: 12 }}
              />
              <Bar dataKey="exposure" name="Exposure" fill={CHART.primary} radius={[0, 3, 3, 0]} maxBarSize={18} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Panel>

      <Panel id="severity-title" title="Findings by severity">
        <div className="flex h-2.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
          <span style={{ width: `${(severity.high / total) * 100}%`, background: CHART.high }} />
          <span style={{ width: `${(severity.medium / total) * 100}%`, background: CHART.medium }} />
          <span style={{ width: `${(severity.low / total) * 100}%`, background: CHART.low }} />
        </div>
        <ul className="grid grid-cols-3 gap-3 text-sm">
          {(['high', 'medium', 'low'] as const).map(level => (
            <li key={level}>
              <Link to={`/findings?severity=${level}`} className="flex flex-col rounded-md px-2 py-1.5 hover:bg-muted">
                <span className="flex items-center gap-1.5 text-xs capitalize text-muted-foreground">
                  <span aria-hidden="true" className="size-2 rounded-full" style={{ background: CHART[level] }} />{level}
                </span>
                <span className="text-lg font-semibold tabular-nums">{formatCount(severity[level])}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel id="rules-title" title="Findings by rule">
        <ul className="divide-y divide-border text-sm">
          {data.findings.byRule.map(rule => (
            <li key={rule.rule}>
              <Link to={`/findings?rule=${rule.rule}`} className="flex items-center justify-between gap-3 py-2 hover:text-primary">
                <span className="min-w-0 truncate"><span className="font-mono text-xs text-muted-foreground">{rule.rule}</span> {rule.name}</span>
                <span className="shrink-0 tabular-nums text-muted-foreground">{formatCount(rule.findings)}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

export function OverviewAnalytics() {
  const dashboard = useQuery({
    queryKey: queryKeys.dashboard,
    queryFn: ({ signal }) => detectionApi.dashboard(signal),
  });

  if (dashboard.isPending) return <PageSkeleton label="Loading audit analytics" rows={4} />;
  if (dashboard.isError) return <ErrorState title="Unable to load audit analytics" onRetry={() => void dashboard.refetch()} />;

  const data = dashboard.data;
  if (!data.datasetVersion || !data.auditedVolume) {
    return (
      <div className="rounded-lg border border-border bg-card">
        <EmptyState
          icon={ChartNoAxesCombined}
          title="No audited data yet"
          description="Load a dataset and run detection on an engagement to see audited volume, findings and exposure."
          action={<Button asChild variant="outline" size="sm"><Link to="/data">Go to data sources</Link></Button>}
        />
      </div>
    );
  }
  const full = data as Required<DashboardData>;

  return (
    <section aria-labelledby="analytics-title" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <h2 id="analytics-title" className="text-lg font-semibold tracking-tight">Audit analytics</h2>
        <p className="text-xs text-muted-foreground">
          Dataset <span className="font-medium text-foreground">{data.datasetVersion.label}</span>
          {full.latestRun && <> · latest run {full.latestRun.number} on <Link to={`/engagements/${full.latestRun.engagementId}`} className="font-medium text-primary underline-offset-4 hover:underline">{full.latestRun.engagementName}</Link></>}
        </p>
      </div>
      <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Audited volume" value={formatCompactMoney(Number(full.auditedVolume.amount))} detail={`${formatCount(full.auditedVolume.count)} transactions`} />
        <Kpi
          label="Flagged volume"
          value={formatCompactMoney(Number(full.flaggedVolume.amount))}
          detail={`${formatCount(full.flaggedVolume.count)} transactions, ${(full.flaggedVolume.rate * 100).toFixed(1)}% of postings`}
        />
        <Kpi
          label="Potential exposure"
          value={formatCompactMoney(Number(full.potentialExposure.amount))}
          detail={`Deduplicated across findings. ${formatCompactMoney(Number(full.potentialExposure.grossAmount))} before deduplication. Not confirmed loss.`}
        />
        <Kpi label="Findings" value={formatCount(full.findings.total)} detail={`${formatCount(full.findings.bySeverity.high)} high severity, excluding false positives`} />
      </dl>
      {full.findings.total > 0 ? <Charts data={full} /> : (
        <div className="rounded-lg border border-border bg-card">
          <EmptyState title="No findings on this dataset" description="Run detection on an engagement to raise findings." />
        </div>
      )}
    </section>
  );
}
