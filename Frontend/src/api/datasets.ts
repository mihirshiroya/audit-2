import api from './config';

export type DatasetVersionStatus = 'uploaded' | 'validated' | 'rejected' | 'loaded';
export type SourceSystem = 'generic' | 'sap' | 'oracle' | 'dynamics' | 'tally';

export const SOURCE_SYSTEMS: Record<SourceSystem, string> = {
  generic: 'Generic CSV',
  sap: 'SAP export (simulated)',
  oracle: 'Oracle export (simulated)',
  dynamics: 'Dynamics export (simulated)',
  tally: 'Tally export (simulated)',
};

export interface DatasetFile {
  id: string;
  kind: string;
  originalName: string;
  sizeBytes: number;
  rowCount: number;
  columns: string[];
  columnMapping: Record<string, string>;
}

export interface Totals { rows: number; accepted: number; rejected: number }

export interface RejectedRow {
  kind: string;
  row: number;
  column: string;
  value: string;
  reason: string;
}

export interface FileProfile extends Totals { nullCounts: Record<string, number> }

export interface QualityProfile {
  files: Record<string, FileProfile>;
  reasonCounts: Record<string, number>;
  rejectedRows: RejectedRow[];
  rejectedRowsTruncated: boolean;
  structuralErrors: string[];
  currencies: Record<string, number>;
  dateRange: { from: string; to: string } | null;
  totals: Totals;
}

export interface DatasetVersion {
  id: string;
  datasetId: string;
  datasetName: string;
  number: number;
  status: DatasetVersionStatus;
  createdAt: string;
  validatedAt: string | null;
  loadedAt: string | null;
  totals: Totals | null;
  files: DatasetFile[];
  profile?: QualityProfile | null;
}

export interface Dataset {
  id: string;
  name: string;
  sourceSystem: SourceSystem;
  createdAt: string;
  versions: DatasetVersion[];
}

export interface SchemaColumn {
  name: string;
  type: string;
  required: boolean;
  references: string | null;
}

export type ColumnMapping = Record<string, Record<string, string>>;

type Envelope<T> = { success: boolean; message: string; data: T };

const LONG_REQUEST = { timeout: 120_000 };

export const datasetsApi = {
  list: async (signal?: AbortSignal) =>
    (await api.get<Envelope<Dataset[]>>('/v1/datasets', { signal })).data.data,

  schema: async (signal?: AbortSignal) =>
    (await api.get<Envelope<Record<string, SchemaColumn[]>>>('/v1/datasets/schema', { signal })).data.data,

  version: async (datasetId: string, versionId: string, signal?: AbortSignal) =>
    (await api.get<Envelope<DatasetVersion>>(
      `/v1/datasets/${encodeURIComponent(datasetId)}/versions/${encodeURIComponent(versionId)}`, { signal },
    )).data.data,

  upload: async (input: { name: string; sourceSystem: SourceSystem; datasetId?: string; files: File[] }) => {
    const form = new FormData();
    form.append('name', input.name);
    form.append('sourceSystem', input.sourceSystem);
    if (input.datasetId) form.append('datasetId', input.datasetId);
    for (const file of input.files) form.append('files', file, file.name);
    return (await api.post<Envelope<DatasetVersion>>('/v1/datasets', form, LONG_REQUEST)).data.data;
  },

  validate: async (datasetId: string, versionId: string, mapping: ColumnMapping) =>
    (await api.post<Envelope<DatasetVersion>>(
      `/v1/datasets/${encodeURIComponent(datasetId)}/validate`, { versionId, mapping }, LONG_REQUEST,
    )).data.data,
};
