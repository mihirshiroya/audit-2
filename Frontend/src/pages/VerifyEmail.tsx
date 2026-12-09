
import React, { useEffect, useState } from "react";
import { useSearchParams, Link } from "react-router-dom";
import { toast } from "react-toastify";
import { Button } from "../components/Ui/Button";
import { Button as LinkButton } from "../components/primitives/button";
import { authApi } from "../api/auth";
import { apiErrorMessage } from "../api/errors";
import { useAppDispatch, useAppSelector } from "../hooks/redux";
import { updateUser } from "../store/slices/authSlice";

const VerifyEmail: React.FC = () => {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token");
  const dispatch = useAppDispatch();
  const user = useAppSelector(state => state.auth.user);
  const signedInUserId = user?.id;

  const [verifyState, setVerifyState] = useState<{
    isPending: boolean;
    isError: boolean;
    isSuccess: boolean;
  }>({
    isPending: false,
    isError: false,
    isSuccess: false,
  });

  const [resendState, setResendState] = useState<{ isPending: boolean }>({
    isPending: false,
  });

  useEffect(() => {
    const verify = async () => {
      if (!token) return;
      try {
        setVerifyState({ isPending: true, isError: false, isSuccess: false });

        const response = await authApi.verifyEmail({ token });
        const verifiedUser = response.data?.user;
        if (verifiedUser && verifiedUser.id === signedInUserId) dispatch(updateUser(verifiedUser));
        setVerifyState({ isPending: false, isError: false, isSuccess: true });
        toast.success("Email verified successfully!");
      } catch (error) {
        setVerifyState({ isPending: false, isError: true, isSuccess: false });
        toast.error(apiErrorMessage(error, "Verification failed. Please try again."));
      }
    };
    verify();
  }, [token, dispatch, signedInUserId]);

  const handleResendVerification = async () => {
    try {
      setResendState({ isPending: true });

      const response = await authApi.resendVerificationEmail();
      toast.success(response.message || "Verification email sent!");
    } catch (error) {
      toast.error(apiErrorMessage(error, "Failed to resend verification email. Try again."));
    } finally {
      setResendState({ isPending: false });
    }
  };

  if (token && verifyState.isPending) {
    return (
      <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 place-items-center px-4 py-10 sm:px-8">
        <div className="max-w-md w-full text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600 mx-auto"></div>
          <h1 className="mt-6 text-2xl font-bold text-foreground">
            Verifying your email...
          </h1>
          <p className="mt-2 text-muted-foreground">
            Please wait while we verify your email address.
          </p>
        </div>
      </div>
    );
  }

  if (token && verifyState.isError) {
    return (
      <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 place-items-center px-4 py-10 sm:px-8">
        <div className="max-w-md w-full space-y-8">
          <div className="text-center">
            <div className="mx-auto h-12 w-12 bg-red-100 rounded-lg flex items-center justify-center">
              <svg
                className="h-6 w-6 text-red-600"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12"
                />
              </svg>
            </div>
            <h1 className="mt-4 text-3xl font-semibold tracking-tight text-foreground">
              Verification Failed
            </h1>
            <p className="mt-2 text-muted-foreground">
              The verification link is invalid or has expired.
            </p>
          </div>

          <div className="rounded-xl border border-border bg-card p-5 sm:p-8 text-center">
            <Link
              to="/dashboard"
              className="rounded-sm font-semibold text-primary underline-offset-4 hover:underline"
            >
              Go to Dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (token && verifyState.isSuccess) {
    return (
      <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 place-items-center px-4 py-10 sm:px-8">
        <div className="max-w-md w-full space-y-8">
          <div className="text-center">
            <div className="mx-auto h-12 w-12 bg-green-100 rounded-lg flex items-center justify-center">
              <svg
                className="h-6 w-6 text-green-600"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M5 13l4 4L19 7"
                />
              </svg>
            </div>
            <h1 className="mt-4 text-3xl font-semibold tracking-tight text-foreground">
              Email Verified!
            </h1>
            <p className="mt-2 text-muted-foreground">
              Your email address has been successfully verified.
            </p>
          </div>

          <div className="rounded-xl border border-border bg-card p-5 sm:p-8 text-center">
            <p className="text-muted-foreground mb-6">
              You now have access to all features of your account.
            </p>
            <LinkButton asChild className="w-full">
              <Link to={user ? "/dashboard" : "/login"}>{user ? "Go to Dashboard" : "Sign in"}</Link>
            </LinkButton>
          </div>
        </div>
      </div>
    );
  }

  if (!token && !user) {
    return (
      <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 place-items-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md rounded-xl border border-border bg-card p-5 sm:p-8">
          <h1 className="text-3xl font-semibold tracking-tight">Verify your email</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            Open the link in your verification email or sign in to request a new link.
          </p>
          <LinkButton asChild className="mt-6">
            <Link to="/login">Sign in</Link>
          </LinkButton>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 place-items-center px-4 py-10 sm:px-8">
      <div className="max-w-md w-full space-y-8">
        <div className="text-center">
          <div className="mx-auto h-12 w-12 bg-yellow-100 rounded-lg flex items-center justify-center">
            <svg
              className="h-6 w-6 text-yellow-600"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M3 8l7.89 4.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
              />
            </svg>
          </div>
          <h1 className="mt-4 text-3xl font-semibold tracking-tight text-foreground">
            Check Your Email
          </h1>
          <p className="mt-2 text-muted-foreground">
            We've sent a verification link to <strong>{user?.email}</strong>
          </p>
        </div>

        <div className="rounded-xl border border-border bg-card p-5 sm:p-8">
          <div className="text-center">
            <p className="text-muted-foreground mb-6">
              Click the link in your email to verify your account. If you don't
              see the email, check your spam folder.
            </p>

            <div className="space-y-4">
              <Button
                onClick={handleResendVerification}
                loading={resendState.isPending}
                variant="outline"
                className="w-full"
              >
                Resend Verification Email
              </Button>

              <div className="text-sm text-muted-foreground">
                Didn't receive the email? Make sure you entered the correct
                email address or try resending.
              </div>
            </div>
          </div>
        </div>

        <div className="text-center">
          <Link
            to="/dashboard"
            className="rounded-sm font-semibold text-primary underline-offset-4 hover:underline"
          >
            Skip for now (limited access)
          </Link>
        </div>
      </div>
    </div>
  );
};

export default VerifyEmail;
