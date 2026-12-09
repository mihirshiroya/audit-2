import { useQuery } from '@tanstack/react-query';
import { ArrowRight, MousePointerClick } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { datasetsApi } from '../../api/datasets';
import { queryKeys } from '../../api/queryKeys';
import { ColumnMapping } from '../../components/data/ColumnMapping';
import { DatasetVersions } from '../../components/data/DatasetVersions';
import { QualityProfile } from '../../components/data/QualityProfile';
import { UploadPanel } from '../../components/data/UploadPanel';
import { VersionStatusBadge } from '../../components/data/VersionStatusBadge';
import { Button } from '../../components/primitives/button';
import { DemoDataBanner, EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { useCapabilities } from '../../hooks/useCapabilities';
import { formatBytes, formatCount, formatDateTime } from '../../lib/format';

function VersionPanel({ datasetId, versionId, onSelect }: {
  datasetId: string;
  versionId: string;
  onSelect: (datasetId: string, versionId: string) => void;
}) {
  const access = useCapabilities();
  const version = useQuery({
    queryKey: queryKeys.datasets.version(datasetId, versionId),
    queryFn: ({ signal }) => datasetsApi.version(datasetId, versionId, signal),
  });

  if (version.isPending) return <PageSkeleton label="Loading dataset version" rows={6} />;
  if (version.isError) {
    return <ErrorState title="Unable to load this version" description="It may belong to another organization." onRetry={() => void version.refetch()} />;
  }
  const data = version.data;
  const canExplore = access.data?.capabilities.includes('investigate');

  return (
    <article aria-labelledby="version-title" className="flex flex-col gap-6">
      <header className="flex flex-wrap items-start justify-between gap-4 rounded-lg border border-border bg-card px-5 py-4">
        <div className="min-w-0">
          <div className="flex items-center gap-3">
            <h2 id="version-title" className="text-lg font-semibold tracking-tight">{data.datasetName} <span className="font-mono text-sm text-muted-foreground">v{data.number}</span></h2>
            <VersionStatusBadge status={data.status} />
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            Uploaded {formatDateTime(data.createdAt)} · {data.files.length} files ·{' '}
            {formatBytes(data.files.reduce((sum, file) => sum + file.sizeBytes, 0))} ·{' '}
            <span className="tabular-nums">{formatCount(data.files.reduce((sum, file) => sum + file.rowCount, 0))} rows</span>
          </p>
        </div>
        {data.status === 'loaded' && canExplore && (
          <Button asChild variant="outline" size="sm">
            <Link to={`/transactions?datasetVersion=${data.id}`}>Browse transactions <ArrowRight aria-hidden="true" /></Link>
          </Button>
        )}
      </header>

      {data.status !== 'loaded' && (
        <ColumnMapping key={`${data.id}-${data.validatedAt ?? ''}`} version={data} onValidated={result => onSelect(result.datasetId, result.id)} />
      )}
      {data.profile && Object.keys(data.profile).length > 0 && <QualityProfile profile={data.profile} />}
    </article>
  );
}

export default function DataSources() {
  const [params, setParams] = useSearchParams();
  const datasets = useQuery({ queryKey: queryKeys.datasets.list(), queryFn: ({ signal }) => datasetsApi.list(signal) });
  const datasetId = params.get('dataset') ?? '';
  const versionId = params.get('version') ?? '';

  const select = (nextDataset: string, nextVersion: string) => {
    setParams({ dataset: nextDataset, version: nextVersion }, { preventScrollReset: true });
  };

  return (
    <section className="flex flex-col gap-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-balance">Data sources</h1>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground text-pretty">
          Upload ledger and procure-to-pay exports, map their columns, and review the quality profile before the rows are used in an audit run.
        </p>
      </header>
      <DemoDataBanner>
        The bundled files in <code className="text-xs">data/fixtures/p2p-500</code> are synthetic records for a fictional company. Ground-truth labels are refused at upload.
      </DemoDataBanner>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,24rem)_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          {datasets.isPending ? <PageSkeleton label="Loading datasets" /> : datasets.isError ? (
            <ErrorState title="Unable to load datasets" onRetry={() => void datasets.refetch()} />
          ) : (
            <>
              <UploadPanel datasets={datasets.data} onUploaded={version => select(version.datasetId, version.id)} />
              <DatasetVersions datasets={datasets.data} selectedVersionId={versionId} onSelect={select} />
            </>
          )}
        </div>
        <div className="min-w-0">
          {datasetId && versionId ? (
            <VersionPanel datasetId={datasetId} versionId={versionId} onSelect={select} />
          ) : (
            <div className="rounded-lg border border-border bg-card">
              <EmptyState
                icon={MousePointerClick}
                title="Select or upload a version"
                description="Column mapping, validation results and rejected-row details appear here."
              />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
