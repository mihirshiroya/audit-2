
import api from './config';
import type { ApiResponse, PaginatedUsers, User, UserFilters, UserStats, UpdateUserPayload, UserRole } from '../types';

type ResponseWithData<T> = Omit<ApiResponse<T>, 'data' | 'message'> & { data: T; message?: string };
type UserResponse = ResponseWithData<{ user: User }>;

export const adminApi = {
  getAllUsers: (filters: UserFilters, signal?: AbortSignal) => {
    const params = new URLSearchParams();
    
    if (filters.page) params.append('page', filters.page.toString());
    if (filters.limit) params.append('limit', filters.limit.toString());
    if (filters.search) params.append('search', filters.search);
    if (filters.role) params.append('role', filters.role);
    if (filters.provider) params.append('provider', filters.provider);
    if (filters.verified !== undefined) params.append('verified', filters.verified.toString());
    if (filters.ordering) params.append('ordering', filters.ordering);

    return api.get<ResponseWithData<PaginatedUsers>>('/users', { params, signal });
  },

  getUserById: (userId: string) => {
    return api.get<UserResponse>(`/users/${encodeURIComponent(userId)}`);
  },

  updateUser: (userId: string, data: UpdateUserPayload) => {
    return api.put<UserResponse>(`/users/${encodeURIComponent(userId)}`, data);
  },

  deleteUser: (userId: string) => {
    return api.delete<ApiResponse>(`/users/${encodeURIComponent(userId)}`);
  },

  deactivateUser: (userId: string) => {
    return api.patch<UserResponse>(`/users/${encodeURIComponent(userId)}/deactivate`);
  },

  activateUser: (userId: string) => {
    return api.patch<UserResponse>(`/users/${encodeURIComponent(userId)}/activate`);
  },

  updateUserRole: (userId: string, role: UserRole) => {
    return api.patch<UserResponse>(`/users/${encodeURIComponent(userId)}/role`, { role });
  },

  getUserStats: () => {
    return api.get<ResponseWithData<UserStats>>('/users/stats');
  }
};
