import { useQuery } from '@tanstack/react-query';
import { FileText } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { policiesApi, type Policy } from '../../api/policies';
import { queryKeys } from '../../api/queryKeys';
import { ClauseBrowser } from '../../components/policies/ClauseBrowser';
import { PolicyUploadPanel } from '../../components/policies/PolicyUploadPanel';
import { PolicyVersionList } from '../../components/policies/PolicyVersionList';
import { DemoDataBanner, EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { useCapabilities } from '../../hooks/useCapabilities';

export default function Policies() {
  const access = useCapabilities();
  const canUpload = Boolean(access.data?.capabilities.includes('upload_data'));
  const [params, setParams] = useSearchParams();

  const policies = useQuery({ queryKey: queryKeys.policies.list(), queryFn: ({ signal }) => policiesApi.list(signal) });

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next, { replace: true });
  };

  const list = policies.data ?? [];
  const selectedPolicy = list.find(policy => policy.id === params.get('policy')) ?? list[0];
  const selectedVersion =
    selectedPolicy?.versions.find(version => version.id === params.get('version')) ?? selectedPolicy?.versions[0];

  const onUploaded = (policy: Policy) =>
    update({ policy: policy.id, version: policy.versions[0]?.id ?? '', clause: '', q: '' });

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">Policies</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted-foreground text-pretty">
          Versioned policy documents and their clauses. Each finding is assessed against the version in force on the
          date it happened.
        </p>
      </header>
      <DemoDataBanner>The seeded Procure-to-Pay Policy is fictional and written for this demo.</DemoDataBanner>

      {policies.isPending ? (
        <PageSkeleton label="Loading policies" rows={5} />
      ) : policies.isError ? (
        <ErrorState title="Unable to load policies" onRetry={() => void policies.refetch()} />
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
          <div className="flex min-w-0 flex-col gap-6">
            {list.length > 0 && (
              <PolicyVersionList
                policies={list}
                selectedVersionId={selectedVersion?.id ?? ''}
                onSelect={(policy, version) => update({ policy, version, clause: '', q: '' })}
              />
            )}
            {canUpload && <PolicyUploadPanel policies={list} onUploaded={onUploaded} />}
          </div>
          {selectedPolicy && selectedVersion ? (
            <ClauseBrowser
              key={`${selectedVersion.id}:${params.get('q') ?? ''}`}
              policyId={selectedPolicy.id}
              versionId={selectedVersion.id}
              search={params.get('q') ?? ''}
              selectedClause={params.get('clause') ?? ''}
              onSearch={q => update({ q, clause: '' })}
              onSelectClause={clause => update({ clause })}
            />
          ) : (
            <div className="rounded-lg border border-border bg-card">
              <EmptyState
                icon={FileText}
                title="No policies yet"
                description={canUpload
                  ? 'Upload a policy to browse its clauses and cite them in finding assessments.'
                  : 'An Auditor or Admin can upload the policies findings are assessed against.'}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
