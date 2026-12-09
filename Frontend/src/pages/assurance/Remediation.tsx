import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { assuranceApi, type ActionRow } from '../../api/assurance';
import { Button } from '../../components/primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { useCapabilities } from '../../hooks/useCapabilities';
import { formatDateTime, formatDay } from '../../lib/format';
import {
  AssuranceList, Choices, EvidenceDownload, Field, FormError, Header, linkClass, Panel,
} from './AssuranceLayout';
import { evidenceTypes, formText, inputClass, label, readForm } from './form';

const statusLabel = (status: string) => status === 'submitted' ? 'Evidence submitted' : label(status);
const columns: ColumnDef<ActionRow>[] = [
  { id: 'number', header: 'Corrective action', cell: ({ row: { original } }) => <div>
    <Link className={linkClass} to={`/remediation/${original.id}`}>{original.title}</Link>
    <p className="font-mono text-xs text-muted-foreground">{original.reference}</p>
  </div> },
  { accessorKey: 'status', header: 'Status', cell: ({ row }) => <StatusBadge tone={row.original.status === 'closed' ? 'success' : 'info'}>{statusLabel(row.original.status)}</StatusBadge> },
  { accessorKey: 'priority', header: 'Priority', cell: ({ row }) => label(row.original.priority) },
  { id: 'owner', header: 'Owner', cell: ({ row }) => row.original.owner.name },
  { accessorKey: 'dueDate', header: 'Due date', cell: ({ row: { original } }) => <div className="flex flex-wrap items-center gap-2">
    {formatDay(original.dueDate)}
    {original.overdue && <StatusBadge tone="danger">{original.daysOverdue}d overdue</StatusBadge>}
  </div> },
];

export function Remediation() {
  const capabilities = useCapabilities();
  return <AssuranceList scope="remediation" title="Remediation" description="Track corrective actions, due dates and closure evidence."
    action={capabilities.data?.capabilities.includes('assign_remediation') && <Button asChild><Link to="/remediation/new">Assign action</Link></Button>}
    columns={columns} load={assuranceApi.actions} sortKeys={['number', 'priority', 'dueDate']} defaultOrdering="dueDate"
    emptyTitle="No corrective actions yet"
    filters={[
      { key: 'search', name: 'Action title or reference' },
      { key: 'status', name: 'Status', choices: ['active', 'open', 'in_progress', 'submitted', 'closed'].map(value => ({ value, label: statusLabel(value) })) },
      { key: 'overdue', name: 'Due date', choices: [{ value: '1', label: 'Overdue only' }] },
    ]} />;
}

export function NewAction() {
  const [params] = useSearchParams();
  const finding = params.get('finding');
  const investigation = params.get('case');
  const navigate = useNavigate();
  const client = useQueryClient();
  const options = useQuery({
    queryKey: ['remediation', 'options'], queryFn: ({ signal }) => assuranceApi.actionOptions(signal),
  });
  const mutation = useMutation({
    mutationFn: assuranceApi.assignAction,
    onSuccess: result => {
      void client.invalidateQueries({ queryKey: ['remediation', 'list'] });
      navigate(`/remediation/${result.id}`);
    },
  });
  if (options.isPending) return <PageSkeleton label="Loading assignment options" />;
  if (options.isError) return <ErrorState title="Unable to load assignment options" onRetry={() => void options.refetch()} />;
  return <section className="grid max-w-3xl gap-6">
    <Header title="Assign corrective action" />
    {!options.data.owners.length ? <EmptyState title="No eligible business owners" description="An active Business Owner in your organization is required." /> :
      <form className="grid gap-4 rounded-lg border border-border bg-card p-5" onSubmit={event => {
        const form = readForm(event);
        mutation.mutate({
          title: formText(form, 'title'), description: formText(form, 'description'), dueDate: formText(form, 'dueDate'),
          priority: formText(form, 'priority'), ownerId: formText(form, 'owner'),
          reviewerId: formText(form, 'reviewer') || null, findingId: finding, caseId: investigation,
        });
      }}>
        <Field name="Action title"><input name="title" className={inputClass} required maxLength={200} /></Field>
        <Field name="Instructions"><textarea name="description" className={inputClass} rows={4} maxLength={5000} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field name="Business owner"><select name="owner" className={inputClass} required defaultValue="">
            <option value="" disabled>Choose owner</option>
            <Choices choices={options.data.owners.map(person => ({ value: person.id, label: person.name }))} />
          </select></Field>
          <Field name="Reviewer"><select name="reviewer" className={inputClass}>
            <option value="">Assign me as reviewer</option>
            <Choices choices={options.data.reviewers.map(person => ({ value: person.id, label: person.name }))} />
          </select></Field>
          <Field name="Priority"><select name="priority" className={inputClass} defaultValue="medium"><Choices choices={options.data.priorities} /></select></Field>
          <Field name="Due date"><input name="dueDate" className={inputClass} type="date" required /></Field>
        </div>
        <FormError error={mutation.error} />
        <Button type="submit" className="justify-self-start" disabled={mutation.isPending}>Assign action</Button>
      </form>}
  </section>;
}

export function ActionDetail() {
  const { id = '' } = useParams();
  const client = useQueryClient();
  const key = ['remediation', 'detail', id] as const;
  const result = useQuery({ queryKey: key, queryFn: ({ signal }) => assuranceApi.action(id, signal) });
  const capabilities = useCapabilities();
  const mutation = useMutation({
    mutationFn: ({ step, data }: { step: 'start' | 'evidence' | 'review'; data?: object }) =>
      assuranceApi.actionStep(id, step, data),
    onSuccess: detail => {
      client.setQueryData(key, detail);
      void client.invalidateQueries({ queryKey: ['remediation', 'list'] });
    },
  });
  if (result.isPending) return <PageSkeleton label="Loading corrective action" />;
  if (result.isError) return <ErrorState title="Unable to load corrective action" onRetry={() => void result.refetch()} />;
  const item = result.data;

  return <section className="grid gap-6">
    <Header title={item.title} description={`${item.reference} · ${label(item.priority)} priority`}
      action={<StatusBadge>{statusLabel(item.status)}</StatusBadge>} />
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="grid gap-5">
        <Panel title="Action details">
          {item.description && <p className="whitespace-pre-wrap break-words text-sm">{item.description}</p>}
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div><dt className="text-muted-foreground">Owner</dt><dd>{item.owner.name}</dd></div>
            <div><dt className="text-muted-foreground">Reviewer</dt><dd>{item.reviewer?.name ?? 'Unassigned'}</dd></div>
            <div><dt className="text-muted-foreground">Due date</dt><dd>{formatDay(item.dueDate)}</dd></div>
          </dl>
          {item.overdue && <StatusBadge tone="danger">{item.daysOverdue} days overdue</StatusBadge>}
          {capabilities.data?.capabilities.includes('investigate') && (
            <div className="flex flex-wrap gap-3 text-sm">
              {item.finding && <Link className={linkClass} to={`/findings/${item.finding.id}`}>{item.finding.title}</Link>}
              {item.case && <Link className={linkClass} to={`/investigations/${item.case.id}`}>{item.case.reference}</Link>}
            </div>
          )}
        </Panel>
        {(item.can.start || item.can.submit || item.can.review) && <Panel title="Next step">
          <FormError error={mutation.error} />
          {item.can.start && <Button variant="outline" disabled={mutation.isPending}
            onClick={() => mutation.mutate({ step: 'start' })}>Start work</Button>}
          {item.can.submit && <form className="grid gap-3" onSubmit={event => {
            const data = readForm(event);
            const file = data.get('file');
            if (file instanceof File && !file.name) data.delete('file');
            mutation.mutate({ step: 'evidence', data });
          }}>
            <Field name="Work completed"><textarea name="note" className={inputClass} rows={4} required maxLength={4000} /></Field>
            <Field name="Evidence file (optional)"><input name="file" className={inputClass} type="file" accept={evidenceTypes} /></Field>
            <Button type="submit" disabled={mutation.isPending} className="justify-self-start">Submit evidence</Button>
          </form>}
          {item.can.review && <form className="grid gap-3" onSubmit={event => {
            const form = readForm(event);
            mutation.mutate({ step: 'review', data: { decision: formText(form, 'decision'), comment: formText(form, 'comment') } });
          }}>
            <Field name="Decision"><select name="decision" className={inputClass} defaultValue="" required>
              <option value="" disabled>Choose decision</option><option value="close">Close action</option><option value="return">Return for more evidence</option>
            </select></Field>
            <Field name="Review comment"><textarea name="comment" className={inputClass} rows={4} required maxLength={4000} /></Field>
            <Button type="submit" disabled={mutation.isPending} className="justify-self-start">Record decision</Button>
          </form>}
        </Panel>}
      </div>
      <Panel title="Evidence and decisions">
        {!item.history.length && <p className="text-sm text-muted-foreground">No evidence or decisions recorded.</p>}
        <ol className="divide-y divide-border">{item.history.map(entry => <li key={entry.id} className="space-y-2 py-3 text-sm">
          <p className="font-medium">{label(entry.kind)}</p>
          <p className="text-xs text-muted-foreground">{entry.author} · {formatDateTime(entry.createdAt)}</p>
          <p className="whitespace-pre-wrap break-words">{entry.note}</p>
          {entry.file && <EvidenceDownload path={`remediation/${id}/evidence/${entry.id}`} filename={entry.file.name} />}
        </li>)}</ol>
      </Panel>
    </div>
  </section>;
}
