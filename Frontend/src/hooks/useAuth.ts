
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { authApi } from '../api/auth';
import { apiErrorMessage } from '../api/errors';
import { queryKeys } from '../api/queryKeys';
import { useAppDispatch, useAppSelector } from './redux';
import { clearAuth, updateUser } from '../store/slices/authSlice';
import type {
  ChangePasswordRequest,
  UpdateProfileRequest,
  VerifyEmailRequest,
  ForgotPasswordRequest,
  ResetPasswordRequest
} from '../types';
import { toast } from 'react-toastify';

export const useAuth = () => {
  const dispatch = useAppDispatch();
  const queryClient = useQueryClient();
  const { user, isAuthenticated, isLoading } = useAppSelector((state) => state.auth);

  const logout = useMutation({
    mutationFn: (logoutAll: boolean = false) => logoutAll ? authApi.logoutAll() : authApi.logout(),
    onSuccess: () => {
      dispatch(clearAuth());
      queryClient.clear();
      toast.success('Logged out successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Logout failed'));
    }
  });

  const changePassword = useMutation({
    mutationFn: (data: ChangePasswordRequest) => authApi.changePassword(data),
    onSuccess: () => {
      toast.success('Password changed successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to change password'));
    }
  });

  const updateProfile = useMutation({
    mutationFn: (data: UpdateProfileRequest) => authApi.updateProfile(data),
    onSuccess: (response) => {
      if (response.data?.user) dispatch(updateUser(response.data.user));
      queryClient.invalidateQueries({ queryKey: queryKeys.auth.profile(user?.id) });
      toast.success(response.message);
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to update profile'));
    }
  });

  const verifyEmail = useMutation({
    mutationFn: (data: VerifyEmailRequest) => authApi.verifyEmail(data),
    onSuccess: (response) => {
      const verifiedUser = response.data?.user;
      if (verifiedUser && verifiedUser.id === user?.id) dispatch(updateUser(verifiedUser));
      toast.success('Email verified successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Email verification failed'));
    }
  });

  const resendVerification = useMutation({
    mutationFn: () => authApi.resendVerificationEmail(),
    onSuccess: () => {
      toast.success('Verification email sent');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to send verification email'));
    }
  });

  const forgotPassword = useMutation({
    mutationFn: (data: ForgotPasswordRequest) => authApi.forgotPassword(data),
    onSuccess: () => {
      toast.success('Password reset link sent to your email');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to send password reset email'));
    }
  });

  const resetPassword = useMutation({
    mutationFn: (data: ResetPasswordRequest) => authApi.resetPassword(data),
    onSuccess: () => {
      toast.success('Password reset successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to reset password'));
    }
  });

  // Get Google auth status
  const googleAuthStatus = useQuery({
    queryKey: queryKeys.auth.google(user?.id),
    queryFn: () => authApi.getGoogleAuthStatus(),
    enabled: !!isAuthenticated,
  });

  const linkGoogle = useMutation({
    mutationFn: (data: { googleToken: string }) => authApi.linkGoogle(data),
    onSuccess: (response) => {
      if (response.data?.user) dispatch(updateUser(response.data.user));
      queryClient.invalidateQueries({ queryKey: queryKeys.auth.google(user?.id) });
      toast.success('Google account linked successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to link Google account'));
    }
  });

  const unlinkGoogle = useMutation({
    mutationFn: () => authApi.unlinkGoogle(),
    onSuccess: (response) => {
      if (response.data?.user) dispatch(updateUser(response.data.user));
      queryClient.invalidateQueries({ queryKey: queryKeys.auth.google(user?.id) });
      toast.success('Google account unlinked successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to unlink Google account'));
    }
  });

  const activeSessions = useQuery({
    queryKey: queryKeys.auth.sessions(user?.id),
    queryFn: () => authApi.getActiveSessions(),
    enabled: !!isAuthenticated,
  });

  const revokeSession = useMutation({
    mutationFn: (sessionId: string) => authApi.revokeSession(sessionId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.auth.sessions(user?.id) });
      toast.success('Session revoked successfully');
    },
    onError: (error) => {
      toast.error(apiErrorMessage(error, 'Failed to revoke session'));
    }
  });

  return {
    user,
    isAuthenticated,
    isLoading,
    logout,
    changePassword,
    updateProfile,
    verifyEmail,
    resendVerification,
    forgotPassword,
    resetPassword,
    googleAuthStatus,
    linkGoogle,
    unlinkGoogle,
    activeSessions,
    revokeSession,
  };
};
