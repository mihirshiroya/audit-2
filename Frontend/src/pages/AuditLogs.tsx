import { keepPreviousData, useQuery } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link } from 'react-router-dom';
import { auditsApi, type AuditEvent, type AuditLogParams } from '../api/audits';
import { queryKeys } from '../api/queryKeys';
import { ChangeDiff } from '../components/audit-log/ChangeDiff';
import { changedFields } from '../components/audit-log/changedFields';
import { Button } from '../components/primitives/button';
import { DataTable } from '../components/workspace/DataTable';
import { StatusBadge } from '../components/workspace/StatusBadge';
import { useDataTableParams } from '../components/workspace/useDataTableParams';

const ACTIONS: Record<string, { label: string; tone: 'success' | 'info' | 'neutral' }> = {
  'engagement.created': { label: 'Created', tone: 'success' },
  'engagement.updated': { label: 'Updated', tone: 'neutral' },
  'engagement.transitioned': { label: 'Stage changed', tone: 'info' },
};

const ENTITY_TYPES: Record<string, string> = { audit_engagement: 'Engagement' };

const tableOptions = {
  filterKeys: ['search', 'action', 'entityType', 'entityId'],
  sortKeys: ['createdAt'],
  defaultOrdering: '-createdAt',
} as const;

const noRows: AuditEvent[] = [];
const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const fieldClass = 'h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';

const entityLink = (event: AuditEvent) =>
  event.entityType === 'audit_engagement' ? `/engagements/${encodeURIComponent(event.entityId)}` : undefined;

const columns: ColumnDef<AuditEvent>[] = [
  {
    accessorKey: 'createdAt',
    header: 'Time',
    cell: ({ row }) => (
      <time dateTime={row.original.createdAt} className="tabular-nums text-muted-foreground">
        {timeFormat.format(new Date(row.original.createdAt))}
      </time>
    ),
  },
  {
    id: 'actor',
    header: 'Actor',
    enableSorting: false,
    cell: ({ row: { original } }) => (
      <div>
        <p className="font-medium">{original.actor.name || 'Former account'}</p>
        <p className="text-xs text-muted-foreground">{original.actor.email || original.actor.id || 'System'}</p>
      </div>
    ),
  },
  {
    accessorKey: 'action',
    header: 'Action',
    enableSorting: false,
    cell: ({ row }) => {
      const action = ACTIONS[row.original.action];
      return <StatusBadge tone={action?.tone ?? 'neutral'}>{action?.label ?? row.original.action}</StatusBadge>;
    },
  },
  {
    id: 'entity',
    header: 'Record',
    enableSorting: false,
    cell: ({ row: { original } }) => {
      const href = entityLink(original);
      const label = original.entityLabel || original.entityId;
      return (
        <div className="min-w-44">
          {href ? <Link to={href} className="font-medium underline-offset-4 hover:text-primary hover:underline">{label}</Link> : <span className="font-medium">{label}</span>}
          <p className="text-xs text-muted-foreground">{ENTITY_TYPES[original.entityType] ?? original.entityType}</p>
        </div>
      );
    },
  },
  {
    id: 'changes',
    header: 'Changes',
    enableSorting: false,
    cell: ({ row: { original } }) => {
      const count = changedFields(original).length;
      return (
        <details className="group min-w-72 whitespace-normal">
          <summary className="cursor-pointer list-none rounded text-sm font-medium text-primary underline-offset-4 hover:underline [&::-webkit-details-marker]:hidden">
            <span className="group-open:hidden">Show {count} {count === 1 ? 'field' : 'fields'}</span>
            <span className="hidden group-open:inline">Hide changes</span>
          </summary>
          <div className="mt-3 max-w-xl rounded-md border border-border bg-background p-3">
            <ChangeDiff event={original} />
          </div>
        </details>
      );
    },
  },
];

export default function AuditLogs() {
  const controls = useDataTableParams(tableOptions);
  const { search, action, entityType, entityId } = controls.filters;
  const params: AuditLogParams = {
    page: controls.page,
    pageSize: controls.pageSize,
    ordering: controls.ordering,
    search,
    action: action && Object.hasOwn(ACTIONS, action) ? action : undefined,
    entityType: entityType && Object.hasOwn(ENTITY_TYPES, entityType) ? entityType : undefined,
    entityId,
  };
  const events = useQuery({
    queryKey: queryKeys.auditLogs.list(params),
    queryFn: ({ signal }) => auditsApi.listAuditLogs(params, signal),
    placeholderData: keepPreviousData,
  });
  const hasFilters = Boolean(search || action || entityType || entityId);

  return (
    <section className="flex flex-col gap-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-balance">Audit logs</h1>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground text-pretty">
          Every change to an audit record, with who made it and the values before and after. Entries cannot be edited or deleted.
        </p>
      </header>

      <form
        aria-label="Audit log filters"
        className="flex flex-wrap items-end gap-3 rounded-lg border border-border bg-card p-4"
        onSubmit={event => {
          event.preventDefault();
          const value = new FormData(event.currentTarget).get('log-search');
          controls.setFilters({ search: typeof value === 'string' ? value.trim() : undefined });
        }}
      >
        <label className="flex min-w-48 flex-1 flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Search the log</span>
          <input key={search} type="search" name="log-search" defaultValue={search ?? ''} placeholder="Actor or record name" className={fieldClass} />
        </label>
        <label className="flex w-44 max-w-full flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Action</span>
          <select value={params.action ?? ''} onChange={event => controls.setFilters({ action: event.target.value })} className={fieldClass}>
            <option value="">All actions</option>
            {Object.entries(ACTIONS).map(([value, { label }]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="flex w-44 max-w-full flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Record type</span>
          <select value={params.entityType ?? ''} onChange={event => controls.setFilters({ entityType: event.target.value })} className={fieldClass}>
            <option value="">All records</option>
            {Object.entries(ENTITY_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <div className="flex gap-2">
          <Button type="submit">Search</Button>
          <Button
            type="reset"
            variant="outline"
            onClick={() => controls.setFilters({ search: undefined, action: undefined, entityType: undefined, entityId: undefined })}
          >
            Clear filters
          </Button>
        </div>
      </form>

      <DataTable
        label="Audit log"
        rows={events.data?.data ?? noRows}
        rowCount={events.data?.pagination?.total ?? 0}
        columns={columns}
        controls={controls}
        getRowId={row => row.id}
        isLoading={events.isPending}
        isError={events.isError}
        onRetry={() => void events.refetch()}
        emptyTitle={hasFilters ? 'No entries match' : 'No changes recorded yet'}
        emptyDescription={hasFilters ? 'Change the filters or clear them.' : 'Entries appear when an engagement is created, edited or moved to another stage.'}
      />
    </section>
  );
}
