import { keepPreviousData, useQuery } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Plus } from 'lucide-react';
import { Link } from 'react-router-dom';
import { auditsApi, type Engagement, type EngagementListParams } from '../../api/audits';
import { queryKeys } from '../../api/queryKeys';
import { EngagementStatusBadge } from '../../components/engagements/EngagementStatusBadge';
import { LIFECYCLE, formatPeriod, isEngagementStatus } from '../../components/engagements/lifecycle';
import { Button } from '../../components/primitives/button';
import { DataTable } from '../../components/workspace/DataTable';
import { useDataTableParams } from '../../components/workspace/useDataTableParams';

const tableOptions = {
  filterKeys: ['search', 'status', 'department'],
  sortKeys: ['name', 'periodStart', 'status', 'createdAt'],
  defaultOrdering: '-createdAt',
} as const;

const noRows: Engagement[] = [];
const fieldClass = 'h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';

const columns: ColumnDef<Engagement>[] = [
  {
    accessorKey: 'name',
    header: 'Engagement',
    cell: ({ row: { original } }) => (
      <div className="min-w-56">
        <Link to={`/engagements/${original.id}`} className="font-medium text-foreground underline-offset-4 hover:text-primary hover:underline">
          {original.name}
        </Link>
        <p className="mt-0.5 text-xs text-muted-foreground">{original.process}</p>
      </div>
    ),
  },
  { id: 'department', header: 'Department', enableSorting: false, cell: ({ row }) => row.original.department.name },
  {
    accessorKey: 'periodStart',
    header: 'Period',
    cell: ({ row }) => <span className="tabular-nums">{formatPeriod(row.original.periodStart, row.original.periodEnd)}</span>,
  },
  { accessorKey: 'status', header: 'Stage', cell: ({ row }) => <EngagementStatusBadge status={row.original.status} /> },
  {
    id: 'auditors',
    header: 'Auditors',
    enableSorting: false,
    cell: ({ row }) => {
      const names = row.original.auditors.map(person => `${person.firstName} ${person.lastName}`);
      return names.length ? <span className="text-muted-foreground">{names.join(', ')}</span> : <span className="text-muted-foreground">Unassigned</span>;
    },
  },
];

export default function EngagementsList() {
  const controls = useDataTableParams(tableOptions);
  const { search, status, department } = controls.filters;
  const organization = useQuery({ queryKey: queryKeys.organization, queryFn: ({ signal }) => auditsApi.organization(signal) });
  const params: EngagementListParams = {
    page: controls.page,
    pageSize: controls.pageSize,
    ordering: controls.ordering,
    search,
    status: isEngagementStatus(status) ? status : undefined,
    department: organization.data?.departments.some(item => item.id === department) ? department : undefined,
  };
  const engagements = useQuery({
    queryKey: queryKeys.engagements.list(params),
    queryFn: ({ signal }) => auditsApi.listEngagements(params, signal),
    placeholderData: keepPreviousData,
  });
  const hasFilters = Boolean(search || status || department);

  return (
    <section className="flex flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-balance">Engagements</h1>
          <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground text-pretty">
            Each engagement fixes a department, a period and the team that audits it.
          </p>
        </div>
        <Button asChild><Link to="/engagements/new"><Plus aria-hidden="true" /> New engagement</Link></Button>
      </header>

      <form
        aria-label="Engagement filters"
        className="flex flex-wrap items-end gap-3 rounded-lg border border-border bg-card p-4"
        onSubmit={event => {
          event.preventDefault();
          const value = new FormData(event.currentTarget).get('engagement-search');
          controls.setFilters({ search: typeof value === 'string' ? value.trim() : undefined });
        }}
      >
        <label className="flex min-w-48 flex-1 flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Search engagements</span>
          <input key={search} type="search" name="engagement-search" defaultValue={search ?? ''} placeholder="Name or process" className={fieldClass} />
        </label>
        <label className="flex w-44 max-w-full flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Stage</span>
          <select value={params.status ?? ''} onChange={event => controls.setFilters({ status: event.target.value })} className={fieldClass}>
            <option value="">All stages</option>
            {LIFECYCLE.map(stage => <option key={stage.status} value={stage.status}>{stage.label}</option>)}
          </select>
        </label>
        <label className="flex w-52 max-w-full flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Department</span>
          <select value={params.department ?? ''} onChange={event => controls.setFilters({ department: event.target.value })} className={fieldClass}>
            <option value="">All departments</option>
            {organization.data?.departments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <div className="flex gap-2">
          <Button type="submit">Search</Button>
          <Button type="reset" variant="outline" onClick={() => controls.setFilters({ search: undefined, status: undefined, department: undefined })}>
            Clear filters
          </Button>
        </div>
      </form>

      <DataTable
        label="Engagements"
        rows={engagements.data?.data ?? noRows}
        rowCount={engagements.data?.pagination?.total ?? 0}
        columns={columns}
        controls={controls}
        getRowId={row => row.id}
        isLoading={engagements.isPending}
        isError={engagements.isError}
        onRetry={() => void engagements.refetch()}
        emptyTitle={hasFilters ? 'No engagements match' : 'No engagements yet'}
        emptyDescription={hasFilters ? 'Change the filters or clear them.' : 'Create the first engagement to start planning an audit.'}
        emptyAction={hasFilters ? undefined : <Button asChild variant="outline" size="sm"><Link to="/engagements/new">Create an engagement</Link></Button>}
      />
    </section>
  );
}
