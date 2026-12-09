import api from './config';

type Envelope<T> = { success: boolean; message: string; data: T };

export type AIStatus = 'ok' | 'disabled' | 'unavailable' | 'quota_exceeded';
export type Verdict = 'violated' | 'not_violated' | 'insufficient_evidence';

export interface PolicyVersion {
  id: string;
  number: number;
  label: string;
  effectiveFrom: string;
  effectiveTo: string | null;
  sourceName: string;
  sourceType: 'txt' | 'pdf' | 'docx';
  sizeBytes: number;
  pageCount: number | null;
  chunking: 'clauses' | 'tokens';
  clauseCount: number;
  createdAt: string;
}

export interface Policy {
  id: string;
  title: string;
  createdAt: string;
  versions: PolicyVersion[];
}

export interface PolicyClause {
  id: string;
  clauseId: string;
  title: string;
  section: string;
  page: number | null;
  text: string;
}

export interface PolicyClauses {
  policy: { id: string; title: string };
  version: PolicyVersion;
  clauses: PolicyClause[];
}

export interface PolicyUpload {
  file: File;
  title?: string;
  policyId?: string;
  label?: string;
  effectiveFrom: string;
  effectiveTo?: string;
}

export interface CitedVersion {
  id: string;
  policyId: string;
  policyTitle: string;
  label: string;
  effectiveFrom: string;
  effectiveTo: string | null;
}

export interface ReviewReason {
  code: string;
  message: string;
}

export interface PolicyAssessment {
  id: string;
  aiStatus: AIStatus;
  verdict: Verdict | null;
  clauseCode: string | null;
  clause: PolicyClause | null;
  policyVersion: CitedVersion | null;
  quote: string | null;
  quoteVerified: boolean;
  confidence: number | null;
  reasoning: string;
  reviewReasons: ReviewReason[];
  message: string;
  model: string;
  attempts: number;
  latencyMs: number;
  createdBy: { id: string; name: string } | null;
  createdAt: string;
}

export interface FindingAssessments {
  ai: { status: 'ok' | 'disabled'; model: string; runBudget: number; runRequestsUsed: number };
  applicableClauses: (PolicyClause & { source: 'rule_mapping' | 'keyword'; policyVersion: CitedVersion })[];
  assessments: PolicyAssessment[];
}

// Up to three Gemini attempts with a 30 s timeout each.
const DRAFT_REQUEST = { timeout: 120_000 };
const UPLOAD_REQUEST = { timeout: 60_000 };

export const policiesApi = {
  list: async (signal?: AbortSignal) => (await api.get<Envelope<Policy[]>>('/v1/policies', { signal })).data.data,

  clauses: async (policyId: string, params: { version?: string; search?: string }, signal?: AbortSignal) =>
    (await api.get<Envelope<PolicyClauses>>(`/v1/policies/${encodeURIComponent(policyId)}/clauses`, {
      params: { version: params.version || undefined, search: params.search || undefined },
      signal,
    })).data.data,

  upload: async (input: PolicyUpload) => {
    const form = new FormData();
    form.append('file', input.file, input.file.name);
    form.append('effectiveFrom', input.effectiveFrom);
    if (input.effectiveTo) form.append('effectiveTo', input.effectiveTo);
    if (input.policyId) form.append('policyId', input.policyId);
    else if (input.title) form.append('title', input.title);
    if (input.label) form.append('label', input.label);
    return (await api.post<Envelope<Policy>>('/v1/policies', form, UPLOAD_REQUEST)).data.data;
  },
};

export const assessmentsApi = {
  forFinding: async (findingId: string, signal?: AbortSignal) =>
    (await api.get<Envelope<FindingAssessments>>(`/v1/findings/${encodeURIComponent(findingId)}/assessments`, {
      signal,
    })).data.data,

  draft: async (findingId: string) => {
    const response = await api.post<Envelope<FindingAssessments>>(
      `/v1/findings/${encodeURIComponent(findingId)}/assessments`, undefined, DRAFT_REQUEST,
    );
    return { message: response.data.message, data: response.data.data };
  },
};
