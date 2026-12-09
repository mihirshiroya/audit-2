import type { UserFilters } from '../types';
import type { AuditLogParams, EngagementListParams } from './audits';
import type { FindingListParams } from './detection';
import type { TransactionListParams } from './transactions';

export const queryKeys = {
  auth: {
    capabilities: (userId: string | undefined) => ['auth', userId, 'capabilities'] as const,
    profile: (userId: string | undefined) => ['auth', userId, 'profile'] as const,
    google: (userId: string | undefined) => ['auth', userId, 'google'] as const,
    sessions: (userId: string | undefined) => ['auth', userId, 'sessions'] as const,
  },
  users: {
    all: ['users'] as const,
    list: (filters: UserFilters) => ['users', 'list', filters] as const,
    detail: (userId: string) => ['users', 'detail', userId] as const,
    stats: () => ['users', 'stats'] as const,
  },
  organization: ['organization'] as const,
  engagements: {
    all: ['engagements'] as const,
    list: (params: EngagementListParams) => ['engagements', 'list', params] as const,
    detail: (id: string) => ['engagements', 'detail', id] as const,
  },
  auditLogs: {
    all: ['audit-logs'] as const,
    list: (params: AuditLogParams) => ['audit-logs', 'list', params] as const,
  },
  datasets: {
    all: ['datasets'] as const,
    list: () => ['datasets', 'list'] as const,
    schema: () => ['datasets', 'schema'] as const,
    version: (datasetId: string, versionId: string) => ['datasets', 'version', datasetId, versionId] as const,
  },
  transactions: {
    all: ['transactions'] as const,
    list: (params: TransactionListParams) => ['transactions', 'list', params] as const,
    filters: (datasetVersion?: string) => ['transactions', 'filters', datasetVersion ?? 'latest'] as const,
    detail: (id: string) => ['transactions', 'detail', id] as const,
  },
  runs: {
    all: ['runs'] as const,
    forEngagement: (engagementId: string) => ['runs', 'engagement', engagementId] as const,
    detail: (runId: string) => ['runs', 'detail', runId] as const,
  },
  findings: {
    all: ['findings'] as const,
    list: (params: FindingListParams) => ['findings', 'list', params] as const,
    filters: () => ['findings', 'filters'] as const,
    detail: (id: string) => ['findings', 'detail', id] as const,
    assessments: (id: string) => ['findings', 'assessments', id] as const,
  },
  policies: {
    all: ['policies'] as const,
    list: () => ['policies', 'list'] as const,
    clauses: (policyId: string, version: string, search: string) =>
      ['policies', 'clauses', policyId, version || 'latest', search] as const,
  },
  reports: {
    all: ['reports'] as const,
    list: (engagement: string) => ['reports', 'list', engagement || 'all'] as const,
    file: (id: string) => ['reports', 'file', id] as const,
  },
  dashboard: ['dashboard'] as const,
};
