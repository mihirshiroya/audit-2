

import React from 'react';
import { Link } from 'react-router-dom';
import { Formik, Form, Field, type FieldProps } from 'formik';
import * as Yup from 'yup';
import { Button } from '../components/Ui/Button';
import { Input } from '../components/Ui/Input';
import { useAuth } from '../hooks/useAuth';

const forgotPasswordSchema = Yup.object().shape({
  email: Yup.string().email('Invalid email').required('Email is required'),
});

const ForgotPassword: React.FC = () => {
  const { forgotPassword } = useAuth();

  const handleSubmit = async (values: { email: string }) => {
    forgotPassword.mutate(values);
  };

  return (
    <div className="mx-auto grid min-h-[calc(100dvh-4rem)] max-w-300 place-items-center px-4 py-10 sm:px-8">
      <div className="max-w-md w-full space-y-8">
        <div>
          <h1 className="text-center text-3xl font-semibold tracking-tight text-foreground">
            Forgot your password?
          </h1>
          <p className="mt-2 text-center text-sm text-muted-foreground">
            Enter your email address and we'll send you a link to reset your password.
          </p>
        </div>

        <div className="rounded-xl border border-border bg-card p-5 sm:p-8">
          <Formik
            initialValues={{ email: '' }}
            validationSchema={forgotPasswordSchema}
            onSubmit={handleSubmit}
          >
            {({ errors, touched, isSubmitting }) => (
              <Form className="space-y-6">
                <Field name="email">
                  {({ field }: FieldProps<string>) => (
                    <Input
                      {...field}
                      type="email"
                      label="Email address"
                      autoComplete="email"
                      placeholder="Enter your email"
                      error={touched.email && errors.email ? errors.email : undefined}
                    />
                  )}
                </Field>

                <Button
                  type="submit"
                  loading={isSubmitting || forgotPassword.isPending}
                  className="w-full"
                >
                  Send Reset Link
                </Button>
              </Form>
            )}
          </Formik>

          <div className="mt-6 text-center">
            <Link
              to="/login"
              className="rounded-sm font-semibold text-primary underline-offset-4 hover:underline"
            >
              Back to Sign In
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ForgotPassword;