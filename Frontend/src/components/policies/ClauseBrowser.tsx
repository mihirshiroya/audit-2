import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { FileSearch, Search } from 'lucide-react';
import { useState } from 'react';
import { policiesApi } from '../../api/policies';
import { queryKeys } from '../../api/queryKeys';
import { formatBytes, formatDay } from '../../lib/format';
import { EmptyState, ErrorState, PageSkeleton } from '../workspace/Feedback';
import { ClauseText } from './ClauseText';
import { effectiveRange } from './quote';

interface ClauseBrowserProps {
  policyId: string;
  versionId: string;
  search: string;
  selectedClause: string;
  onSearch: (search: string) => void;
  onSelectClause: (clauseId: string) => void;
}

export function ClauseBrowser({ policyId, versionId, search, selectedClause, onSearch, onSelectClause }: ClauseBrowserProps) {
  const [draft, setDraft] = useState(search);
  const query = useQuery({
    queryKey: queryKeys.policies.clauses(policyId, versionId, search),
    queryFn: ({ signal }) => policiesApi.clauses(policyId, { version: versionId, search }, signal),
    placeholderData: keepPreviousData,
  });

  if (query.isPending) return <PageSkeleton label="Loading clauses" rows={6} />;
  if (query.isError) return <ErrorState title="Unable to load the clauses" onRetry={() => void query.refetch()} />;

  const { policy, version, clauses } = query.data;
  const active = clauses.find(clause => clause.clauseId === selectedClause) ?? clauses[0];

  return (
    <section aria-labelledby="clauses-title" className="flex min-w-0 flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 id="clauses-title" className="text-lg font-semibold tracking-tight">{policy.title} v{version.label}</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            In force {effectiveRange(version.effectiveFrom, version.effectiveTo, formatDay)} · {version.sourceName} · {formatBytes(version.sizeBytes)}
          </p>
        </div>
        <form
          role="search"
          className="relative w-full sm:w-64"
          onSubmit={event => { event.preventDefault(); onSearch(draft.trim()); }}
        >
          <label htmlFor="clause-search" className="sr-only">Search clauses</label>
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <input
            id="clause-search"
            type="search"
            value={draft}
            maxLength={200}
            onChange={event => {
              setDraft(event.target.value);
              if (!event.target.value) onSearch('');
            }}
            placeholder="Search clauses"
            className="h-10 w-full rounded-md border border-input bg-background pl-9 pr-3 text-sm text-foreground placeholder:text-muted-foreground"
          />
        </form>
      </header>

      {version.chunking === 'tokens' && (
        <p className="rounded-md bg-muted px-4 py-2.5 text-xs leading-relaxed text-muted-foreground">
          This document had no numbered clauses, so it was split into passages of roughly 300 to 400 tokens.
        </p>
      )}

      {clauses.length === 0 ? (
        <div className="rounded-lg border border-border bg-card">
          <EmptyState icon={FileSearch} title="No clauses match" description={`Nothing in this version mentions “${search}”.`} />
        </div>
      ) : (
        <div className="grid min-w-0 gap-4 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]">
          <ul aria-label="Clauses" className="flex max-h-[32rem] flex-col overflow-y-auto rounded-lg border border-border bg-card p-1.5">
            {clauses.map(clause => {
              const selected = clause.id === active?.id;
              return (
                <li key={clause.id}>
                  <button
                    type="button"
                    aria-current={selected ? 'true' : undefined}
                    onClick={() => onSelectClause(clause.clauseId)}
                    className={`flex w-full items-baseline gap-3 rounded-md px-3 py-2 text-left text-sm transition-colors ${
                      selected ? 'bg-primary/10 text-primary' : 'text-foreground hover:bg-muted'
                    }`}
                  >
                    <span className="w-14 shrink-0 font-mono text-xs">{clause.clauseId}</span>
                    <span className="truncate">{clause.title || clause.text.slice(0, 60)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
          {active && (
            <article aria-labelledby="clause-preview-title" className="flex min-w-0 flex-col gap-3 rounded-lg border border-border bg-card p-5">
              <div>
                <p className="font-mono text-xs text-muted-foreground">
                  Clause {active.clauseId}
                  {active.section ? ` · ${active.section}` : ''}
                  {active.page != null ? ` · page ${active.page}` : ''}
                </p>
                <h3 id="clause-preview-title" className="mt-1 text-base font-semibold text-balance">
                  {active.title || `Clause ${active.clauseId}`}
                </h3>
              </div>
              <ClauseText text={active.text} quote={search && active.text.toLowerCase().includes(search.toLowerCase()) ? search : null} />
            </article>
          )}
        </div>
      )}
    </section>
  );
}
