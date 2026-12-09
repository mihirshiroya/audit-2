import { Database } from 'lucide-react';
import { SOURCE_SYSTEMS, type Dataset } from '../../api/datasets';
import { formatCount, formatDateTime } from '../../lib/format';
import { EmptyState } from '../workspace/Feedback';
import { VersionStatusBadge } from './VersionStatusBadge';

interface DatasetVersionsProps {
  datasets: Dataset[];
  selectedVersionId?: string;
  onSelect: (datasetId: string, versionId: string) => void;
}

export function DatasetVersions({ datasets, selectedVersionId, onSelect }: DatasetVersionsProps) {
  return (
    <section aria-labelledby="versions-title" className="flex flex-col gap-3">
      <h2 id="versions-title" className="text-lg font-semibold tracking-tight">Dataset versions</h2>
      {datasets.length === 0 ? (
        <div className="rounded-lg border border-border bg-card">
          <EmptyState icon={Database} title="No datasets yet" description="Upload the procure-to-pay CSVs to create the first version." />
        </div>
      ) : (
        <ul className="flex flex-col gap-3">
          {datasets.map(dataset => (
            <li key={dataset.id} className="rounded-lg border border-border bg-card">
              <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border px-4 py-3">
                <h3 className="text-sm font-semibold">{dataset.name}</h3>
                <span className="text-xs text-muted-foreground">{SOURCE_SYSTEMS[dataset.sourceSystem] ?? dataset.sourceSystem}</span>
              </div>
              <ul aria-label={`${dataset.name} versions`} className="divide-y divide-border">
                {dataset.versions.map(version => {
                  const selected = version.id === selectedVersionId;
                  return (
                    <li key={version.id}>
                      <button
                        type="button"
                        aria-current={selected ? 'true' : undefined}
                        onClick={() => onSelect(dataset.id, version.id)}
                        className={`flex w-full flex-wrap items-center justify-between gap-2 px-4 py-3 text-left text-sm transition-colors hover:bg-muted ${
                          selected ? 'bg-secondary' : ''
                        }`}
                      >
                        <span className="flex items-center gap-3">
                          <span className="font-mono text-xs">v{version.number}</span>
                          <VersionStatusBadge status={version.status} />
                        </span>
                        <span className="flex flex-col items-end text-xs text-muted-foreground">
                          <span className="tabular-nums">
                            {version.totals ? `${formatCount(version.totals.accepted)} accepted · ${formatCount(version.totals.rejected)} rejected` : `${version.files.length} files`}
                          </span>
                          <span>{formatDateTime(version.createdAt)}</span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
