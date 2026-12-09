import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { assuranceApi } from '../../api/assurance';
import { Button } from '../../components/primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { formatDay } from '../../lib/format';
import { Choices, Field, FormError, Header, linkClass, Panel } from './AssuranceLayout';
import { formText, inputClass, label, readForm } from './form';

const matrixKey = ['controls', 'matrix'] as const;
const design = [
  { value: 'not_tested', label: 'Not tested' }, { value: 'effective', label: 'Adequate' },
  { value: 'ineffective', label: 'Inadequate' }, { value: 'insufficient_evidence', label: 'Insufficient evidence' },
];
const operating = [
  { value: 'not_tested', label: 'Not tested' }, { value: 'effective', label: 'Effective' },
  { value: 'ineffective', label: 'Ineffective' }, { value: 'insufficient_evidence', label: 'Insufficient evidence' },
];
const designLabel = (value?: string) => design.find(choice => choice.value === value)?.label ?? 'Not tested';
const cell = 'px-4 py-3 text-left align-top';

export function Controls() {
  const matrix = useQuery({ queryKey: matrixKey, queryFn: ({ signal }) => assuranceApi.controls(signal) });
  return <section className="grid gap-6">
    <Header title="Controls" description="Review the risk and control matrix. Record design adequacy and operating effectiveness separately." />
    {matrix.isPending && <PageSkeleton label="Loading control matrix" />}
    {matrix.isError && <ErrorState title="Unable to load control matrix" onRetry={() => void matrix.refetch()} />}
    {matrix.data?.length === 0 && <EmptyState title="No controls in the matrix" />}
    {!!matrix.data?.length && <div className="overflow-x-auto rounded-lg border border-border bg-card">
      <table aria-label="Risk and control matrix" className="w-full min-w-[60rem] text-sm">
        <thead className="bg-muted text-muted-foreground"><tr>
          {['Control', 'Mapped risks', 'Design adequacy', 'Operating effectiveness', 'Findings', 'Last test'].map(name =>
            <th key={name} scope="col" className={cell}>{name}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-border">
          {matrix.data.map(control => <tr key={control.id}>
            <th scope="row" className={`${cell} max-w-60`}>
              <Link className={linkClass} to={`/controls/${control.id}`}>{control.title}</Link>
              <p className="mt-1 font-mono text-xs font-normal text-muted-foreground">{control.code}</p>
            </th>
            <td className={cell}><ul>{control.risks.map(risk => <li key={risk.id} title={risk.title}>{risk.code} · {label(risk.rating)}</li>)}</ul></td>
            <td className={cell}><StatusBadge>{designLabel(control.latestTest?.designResult)}</StatusBadge></td>
            <td className={cell}><StatusBadge>{label(control.latestTest?.operatingResult ?? 'not_tested')}</StatusBadge></td>
            <td className={cell}>
              {control.findings ? <Link className={linkClass} to={`/findings?control=${control.code}`}>{control.openFindings} open / {control.findings} total</Link> : '0'}
              <p className="mt-1 font-mono text-xs text-muted-foreground">{control.rules.join(', ')}</p>
            </td>
            <td className={cell}>{formatDay(control.latestTest?.testedOn)}</td>
          </tr>)}
        </tbody>
      </table>
    </div>}
  </section>;
}

export function ControlDetail() {
  const { id = '' } = useParams();
  const client = useQueryClient();
  const key = ['controls', 'tests', id] as const;
  const matrix = useQuery({ queryKey: matrixKey, queryFn: ({ signal }) => assuranceApi.controls(signal) });
  const control = matrix.data?.find(row => row.id === id);
  const tests = useQuery({ queryKey: key, queryFn: ({ signal }) => assuranceApi.tests(id, signal), enabled: Boolean(control) });
  const save = useMutation({
    mutationFn: (data: object) => assuranceApi.recordTest(id, data),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: matrixKey });
    },
  });
  if (matrix.isPending) return <PageSkeleton label="Loading control" />;
  if (matrix.isError) return <ErrorState title="Unable to load control" onRetry={() => void matrix.refetch()} />;
  if (!control) return <EmptyState title="Control unavailable" action={<Link to="/controls" className={linkClass}>View control matrix</Link>} />;

  return <section className="grid gap-6">
    <Header title={control.title} description={`${control.code} · ${control.ownerTitle} · ${control.frequency} · Policy clause ${control.policyClause}`}
      action={<Button asChild variant="outline"><Link to={`/findings?control=${control.code}`}>View linked findings</Link></Button>} />
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Panel title="Record control test">
        <form key={save.data?.id ?? 'new'} className="grid gap-4" onSubmit={event => {
          const form = readForm(event);
          save.mutate({
            designResult: formText(form, 'design'), operatingResult: formText(form, 'operating'), testedOn: formText(form, 'date'),
            sampleSize: Number(form.get('sample')), exceptions: Number(form.get('exceptions')),
            procedure: formText(form, 'procedure'), conclusion: formText(form, 'conclusion'),
          });
        }}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field name="Design adequacy"><select name="design" className={inputClass}><Choices choices={design} /></select></Field>
            <Field name="Operating effectiveness"><select name="operating" className={inputClass}><Choices choices={operating} /></select></Field>
            <Field name="Sample size"><input name="sample" type="number" min={0} defaultValue={0} required className={inputClass} /></Field>
            <Field name="Exceptions"><input name="exceptions" type="number" min={0} defaultValue={0} required className={inputClass} /></Field>
          </div>
          <Field name="Test date"><input name="date" type="date" className={inputClass} required /></Field>
          <Field name="Test procedure"><textarea name="procedure" rows={3} className={inputClass} maxLength={5000} required /></Field>
          <Field name="Conclusion"><textarea name="conclusion" rows={3} className={inputClass} maxLength={5000} /></Field>
          <FormError error={save.error} />
          <Button type="submit" disabled={save.isPending} className="justify-self-start">Record test</Button>
        </form>
      </Panel>
      <Panel title="Test history">
        {tests.isPending && <PageSkeleton label="Loading test history" rows={2} />}
        {tests.isError && <ErrorState title="Unable to load test history" onRetry={() => void tests.refetch()} />}
        {tests.data?.length === 0 && <p className="text-sm text-muted-foreground">No tests recorded.</p>}
        <ol className="divide-y divide-border">{tests.data?.map(test => <li key={test.id} className="space-y-2 py-3 text-sm">
          <p className="font-medium">{formatDay(test.testedOn)} · {test.testedBy}</p>
          <p>Design: {designLabel(test.designResult)} · Operating: {label(test.operatingResult)}</p>
          <p className="text-muted-foreground">{test.exceptions} exceptions in a sample of {test.sampleSize}</p>
          <p className="whitespace-pre-wrap break-words">{test.procedure}</p>
          {test.conclusion && <p className="whitespace-pre-wrap break-words text-muted-foreground">{test.conclusion}</p>}
        </li>)}</ol>
      </Panel>
    </div>
  </section>;
}
