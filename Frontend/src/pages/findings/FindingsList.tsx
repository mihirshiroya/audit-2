import { keepPreviousData, useQuery } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link } from 'react-router-dom';
import { detectionApi, type FindingListParams, type FindingRow } from '../../api/detection';
import { queryKeys } from '../../api/queryKeys';
import { FindingFilters } from '../../components/findings/FindingFilters';
import {
  FINDING_FILTER_KEYS, FINDING_STATUS_LABELS, FINDING_STATUS_TONE, SEVERITY_LABELS, SEVERITY_TONE,
} from '../../components/findings/labels';
import { Button } from '../../components/primitives/button';
import { DataTable } from '../../components/workspace/DataTable';
import { DemoDataBanner } from '../../components/workspace/Feedback';
import { RiskScore } from '../../components/workspace/RiskScore';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { useDataTableParams } from '../../components/workspace/useDataTableParams';
import { formatDay, formatMoney } from '../../lib/format';

const tableOptions = {
  filterKeys: FINDING_FILTER_KEYS,
  sortKeys: ['riskScore', 'exposure', 'amount', 'occurredOn', 'createdAt'],
  defaultOrdering: '-riskScore',
  pageSizes: [25, 50, 100],
} as const;

const noRows: FindingRow[] = [];

const columns: ColumnDef<FindingRow>[] = [
  {
    id: 'title',
    header: 'Finding',
    enableSorting: false,
    cell: ({ row: { original } }) => (
      <div className="flex max-w-md flex-col gap-0.5 whitespace-normal">
        <Link to={`/findings/${original.id}`} className="font-medium text-foreground underline-offset-4 hover:text-primary hover:underline">
          {original.title}
        </Link>
        <span className="font-mono text-xs text-muted-foreground">{original.rule.code} · {original.rule.name}</span>
      </div>
    ),
  },
  {
    accessorKey: 'riskScore',
    header: 'Risk',
    cell: ({ row: { original } }) => <RiskScore score={original.riskScore} />,
  },
  {
    id: 'severity',
    header: 'Severity',
    enableSorting: false,
    cell: ({ row: { original } }) => <StatusBadge tone={SEVERITY_TONE[original.severity]}>{SEVERITY_LABELS[original.severity]}</StatusBadge>,
  },
  {
    accessorKey: 'exposure',
    header: () => <span className="block text-right">Exposure</span>,
    cell: ({ row: { original } }) => <span className="block text-right tabular-nums">{formatMoney(original.exposure)}</span>,
  },
  {
    id: 'department',
    header: 'Department',
    enableSorting: false,
    cell: ({ row: { original } }) => original.department?.name ?? '—',
  },
  {
    accessorKey: 'occurredOn',
    header: 'Date',
    cell: ({ row: { original } }) => <span className="tabular-nums text-muted-foreground">{formatDay(original.occurredOn)}</span>,
  },
  {
    id: 'status',
    header: 'Status',
    enableSorting: false,
    cell: ({ row: { original } }) => (
      <StatusBadge tone={FINDING_STATUS_TONE[original.status]}>{FINDING_STATUS_LABELS[original.status]}</StatusBadge>
    ),
  },
];

export default function FindingsList() {
  const controls = useDataTableParams(tableOptions);
  const params: FindingListParams = {
    page: controls.page,
    pageSize: controls.pageSize,
    ordering: controls.ordering,
    ...controls.filters,
  };
  const options = useQuery({
    queryKey: queryKeys.findings.filters(),
    queryFn: ({ signal }) => detectionApi.findingFilters(signal),
  });
  const list = useQuery({
    queryKey: queryKeys.findings.list(params),
    queryFn: ({ signal }) => detectionApi.findings(params, signal),
    placeholderData: keepPreviousData,
  });
  const hasFilters = FINDING_FILTER_KEYS.some(key => controls.filters[key]);

  return (
    <section className="flex flex-col gap-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-balance">Findings</h1>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground text-pretty">
          Exceptions raised by the deterministic detection rules, highest risk first. Each one is a draft until a reviewer decides it.
        </p>
      </header>
      <DemoDataBanner>Findings come from a synthetic dataset for a fictional company.</DemoDataBanner>

      <FindingFilters filters={controls.filters} options={options.data} onChange={controls.setFilters} />

      <DataTable
        label="Findings"
        rows={list.data?.data ?? noRows}
        rowCount={list.data?.pagination.total ?? 0}
        columns={columns}
        controls={controls}
        getRowId={row => row.id}
        isLoading={list.isPending}
        isError={list.isError}
        onRetry={() => void list.refetch()}
        emptyTitle={hasFilters ? 'No findings match' : 'No findings yet'}
        emptyDescription={hasFilters ? 'Change the filters or clear them.' : 'Run detection on an engagement to produce findings.'}
        emptyAction={hasFilters ? undefined : <Button asChild variant="outline" size="sm"><Link to="/engagements">Go to engagements</Link></Button>}
      />
    </section>
  );
}
