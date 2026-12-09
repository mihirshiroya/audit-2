import api from './config';

type Envelope<T> = { success: boolean; message: string; data: T };
export const REPORT_FORMATS = { pdf: 'PDF', docx: 'Word (DOCX)', xlsx: 'Excel finding register (XLSX)' } as const;
export type ReportFormat = keyof typeof REPORT_FORMATS;

export interface GeneratedReport {
  id: string;
  title: string;
  version: number;
  format: ReportFormat;
  engagement: { id: string; name: string };
  run: { id: string; number: number };
  sizeBytes: number;
  pageCount: number;
  generationMs: number;
  sha256: string;
  summary: {
    findings?: number;
    approvedExceptions?: number;
    falsePositives?: number;
    pending?: number;
    potentialExposure?: string;
    approvedExposure?: string;
    runNumber?: number;
    datasetVersion?: string;
  };
  createdBy: { id: string; name: string } | null;
  createdAt: string;
}

export interface ReportList {
  reports: GeneratedReport[];
  scoped: boolean;
}

// PDF rendering is synchronous on the server.
const GENERATE_REQUEST = { timeout: 60_000 };

export const reportsApi = {
  list: async (engagement: string | undefined, signal?: AbortSignal) =>
    (await api.get<Envelope<ReportList>>('/v1/reports', { params: { engagement: engagement || undefined }, signal }))
      .data.data,

  generate: async (engagementId: string, format: ReportFormat = 'pdf') =>
    (await api.post<Envelope<GeneratedReport>>('/v1/reports', { engagementId, format }, GENERATE_REQUEST)).data.data,

  file: async (id: string, signal?: AbortSignal) =>
    (await api.get<Blob>(`/v1/reports/${encodeURIComponent(id)}/file`, {
      params: { inline: 1 }, responseType: 'blob', timeout: 60_000, signal,
    })).data,
};
