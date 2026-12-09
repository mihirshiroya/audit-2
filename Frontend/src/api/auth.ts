

import api from './config';
import type {
  AuthResponse,
  LoginRequest,
  RegisterRequest,
  GoogleAuthRequest,
  ForgotPasswordRequest,
  ResetPasswordRequest,
  ChangePasswordRequest,
  UpdateProfileRequest,
  VerifyEmailRequest,
  RefreshTokenRequest,
  ApiResponse,
  User,
  UserSession,
  GoogleAuthStatus
} from '../types';

type RefreshResponse = Omit<AuthResponse, 'data'> & { data: Pick<AuthResponse['data'], 'tokens'> };
type ProfileResponse = { success: boolean; data: { user: User; activeDevices: number } };

export const authApi = {
  async login(data: LoginRequest): Promise<AuthResponse> {
    const response = await api.post<AuthResponse>('/auth/login', data);
    return response.data;
  },

  async register(data: RegisterRequest): Promise<AuthResponse> {
    const response = await api.post<AuthResponse>('/auth/register', data);
    return response.data;
  },

  async logout(): Promise<ApiResponse> {
    const response = await api.post<ApiResponse>('/auth/logout');
    return response.data;
  },

  async logoutAll(): Promise<ApiResponse> {
    const response = await api.post<ApiResponse>('/auth/logout-all');
    return response.data;
  },

  async refreshToken(data?: RefreshTokenRequest): Promise<RefreshResponse> {
    const response = await api.post<RefreshResponse>('/auth/refresh-token', data || {});
    return response.data;
  },

  async verifyEmail(data: VerifyEmailRequest): Promise<ApiResponse<{ user: User }>> {
    const response = await api.post<ApiResponse<{ user: User }>>('/auth/verify-email', data);
    return response.data;
  },

  async resendVerificationEmail(): Promise<ApiResponse> {
    const response = await api.post<ApiResponse>('/auth/resend-verification');
    return response.data;
  },

  async forgotPassword(data: ForgotPasswordRequest): Promise<ApiResponse> {
    const response = await api.post<ApiResponse>('/auth/forgot-password', data);
    return response.data;
  },

  async resetPassword(data: ResetPasswordRequest): Promise<ApiResponse> {
    const response = await api.post<ApiResponse>('/auth/reset-password', data);
    return response.data;
  },

  async changePassword(data: ChangePasswordRequest): Promise<ApiResponse> {
    const response = await api.post<ApiResponse>('/auth/change-password', data);
    return response.data;
  },

  async getProfile(): Promise<ProfileResponse> {
    const response = await api.get<ProfileResponse>('/auth/profile');
    return response.data;
  },

  async updateProfile(data: UpdateProfileRequest): Promise<ApiResponse<{ user: User }>> {
    const response = await api.put<ApiResponse<{ user: User }>>('/auth/profile', data);
    return response.data;
  },

  async googleRegisterLogin(data: GoogleAuthRequest): Promise<AuthResponse> {
    const response = await api.post<AuthResponse>('/auth/google/register-login', data);
    return response.data;
  },

  async linkGoogle(data: { googleToken: string }): Promise<ApiResponse<{ user: User }>> {
    const response = await api.post<ApiResponse<{ user: User }>>('/auth/google/link', data);
    return response.data;
  },

  async unlinkGoogle(): Promise<ApiResponse<{ user: User }>> {
    const response = await api.delete<ApiResponse<{ user: User }>>('/auth/google/unlink');
    return response.data;
  },

  async getGoogleAuthStatus(): Promise<ApiResponse<GoogleAuthStatus>> {
    const response = await api.get<ApiResponse<GoogleAuthStatus>>('/auth/google/status');
    return response.data;
  },

  async getActiveSessions(): Promise<ApiResponse<UserSession>> {
    const response = await api.get<ApiResponse<UserSession>>('/users/me/sessions');
    return response.data;
  },

  async revokeSession(sessionId: string): Promise<ApiResponse> {
    const response = await api.delete<ApiResponse>(`/users/me/sessions/${encodeURIComponent(sessionId)}`);
    return response.data;
  }
};
