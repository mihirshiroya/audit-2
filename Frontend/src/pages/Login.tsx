import { ArrowRight, Fingerprint } from 'lucide-react';
import { Field, Form, Formik, type FieldProps } from 'formik';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import * as Yup from 'yup';
import { Button } from '../components/primitives/button';
import { Input } from '../components/Ui/Input';
import { useAppDispatch } from '../hooks/redux';
import { useGooglePopup } from '../hooks/useGooglePopup';
import { loginUser, setCredentials } from '../store/slices/authSlice';
import type { LoginRequest } from '../types';

const loginSchema = Yup.object({
  email: Yup.string().email('Enter a valid email address').required('Enter your email address'),
  password: Yup.string().required('Enter your password'),
});

export default function Login() {
  const dispatch = useAppDispatch();
  const navigate = useNavigate();
  const { state } = useLocation();
  const { googleLoading, openGooglePopup } = useGooglePopup();
  const target = (state as { from?: { pathname?: string; search?: string; hash?: string } } | null)?.from;
  const from = target?.pathname?.startsWith('/') && !target.pathname.startsWith('//') ? target : '/dashboard';

  async function handleSubmit(values: LoginRequest) {
    const result = await dispatch(loginUser(values));
    if (loginUser.fulfilled.match(result)) navigate(from, { replace: true });
    else toast.error(result.payload ?? 'Sign-in failed');
  }

  function handleGoogleLogin() {
    openGooglePopup('sign-in', user => {
      dispatch(setCredentials({ user }));
      navigate(from, { replace: true });
    });
  }

  return (
    <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 items-stretch gap-4 p-4 sm:p-8 lg:grid-cols-[1.05fr_1fr] lg:gap-12">
      <section className="workspace-feature animate-fade-in flex min-h-44 flex-col justify-between gap-5 rounded-xl p-6 sm:p-10 lg:min-h-144 lg:p-12">
        <div className="flex items-center gap-2 text-workspace-accent">
          <Fingerprint aria-hidden="true" size={20} />
          <span className="font-mono text-xs tracking-[0.12em] uppercase">Audit Copilot</span>
        </div>
        <div>
          <p className="max-w-md text-3xl font-medium tracking-[-0.04em] sm:text-5xl">Internal audit workspace</p>
          <p className="mt-3 max-w-80 text-sm leading-relaxed text-workspace-muted sm:text-base">Your account determines which audit sections you can open.</p>
        </div>
      </section>
      <div className="flex items-center justify-center px-2 py-6 sm:px-10 lg:py-10">
        <section aria-labelledby="sign-in-title" className="w-full max-w-100">
          <h1 id="sign-in-title" className="text-3xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-2 text-sm text-muted-foreground">Sign in to your Audit Copilot account.</p>
          <Formik initialValues={{ email: '', password: '' }} validationSchema={loginSchema} onSubmit={handleSubmit}>
            {({ errors, touched, isSubmitting }) => (
              <Form className="mt-7 space-y-4">
                <Field name="email">
                  {({ field }: FieldProps<string>) => (
                    <Input {...field} type="email" label="Email address" autoComplete="username" error={touched.email ? errors.email : undefined} />
                  )}
                </Field>
                <Field name="password">
                  {({ field }: FieldProps<string>) => (
                    <Input {...field} type="password" label="Password" autoComplete="current-password" error={touched.password ? errors.password : undefined} />
                  )}
                </Field>
                <div className="text-right text-sm">
                  <Link to="/forgot-password" className="rounded-sm text-primary underline-offset-4 hover:underline">Forgot password?</Link>
                </div>
                <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
                  {isSubmitting ? 'Signing in…' : 'Sign in'} <ArrowRight aria-hidden="true" />
                </Button>
              </Form>
            )}
          </Formik>
          <div className="my-5 flex items-center gap-3 text-xs text-muted-foreground">
            <div className="h-px grow bg-border" />
            <span>or</span>
            <div className="h-px grow bg-border" />
          </div>
          <Button type="button" variant="outline" size="lg" className="w-full" onClick={handleGoogleLogin} disabled={googleLoading}>
            <svg aria-hidden="true" viewBox="0 0 24 24">
              <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
              <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
              <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z" />
              <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
            </svg>
            {googleLoading ? 'Waiting for Google…' : 'Sign in with Google'}
          </Button>
          <p className="mt-5 text-center text-sm text-muted-foreground">
            New to Audit Copilot? <Link to="/register" className="rounded-sm font-semibold text-primary underline-offset-4 hover:underline">Create an account</Link>
          </p>
        </section>
      </div>
    </div>
  );
}
