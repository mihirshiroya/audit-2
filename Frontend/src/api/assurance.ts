import type { DetectionRule, Severity } from './detection';
import api from './config';

type Envelope<T> = { success: boolean; message: string; data: T };

export type BlendWeights = { xgb: number; isolation: number; rule: number };
export type ModelMetrics = {
  averagePrecision: number | null; rocAuc: number | null; precision: number; recall: number; f1: number;
  confusion: { tp: number; fp: number; fn: number; tn: number };
};
export type RiskModelCard = {
  id: string;
  version: string;
  createdAt: string;
  weights: BlendWeights;
  threshold: number;
  metrics: {
    threshold: number;
    models: Record<'logistic' | 'isolationForest' | 'xgboost' | 'rules' | 'blended', ModelMetrics>;
    prCurve: { recall: number; precision: number }[];
    featureImportance: { feature: string; meanAbsShap: number }[];
  };
  training: {
    trainedOn: string;
    generator: { rows: number; seed: number; source: string };
    splitMethod: string;
    splits: Record<'train' | 'validation' | 'test', { transactions: number; anomalies: number; from: string; to: string }>;
    limitations: string[];
  };
};
export type ModelSettings = {
  enabled: boolean;
  useTunedWeights: boolean;
  weights: BlendWeights | null;
  effectiveWeights: BlendWeights;
  bands: { high: number; medium: number };
  version: number;
  updatedAt: string | null;
  model: RiskModelCard | null;
};
export type ModelSettingsInput = {
  enabled: boolean; useTunedWeights: boolean; weights: BlendWeights | null; bands: { high: number; medium: number };
};
export type AssurancePage<T> = { data: T[]; pagination: { total: number } };
export type AssuranceParams = Record<string, string | number | undefined>;
export type Person = { id: string; name: string; email: string; role: string };
export type Choice = { value: string; label: string };
export type LinkedFinding = { id: string; ruleCode: string; title: string; severity: Severity; riskScore: number };

export interface VendorRow {
  id: string;
  code: string;
  name: string;
  city: string;
  kycStatus: string;
  transactions: number;
  totalPaid: string;
  bankChanges: number;
  openFindings: number;
  topRiskScore: number | null;
}

export interface VendorProfile {
  id: string;
  code: string;
  name: string;
  city: string;
  kycStatus: string;
  onboardedOn: string;
  datasetVersion: { id: string; label: string };
  riskScore: number;
  indicators: { code: string; severity: Severity; title: string; detail: string }[];
  totals: { paid: string; transactions: number; payments: number; largest: string };
  monthly: { month: string; count: number; amount: string }[];
  bankTimeline: {
    accountNumber: string; bankName: string; effectiveFrom: string; verified: boolean;
    kind: string; paymentsWithin30Days: number; changedBy: { code: string } | null;
  }[];
  findings: LinkedFinding[];
}

export interface CaseRow {
  id: string;
  reference: string;
  title: string;
  status: string;
  priority: string;
  assignee: Person | null;
  findingCount: number;
  updatedAt: string;
}

export interface CaseDetail extends CaseRow {
  description: string;
  allowedTransitions: string[];
  findings: LinkedFinding[];
  comments: { id: string; author: string; body: string; createdAt: string }[];
  attachments: { id: string; name: string; sizeBytes: number; uploadedBy: string; createdAt: string }[];
  activity: {
    id: string; kind: string; actor: string; message: string; data: { note?: string }; createdAt: string;
  }[];
}

export interface ActionRow {
  id: string;
  reference: string;
  title: string;
  status: string;
  priority: string;
  dueDate: string;
  overdue: boolean;
  daysOverdue: number;
  owner: Person;
  reviewer: Person | null;
  finding: { id: string; title: string } | null;
  case: { id: string; reference: string } | null;
}

export interface ActionDetail extends ActionRow {
  description: string;
  closureNote: string;
  can: { start: boolean; review: boolean; submit: boolean };
  history: {
    id: string; kind: string; author: string; note: string; createdAt: string;
    file: { name: string; sizeBytes: number } | null;
  }[];
}

export interface ControlTest {
  id: string;
  designResult: string;
  operatingResult: string;
  testedOn: string;
  sampleSize: number;
  exceptions: number;
  procedure: string;
  conclusion: string;
  testedBy: string;
  engagement: { id: string; name: string } | null;
}

export interface ControlRow {
  id: string;
  code: string;
  title: string;
  nature: string;
  controlType: string;
  ownerTitle: string;
  frequency: string;
  policyClause: string;
  risks: { id: string; code: string; title: string; rating: string }[];
  rules: string[];
  findings: number;
  openFindings: number;
  latestTest: ControlTest | null;
}

async function get<T>(path: string, signal?: AbortSignal) {
  return (await api.get<Envelope<T>>(`/v1/${path}`, { signal })).data.data;
}

async function list<T>(path: string, params: AssuranceParams, signal?: AbortSignal) {
  return (await api.get<AssurancePage<T>>(`/v1/${path}`, { params, signal })).data;
}

async function write<T>(method: 'post' | 'patch', path: string, data?: object) {
  return (await api.request<Envelope<T>>({ method, url: `/v1/${path}`, data })).data.data;
}

export async function downloadEvidence(path: string, filename: string) {
  const { data } = await api.get<Blob>(`/v1/${path}`, { responseType: 'blob' });
  const url = URL.createObjectURL(data);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const assuranceApi = {
  vendors: (params: AssuranceParams, signal?: AbortSignal) => list<VendorRow>('vendors', params, signal),
  vendor: (id: string, signal?: AbortSignal) => get<VendorProfile>(`vendors/${id}/risk`, signal),
  cases: (params: AssuranceParams, signal?: AbortSignal) => list<CaseRow>('cases', params, signal),
  case: (id: string, signal?: AbortSignal) => get<CaseDetail>(`cases/${id}`, signal),
  caseOptions: (signal?: AbortSignal) =>
    get<{ statuses: Choice[]; priorities: Choice[]; assignees: Person[] }>('cases/options', signal),
  openCase: (data: object) => write<CaseDetail>('post', 'cases', data),
  updateCase: (id: string, data: object) => write<CaseDetail>('patch', `cases/${id}`, data),
  caseStep: (id: string, step: 'transition' | 'comments' | 'attachments', data: object) =>
    write<CaseDetail>('post', `cases/${id}/${step}`, data),
  actions: (params: AssuranceParams, signal?: AbortSignal) => list<ActionRow>('remediation', params, signal),
  action: (id: string, signal?: AbortSignal) => get<ActionDetail>(`remediation/${id}`, signal),
  actionOptions: (signal?: AbortSignal) =>
    get<{ owners: Person[]; reviewers: Person[]; priorities: Choice[] }>('remediation/options', signal),
  assignAction: (data: object) => write<ActionDetail>('post', 'remediation', data),
  actionStep: (id: string, step: 'start' | 'evidence' | 'review', data?: object) =>
    write<ActionDetail>('post', `remediation/${id}/${step}`, data),
  controls: (signal?: AbortSignal) => get<ControlRow[]>('controls/rcm', signal),
  tests: (id: string, signal?: AbortSignal) => get<ControlTest[]>(`controls/${id}/tests`, signal),
  recordTest: (id: string, data: object) => write<ControlTest>('post', `controls/${id}/tests`, data),
  rules: (signal?: AbortSignal) => get<DetectionRule[]>('settings/rules', signal),
  updateRule: (code: string, data: object) => write<DetectionRule>('patch', `settings/rules/${code}`, data),
  modelSettings: (signal?: AbortSignal) => get<ModelSettings>('settings/model', signal),
  updateModelSettings: (data: Partial<ModelSettingsInput>) => write<ModelSettings>('patch', 'settings/model', data),
};
