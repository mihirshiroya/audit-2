import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { toast } from 'react-toastify';
import { store } from '../store';
import { clearAuth } from '../store/slices/authSlice';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:5000/api').replace(/\/$/, '');

const clientConfig = { baseURL: API_BASE_URL, timeout: 10_000, withCredentials: true };
const api = axios.create(clientConfig);
const transport = axios.create(clientConfig);
const safeMethods = new Set(['get', 'head', 'options']);
const publicAuthPaths = new Set([
  '/auth/login', '/auth/register', '/auth/logout', '/auth/refresh-token', '/auth/verify-email',
  '/auth/forgot-password', '/auth/reset-password', '/auth/google/register-login',
]);

let pendingCsrf: Promise<string> | undefined;
let pendingRefresh: Promise<void> | undefined;

function requestCsrfToken() {
  pendingCsrf ??= transport.get<{ data: { csrfToken: string } }>('/auth/csrf')
    .then(response => response.data.data.csrfToken)
    .finally(() => { pendingCsrf = undefined; });
  return pendingCsrf;
}

function refreshSession() {
  pendingRefresh ??= requestCsrfToken()
    .then(token => transport.post('/auth/refresh-token', {}, { headers: { 'X-CSRFToken': token } }))
    .then(() => undefined)
    .finally(() => { pendingRefresh = undefined; });
  return pendingRefresh;
}

api.interceptors.request.use(async config => {
  if (!safeMethods.has(config.method?.toLowerCase() ?? 'get')) {
    config.headers.set('X-CSRFToken', await requestCsrfToken());
  }
  return config;
});

api.interceptors.response.use(undefined, async (error: AxiosError<{ message?: string }>) => {
  if (axios.isCancel(error)) throw error;
  const request: (InternalAxiosRequestConfig & { retried?: boolean }) | undefined = error.config;
  if (error.response?.status === 401 && request && !request.retried && !publicAuthPaths.has(request.url ?? '')) {
    request.retried = true;
    try {
      await refreshSession();
    } catch (refreshError) {
      if (axios.isAxiosError(refreshError) && [400, 401, 404].includes(refreshError.response?.status ?? 0)) {
        store.dispatch(clearAuth());
        if (window.location.pathname !== '/login') window.location.assign('/login');
      }
      throw refreshError;
    }
    return api(request);
  }
  if (error.response?.status !== 401) {
    toast.error(error.response?.data?.message || 'An error occurred');
  }
  throw error;
});

export default api;
