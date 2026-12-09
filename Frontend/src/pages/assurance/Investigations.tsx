import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { assuranceApi, type CaseRow } from '../../api/assurance';
import { Button } from '../../components/primitives/button';
import { ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { useCapabilities } from '../../hooks/useCapabilities';
import { formatBytes, formatDateTime } from '../../lib/format';
import {
  AssuranceList, Choices, EvidenceDownload, Field, FindingLinks, FormError, Header, linkClass, Panel,
} from './AssuranceLayout';
import { evidenceTypes, formText, inputClass, label, readForm } from './form';

const columns: ColumnDef<CaseRow>[] = [
  { id: 'number', header: 'Case', cell: ({ row: { original } }) => <div>
    <Link className={linkClass} to={`/investigations/${original.id}`}>{original.title}</Link>
    <p className="font-mono text-xs text-muted-foreground">{original.reference}</p>
  </div> },
  { accessorKey: 'status', header: 'Status', cell: ({ row }) => <StatusBadge>{label(row.original.status)}</StatusBadge> },
  { accessorKey: 'priority', header: 'Priority', cell: ({ row }) => label(row.original.priority) },
  { id: 'assignee', header: 'Assigned to', cell: ({ row }) => row.original.assignee?.name ?? 'Unassigned' },
  { accessorKey: 'findingCount', header: 'Findings' },
  { accessorKey: 'updatedAt', header: 'Updated', cell: ({ row }) => formatDateTime(row.original.updatedAt) },
];

const caseOptions = ['cases', 'options'] as const;

export function Investigations() {
  const options = useQuery({ queryKey: caseOptions, queryFn: ({ signal }) => assuranceApi.caseOptions(signal) });
  return <AssuranceList scope="cases" title="Investigations" description="Assign investigators, review evidence and record the outcome of each case."
    action={<Button asChild><Link to="/investigations/new">Open case</Link></Button>}
    columns={columns} load={assuranceApi.cases} sortKeys={['number', 'priority', 'updatedAt']} defaultOrdering="-updatedAt"
    emptyTitle="No investigation cases yet" filters={[
      { key: 'search', name: 'Case title or reference' },
      { key: 'status', name: 'Status', choices: [{ value: 'active', label: 'Active' }, ...(options.data?.statuses ?? [])] },
      { key: 'assignee', name: 'Investigator', choices: [
        { value: 'me', label: 'Assigned to me' }, { value: 'none', label: 'Unassigned' },
        ...(options.data?.assignees.map(person => ({ value: person.id, label: person.name })) ?? []),
      ] },
    ]} />;
}

export function NewCase() {
  const [params] = useSearchParams();
  const finding = params.get('finding');
  const navigate = useNavigate();
  const client = useQueryClient();
  const options = useQuery({ queryKey: caseOptions, queryFn: ({ signal }) => assuranceApi.caseOptions(signal) });
  const mutation = useMutation({
    mutationFn: assuranceApi.openCase,
    onSuccess: result => {
      void client.invalidateQueries({ queryKey: ['cases'] });
      navigate(`/investigations/${result.id}`);
    },
  });
  if (options.isPending) return <PageSkeleton label="Loading case options" />;
  if (options.isError) return <ErrorState title="Unable to load case options" onRetry={() => void options.refetch()} />;

  return <section className="grid max-w-3xl gap-6">
    <Header title="Open case" description={finding ? 'This case will link to the finding you opened it from.' : undefined} />
    <form className="grid gap-4 rounded-lg border border-border bg-card p-5" onSubmit={event => {
      const form = readForm(event);
      mutation.mutate({
        title: formText(form, 'title'), description: formText(form, 'description'), priority: formText(form, 'priority'),
        assigneeId: formText(form, 'assigneeId') || null, findingIds: finding ? [finding] : [],
      });
    }}>
      <Field name="Case title"><input name="title" className={inputClass} required maxLength={200} /></Field>
      <Field name="Description"><textarea name="description" className={inputClass} rows={4} maxLength={5000} /></Field>
      <Field name="Priority"><select name="priority" className={inputClass} defaultValue="medium"><Choices choices={options.data.priorities} /></select></Field>
      <Field name="Investigator"><select name="assigneeId" className={inputClass}>
        <option value="">Unassigned</option>
        <Choices choices={options.data.assignees.map(person => ({ value: person.id, label: person.name }))} />
      </select></Field>
      <FormError error={mutation.error} />
      <Button type="submit" className="justify-self-start" disabled={mutation.isPending}>Open case</Button>
    </form>
  </section>;
}

export function InvestigationDetail() {
  const capabilities = useCapabilities();
  const { id = '' } = useParams();
  const client = useQueryClient();
  const key = ['cases', 'detail', id] as const;
  const result = useQuery({ queryKey: key, queryFn: ({ signal }) => assuranceApi.case(id, signal) });
  const options = useQuery({ queryKey: caseOptions, queryFn: ({ signal }) => assuranceApi.caseOptions(signal) });
  const mutation = useMutation({
    mutationFn: ({ step, data }: { step: 'update' | 'transition' | 'comments' | 'attachments'; data: object }) =>
      step === 'update' ? assuranceApi.updateCase(id, data) : assuranceApi.caseStep(id, step, data),
    onSuccess: detail => {
      client.setQueryData(key, detail);
      void client.invalidateQueries({ queryKey: ['cases', 'list'] });
    },
  });
  if (result.isPending) return <PageSkeleton label="Loading case" />;
  if (result.isError) return <ErrorState title="Unable to load case" onRetry={() => void result.refetch()} />;
  const item = result.data;
  const editable = item.status !== 'closed';

  return <section className="grid gap-6">
    <Header title={item.title} description={`${item.reference} · ${label(item.priority)} priority · ${item.assignee?.name ?? 'Unassigned'}`}
      action={<div className="flex flex-wrap items-center gap-3">
        <StatusBadge>{label(item.status)}</StatusBadge>
        {capabilities.data?.capabilities.includes('assign_remediation') &&
          <Button asChild variant="outline"><Link to={`/remediation/new?case=${id}`}>Assign corrective action</Link></Button>}
      </div>} />
    {item.description && <p className="whitespace-pre-wrap break-words text-sm">{item.description}</p>}
    <FormError error={mutation.error} />
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="grid gap-5">
        <Panel title="Linked findings"><FindingLinks findings={item.findings} /></Panel>
        <Panel title="Evidence">
          {!item.attachments.length && <p className="text-sm text-muted-foreground">No evidence files attached.</p>}
          {item.attachments.map(file => <div key={file.id} className="grid gap-1">
            <EvidenceDownload path={`cases/${id}/attachments/${file.id}`} filename={file.name} />
            <p className="text-xs text-muted-foreground">{formatBytes(file.sizeBytes)} · {file.uploadedBy} · {formatDateTime(file.createdAt)}</p>
          </div>)}
          {editable && <form className="grid gap-3" key={item.attachments.length} onSubmit={event => {
            mutation.mutate({ step: 'attachments', data: readForm(event) });
          }}>
            <Field name="Evidence file"><input name="file" className={inputClass} type="file" accept={evidenceTypes} required /></Field>
            <Button type="submit" variant="outline" disabled={mutation.isPending} className="justify-self-start">Attach evidence</Button>
          </form>}
        </Panel>
        <Panel title="Comments">
          {!item.comments.length && <p className="text-sm text-muted-foreground">No comments yet.</p>}
          <ul className="divide-y divide-border">{item.comments.map(comment => <li key={comment.id} className="space-y-1 py-2 text-sm">
            <p className="text-muted-foreground">{comment.author} · {formatDateTime(comment.createdAt)}</p>
            <p className="whitespace-pre-wrap break-words">{comment.body}</p>
          </li>)}</ul>
          {editable && <form className="grid gap-3" key={item.comments.length} onSubmit={event => {
            const form = readForm(event);
            mutation.mutate({ step: 'comments', data: { body: formText(form, 'comment') } });
          }}>
            <Field name="New comment"><textarea name="comment" className={inputClass} rows={3} required maxLength={4000} /></Field>
            <Button type="submit" variant="outline" disabled={mutation.isPending} className="justify-self-start">Post comment</Button>
          </form>}
        </Panel>
      </div>
      <div className="grid gap-5">
        {editable && <Panel title="Case workflow">
          {options.isPending && <PageSkeleton label="Loading investigators" rows={2} />}
          {options.isError && <ErrorState title="Unable to load investigators" onRetry={() => void options.refetch()} />}
          {options.data && <form className="grid gap-3" key={item.assignee?.id ?? 'unassigned'} onSubmit={event => {
            const form = readForm(event);
            mutation.mutate({ step: 'update', data: { assigneeId: formText(form, 'assignee') || null } });
          }}>
            <Field name="Investigator"><select name="assignee" className={inputClass} defaultValue={item.assignee?.id ?? ''}>
              <option value="">Unassigned</option>
              <Choices choices={options.data.assignees.map(person => ({ value: person.id, label: person.name }))} />
            </select></Field>
            <Button type="submit" variant="outline" disabled={mutation.isPending}>Save assignment</Button>
          </form>}
          <form className="grid gap-3 border-t border-border pt-4" key={item.status} onSubmit={event => {
            const form = readForm(event);
            mutation.mutate({ step: 'transition', data: { status: formText(form, 'status'), note: formText(form, 'note') } });
          }}>
            <Field name="Next status"><select name="status" className={inputClass} required defaultValue="">
              <option value="" disabled>Choose status</option>
              <Choices choices={item.allowedTransitions.map(value => ({ value, label: label(value) }))} />
            </select></Field>
            <Field name="Transition note"><textarea name="note" className={inputClass} maxLength={2000} rows={2} /></Field>
            <Button type="submit" disabled={mutation.isPending}>Update status</Button>
          </form>
        </Panel>}
        <Panel title="Activity">
          {!item.activity.length && <p className="text-sm text-muted-foreground">No activity yet.</p>}
          <ol className="divide-y divide-border">{item.activity.map(entry => <li key={entry.id} className="space-y-1 py-2 text-sm">
            <p className="break-words font-medium">{entry.message}</p>
            <p className="text-xs text-muted-foreground">{entry.actor} · {formatDateTime(entry.createdAt)}</p>
            {entry.data.note && <p className="whitespace-pre-wrap break-words text-muted-foreground">{entry.data.note}</p>}
          </li>)}</ol>
        </Panel>
      </div>
    </div>
  </section>;
}
