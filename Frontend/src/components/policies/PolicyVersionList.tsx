import type { Policy } from '../../api/policies';
import { formatDay } from '../../lib/format';
import { StatusBadge } from '../workspace/StatusBadge';
import { effectiveRange } from './quote';

interface PolicyVersionListProps {
  policies: Policy[];
  selectedVersionId: string;
  onSelect: (policyId: string, versionId: string) => void;
}

const today = () => new Date().toISOString().slice(0, 10);

export function PolicyVersionList({ policies, selectedVersionId, onSelect }: PolicyVersionListProps) {
  const now = today();
  return (
    <nav aria-label="Policy versions" className="flex flex-col gap-4">
      {policies.map(policy => (
        <section key={policy.id} aria-labelledby={`policy-${policy.id}`} className="rounded-lg border border-border bg-card">
          <h2 id={`policy-${policy.id}`} className="border-b border-border px-4 py-3 text-sm font-semibold">{policy.title}</h2>
          <ul className="flex flex-col p-1.5">
            {policy.versions.map(version => {
              const selected = version.id === selectedVersionId;
              const inForce = version.effectiveFrom <= now && (!version.effectiveTo || version.effectiveTo >= now);
              return (
                <li key={version.id}>
                  <button
                    type="button"
                    aria-current={selected ? 'true' : undefined}
                    onClick={() => onSelect(policy.id, version.id)}
                    className={`flex w-full flex-col gap-1 rounded-md px-3 py-2 text-left transition-colors ${
                      selected ? 'bg-primary/10' : 'hover:bg-muted'
                    }`}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className={`text-sm font-medium ${selected ? 'text-primary' : 'text-foreground'}`}>Version {version.label}</span>
                      {inForce && <StatusBadge tone="success">In force</StatusBadge>}
                    </span>
                    <span className="text-xs text-muted-foreground">{effectiveRange(version.effectiveFrom, version.effectiveTo, formatDay)}</span>
                    <span className="text-xs text-muted-foreground">
                      {version.clauseCount} {version.chunking === 'clauses' ? 'clauses' : 'passages'} · {version.sourceType.toUpperCase()}
                      {version.pageCount ? ` · ${version.pageCount} ${version.pageCount === 1 ? 'page' : 'pages'}` : ''}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </nav>
  );
}
