import api from './config';
import type { components } from './schema';

type Schemas = components['schemas'];

export type Engagement = Schemas['Engagement'];
export type EngagementStatus = Schemas['EngagementStatusEnum'];
export type EngagementInput = Schemas['EngagementWriteRequest'];
export type AuditEvent = Schemas['AuditEvent'];
export type Organization = Schemas['OrganizationDetail'];

export interface EngagementListParams {
  page: number;
  pageSize: number;
  ordering?: string;
  status?: EngagementStatus;
  department?: string;
  search?: string;
}

export interface AuditLogParams {
  page: number;
  pageSize: number;
  ordering?: string;
  entityType?: string;
  entityId?: string;
  action?: string;
  search?: string;
}

type Envelope<T> = { success: boolean; message: string; data: T };
type Page<T> = Omit<Schemas['PaginatedEngagementList'], 'data'> & { data: T[] };

const engagementPath = (id: string) => `/v1/audits/${encodeURIComponent(id)}`;

export const auditsApi = {
  organization: async (signal?: AbortSignal) =>
    (await api.get<Schemas['OrganizationResponse']>('/v1/organization', { signal })).data.data,

  listEngagements: async (params: EngagementListParams, signal?: AbortSignal) =>
    (await api.get<Page<Engagement>>('/v1/audits', { params, signal })).data,

  getEngagement: async (id: string, signal?: AbortSignal) =>
    (await api.get<Envelope<Engagement>>(engagementPath(id), { signal })).data.data,

  createEngagement: async (body: EngagementInput) =>
    (await api.post<Envelope<Engagement>>('/v1/audits', body)).data.data,

  updateEngagement: async (id: string, body: Partial<EngagementInput>) =>
    (await api.patch<Envelope<Engagement>>(engagementPath(id), body)).data.data,

  transitionEngagement: async (id: string, status: EngagementStatus, comment = '') =>
    (await api.post<Envelope<Engagement>>(`${engagementPath(id)}/transition`, { status, comment })).data.data,

  listAuditLogs: async (params: AuditLogParams, signal?: AbortSignal) =>
    (await api.get<Page<AuditEvent>>('/v1/audit-logs', { params, signal })).data,
};
