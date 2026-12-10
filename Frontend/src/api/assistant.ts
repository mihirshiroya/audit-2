import api from './config';

type Envelope<T> = { success: boolean; message: string; data: T };

export type AiStatus = 'disabled' | 'unavailable' | 'quota_exceeded' | 'ok';

export type DataCitation = {
  id: string; kind: 'data'; label: string; tool: string; link: string | null; arguments: Record<string, string>;
};
export type PolicyCitation = {
  id: string; kind: 'policy'; label: string; tool: string; link: string | null;
  clauseId: string; title: string; policyVersion: string; text: string; quote: string | null;
};
export type Citation = DataCitation | PolicyCitation;

export type AgentRun = {
  id: string;
  workflow: string;
  question: string;
  findingId: string | null;
  status: 'running' | 'completed' | 'failed';
  aiStatus: AiStatus;
  model: string | null;
  answer: string;
  citations: Citation[];
  reviewReasons: { code: string; message: string }[];
  needsReview: boolean;
  error: string | null;
  latencyMs: number;
  user: { id: string; name: string } | null;
  createdAt: string;
};

export type AssistantTool = { name: string; description: string };

export type TraceNode = {
  id: string; label: string; visits: number; status: 'completed' | 'failed' | 'skipped'; durationMs: number;
};
export type TraceStep = {
  position: number; node: string; tool: string | null; arguments: Record<string, unknown>;
  status: 'completed' | 'failed' | 'skipped'; output: Record<string, unknown>; error: string | null;
  durationMs: number; startedAt: string;
};
export type AgentTrace = {
  run: AgentRun;
  graph: { nodes: TraceNode[]; edges: { source: string; target: string; conditional: boolean }[] };
  steps: TraceStep[];
};

export type Notification = {
  id: string; kind: string; level: 'info' | 'warning' | 'critical'; title: string; body: string;
  link: string | null; createdAt: string; readAt: string | null;
};

export const assistantKeys = {
  runs: ['assistant', 'runs'] as const,
  trace: (id: string) => ['assistant', 'trace', id] as const,
  notifications: ['notifications'] as const,
};

export const assistantApi = {
  ask: async (message: string, findingId?: string | null) =>
    (await api.post<Envelope<AgentRun>>('/v1/ai/chat', { message, findingId: findingId || null })).data.data,
  runs: async (signal?: AbortSignal) =>
    (await api.get<Envelope<{ runs: AgentRun[]; tools: AssistantTool[] }>>('/v1/ai/runs', { signal })).data.data,
  trace: async (id: string, signal?: AbortSignal) =>
    (await api.get<Envelope<AgentTrace>>(`/v1/ai/runs/${encodeURIComponent(id)}/trace`, { signal })).data.data,
};

export const notificationsApi = {
  list: async (signal?: AbortSignal) =>
    (await api.get<Envelope<{ unread: number; items: Notification[] }>>('/v1/notifications', { signal })).data.data,
  read: async (id: string) => (await api.post(`/v1/notifications/${encodeURIComponent(id)}/read`)).data,
  readAll: async () => (await api.post('/v1/notifications/read-all')).data,
};
