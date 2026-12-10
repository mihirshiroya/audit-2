import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { MessagesSquare, SendHorizontal } from 'lucide-react';
import { useState, type KeyboardEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { assistantApi, assistantKeys, type AgentRun } from '../../api/assistant';
import { AnswerCard } from '../../components/assistant/AnswerCard';
import { Button } from '../../components/primitives/button';
import { DemoDataBanner, EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { formatDateTime } from '../../lib/format';
import { FormError, Header, Panel } from '../assurance/AssuranceLayout';
import { inputClass } from '../assurance/form';

const SUGGESTIONS = [
  'Which vendors have the highest risk right now?',
  'Which policy clauses cover duplicate payments?',
  'Show overdue remediation actions',
  'Which controls have not been tested?',
];

export default function Assistant() {
  const [params] = useSearchParams();
  const findingId = params.get('finding');
  const [message, setMessage] = useState('');
  const [answers, setAnswers] = useState<AgentRun[]>([]);
  const queryClient = useQueryClient();
  const history = useQuery({ queryKey: assistantKeys.runs, queryFn: ({ signal }) => assistantApi.runs(signal) });
  const ask = useMutation({
    mutationFn: (question: string) => assistantApi.ask(question, findingId),
    onSuccess: run => {
      setAnswers(current => [run, ...current]);
      setMessage('');
      void queryClient.invalidateQueries({ queryKey: assistantKeys.runs });
    },
  });

  const submit = (question = message) => {
    const trimmed = question.trim();
    if (trimmed && !ask.isPending) ask.mutate(trimmed);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    submit();
  };

  return (
    <section className="grid gap-6">
      <Header
        title="Assistant"
        description="Ask about findings, vendors, controls and policies. Answers are gathered with read-only tools and cite every source."
      />
      <DemoDataBanner>Answers draw only on this organization&apos;s seeded audit data and policy clauses. Treat every answer as a draft.</DemoDataBanner>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="grid min-w-0 gap-5">
          <form
            className="grid gap-3 rounded-lg border border-border bg-card p-4"
            onSubmit={event => { event.preventDefault(); submit(); }}
          >
            <label htmlFor="assistant-question" className="text-sm font-medium">
              Your question{findingId && <span className="font-normal text-muted-foreground"> · about <Link className="text-primary underline-offset-4 hover:underline" to={`/findings/${findingId}`}>this finding</Link></span>}
            </label>
            <textarea
              id="assistant-question"
              className={`${inputClass} min-h-24 resize-y leading-relaxed`}
              maxLength={1000}
              value={message}
              onChange={event => setMessage(event.target.value)}
              onKeyDown={onKeyDown}
              placeholder="e.g. Why was TXN-000123 flagged?"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap gap-2">
                {SUGGESTIONS.map(suggestion => (
                  <button
                    key={suggestion}
                    type="button"
                    disabled={ask.isPending}
                    onClick={() => submit(suggestion)}
                    className="rounded-full border border-border px-3 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
              <Button type="submit" disabled={ask.isPending || !message.trim()}>
                <SendHorizontal aria-hidden="true" /> {ask.isPending ? 'Gathering sources' : 'Ask'}
              </Button>
            </div>
            <FormError error={ask.error} />
          </form>
          <div aria-live="polite" className="grid gap-5">
            {answers.length === 0 && !ask.isPending && (
              <div className="rounded-lg border border-border bg-card">
                <EmptyState icon={MessagesSquare} title="Ask your first question" description="Answers appear here with numbered sources you can open." />
              </div>
            )}
            {ask.isPending && <PageSkeleton label="Gathering sources" rows={2} />}
            {answers.map(run => <AnswerCard key={run.id} run={run} />)}
          </div>
        </div>
        <aside className="grid gap-5">
          <Panel title="Recent runs">
            {history.isPending ? <PageSkeleton label="Loading runs" rows={3} />
              : history.isError ? <ErrorState title="Unable to load runs" onRetry={() => void history.refetch()} />
              : history.data.runs.length === 0 ? <p className="text-sm text-muted-foreground">No runs yet.</p>
              : (
                <ul className="grid divide-y divide-border">
                  {history.data.runs.slice(0, 10).map(run => (
                    <li key={run.id} className="grid gap-0.5 py-2">
                      <Link to={`/assistant/runs/${run.id}`} className="line-clamp-2 text-sm font-medium text-primary underline-offset-4 hover:underline">{run.question}</Link>
                      <span className="text-xs text-muted-foreground">{formatDateTime(run.createdAt)}{run.user ? ` · ${run.user.name}` : ''}</span>
                    </li>
                  ))}
                </ul>
              )}
          </Panel>
          {history.data && (
            <Panel title="Read-only tools">
              <ul className="grid gap-2 text-sm">
                {history.data.tools.map(tool => (
                  <li key={tool.name}>
                    <span className="font-mono text-xs text-foreground">{tool.name}</span>
                    <p className="text-xs leading-relaxed text-muted-foreground">{tool.description}</p>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </aside>
      </div>
    </section>
  );
}
