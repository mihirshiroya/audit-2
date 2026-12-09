import type { ColumnDef } from '@tanstack/react-table';
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query';
import { useId, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { downloadEvidence, type AssurancePage, type AssuranceParams, type Choice, type LinkedFinding } from '../../api/assurance';
import { apiErrorMessage } from '../../api/errors';
import { Button } from '../../components/primitives/button';
import { SEVERITY_TONE } from '../../components/findings/labels';
import { DataTable } from '../../components/workspace/DataTable';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { useDataTableParams } from '../../components/workspace/useDataTableParams';
import { formText, inputClass, readForm } from './form';

export const linkClass = 'font-medium text-primary underline-offset-4 hover:underline';

export function Field({ name, children }: { name: string; children: ReactNode }) {
  return <label className="grid min-w-0 gap-1.5 text-sm font-medium">{name}{children}</label>;
}

export function Choices({ choices }: { choices: Choice[] }) {
  return <>{choices.map(choice => <option key={choice.value} value={choice.value}>{choice.label}</option>)}</>;
}

export function Header({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="break-words text-3xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-2 max-w-2xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {action}
    </header>
  );
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return <section aria-labelledby={id} className="min-w-0 space-y-4 rounded-lg border border-border bg-card p-5">
    <h2 id={id} className="font-semibold">{title}</h2>{children}
  </section>;
}

export function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  return <p role="alert" className="text-sm text-destructive">{apiErrorMessage(error, 'The request failed. Try again.')}</p>;
}

export function FindingLinks({ findings }: { findings: LinkedFinding[] }) {
  if (!findings.length) return <p className="text-sm text-muted-foreground">No linked findings.</p>;
  return <ul className="divide-y divide-border">
    {findings.map(finding => <li key={finding.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
      <Link to={`/findings/${finding.id}`} className={linkClass}>{finding.ruleCode} · {finding.title}</Link>
      <StatusBadge tone={SEVERITY_TONE[finding.severity]}>
        {finding.riskScore}/100
      </StatusBadge>
    </li>)}
  </ul>;
}

export function EvidenceDownload({ path, filename }: { path: string; filename: string }) {
  const download = useMutation({ mutationFn: () => downloadEvidence(path, filename) });
  return <div className="min-w-0">
    <Button variant="outline" size="sm" className="max-w-full" disabled={download.isPending} onClick={() => download.mutate()}>
      <span className="truncate">Download {filename}</span>
    </Button>
    <FormError error={download.error} />
  </div>;
}

type ListFilter = { key: string; name: string; choices?: Choice[] };

export function AssuranceList<Row extends { id: string }>({
  scope, title, description, action, columns, filters, load, sortKeys, defaultOrdering, emptyTitle,
}: {
  scope: string; title: string; description: string; action?: ReactNode; columns: ColumnDef<Row>[];
  filters: ListFilter[]; sortKeys: string[]; defaultOrdering: string; emptyTitle: string;
  load: (params: AssuranceParams, signal?: AbortSignal) => Promise<AssurancePage<Row>>;
}) {
  const controls = useDataTableParams({
    filterKeys: filters.map(filter => filter.key), sortKeys, defaultOrdering, pageSizes: [25, 50, 100],
  });
  const params = { page: controls.page, pageSize: controls.pageSize, ordering: controls.ordering, ...controls.filters };
  const result = useQuery({
    queryKey: [scope, 'list', params],
    queryFn: ({ signal }) => load(params, signal),
    placeholderData: keepPreviousData,
  });
  const filtered = Object.values(controls.filters).some(Boolean);

  return <section className="grid gap-6">
    <Header title={title} description={description} action={action} />
    <form className="flex flex-wrap items-end gap-3" key={JSON.stringify([controls.filters, filters])} onSubmit={event => {
      const form = readForm(event);
      controls.setFilters(Object.fromEntries(filters.map(filter => [filter.key, formText(form, filter.key)])));
    }}>
      {filters.map(filter => <Field key={filter.key} name={filter.name}>
        {filter.choices
          ? <select className={inputClass} name={filter.key} defaultValue={controls.filters[filter.key]}>
            <option value="">All</option><Choices choices={filter.choices} />
          </select>
          : <input className={inputClass} name={filter.key} defaultValue={controls.filters[filter.key]} maxLength={100} />}
      </Field>)}
      <Button type="submit" variant="outline">Apply filters</Button>
    </form>
    <DataTable label={title} columns={columns} rows={result.data?.data ?? []} rowCount={result.data?.pagination.total ?? 0}
      controls={controls} getRowId={row => row.id} isLoading={result.isPending} isError={result.isError}
      onRetry={() => void result.refetch()} emptyTitle={filtered ? 'No records match these filters' : emptyTitle} />
  </section>;
}
