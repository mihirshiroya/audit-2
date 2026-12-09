
import React, { useState } from 'react';
import { Formik, Form, Field, type FieldProps } from 'formik';
import * as Yup from 'yup';
import { toast } from 'react-toastify';
import { useAuth } from '../hooks/useAuth';
import { useGooglePopup } from '../hooks/useGooglePopup';
import { useAppDispatch } from '../hooks/redux';
import { updateUser } from '../store/slices/authSlice';
import { Button } from '../components/Ui/Button';
import { Input } from '../components/Ui/Input';
import { Card } from '../components/Ui/Card';
import { ErrorState, PageSkeleton } from '../components/workspace/Feedback';
import { USER_ROLE_LABELS } from '../types';

const profileSchema = Yup.object().shape({
  firstName: Yup.string()
    .min(2, 'First name must be at least 2 characters')
    .max(50, 'First name must be less than 50 characters')
    .matches(/^[a-zA-Z\s]+$/, 'First name can only contain letters and spaces')
    .required('First name is required'),
  lastName: Yup.string()
    .min(2, 'Last name must be at least 2 characters')
    .max(50, 'Last name must be less than 50 characters')
    .matches(/^[a-zA-Z\s]+$/, 'Last name can only contain letters and spaces')
    .required('Last name is required'),
  email: Yup.string()
    .email('Invalid email')
    .required('Email is required'),
});

const Profile: React.FC = () => {
  const { user, updateProfile, googleAuthStatus, unlinkGoogle } = useAuth();
  const dispatch = useAppDispatch();
  const { googleLoading, openGooglePopup } = useGooglePopup();
  const googleStatus = googleAuthStatus.data?.data;
  const [isEditing, setIsEditing] = useState(false);

  const handleUpdateProfile = async (values: Yup.InferType<typeof profileSchema>) => {
    updateProfile.mutate(values, {
      onSuccess: () => {
        setIsEditing(false);
      }
    });
  };

  const handleLinkGoogle = () => {
    openGooglePopup('link', (linkedUser) => {
      dispatch(updateUser(linkedUser));
      void googleAuthStatus.refetch();
      toast.success('Google account linked successfully');
    });
  };

  const handleUnlinkGoogle = () => {
    unlinkGoogle.mutate();
  };

  if (!user) return null;

  return (
    <div className="mx-auto max-w-4xl px-4 py-7 sm:px-6 lg:px-8">
      <div className="mb-8">
        <h1 className="text-3xl font-semibold tracking-tight text-foreground">Profile Settings</h1>
        <p className="mt-2 text-muted-foreground">
          Manage your account information and preferences.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        <Card className="lg:col-span-1">
          <div className="text-center">
            <div className="mx-auto w-32 h-32 bg-primary-100 rounded-full flex items-center justify-center mb-4">
              {user.avatar ? (
                <img src={user.avatar} alt="Avatar" className="w-32 h-32 rounded-full object-cover" />
              ) : (
                <span className="text-primary-600 font-bold text-3xl">
                  {user.firstName?.charAt(0)}{user.lastName?.charAt(0)}
                </span>
              )}
            </div>
            <h3 className="text-lg font-semibold text-foreground">
              {user.firstName} {user.lastName}
            </h3>
            <p className="text-muted-foreground">{user.email}</p>
            <div className="mt-4 space-y-2">
              <div className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
                user.isEmailVerified ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800'
              }`}>
                {user.isEmailVerified ? 'Email Verified' : 'Email Unverified'}
              </div>
              <div role="group" aria-label="Account role" className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-secondary text-secondary-foreground ml-2">
                {USER_ROLE_LABELS[user.role]}
              </div>
            </div>
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-lg font-semibold text-foreground">Personal Information</h2>
            {!isEditing && (
              <Button
                variant="outline"
                onClick={() => setIsEditing(true)}
              >
                Edit Profile
              </Button>
            )}
          </div>

          {isEditing ? (
            <Formik
              initialValues={{
                firstName: user.firstName,
                lastName: user.lastName,
                email: user.email,
              }}
              validationSchema={profileSchema}
              onSubmit={handleUpdateProfile}
            >
              {({ errors, touched, isSubmitting }) => (
                <Form className="space-y-6">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <Field name="firstName">
                      {({ field }: FieldProps<string>) => (
                        <Input
                          {...field}
                          label="First Name"
                          error={touched.firstName && errors.firstName ? errors.firstName : undefined}
                        />
                      )}
                    </Field>

                    <Field name="lastName">
                      {({ field }: FieldProps<string>) => (
                        <Input
                          {...field}
                          label="Last Name"
                          error={touched.lastName && errors.lastName ? errors.lastName : undefined}
                        />
                      )}
                    </Field>
                  </div>

                  <Field name="email">
                    {({ field }: FieldProps<string>) => (
                      <Input
                        {...field}
                        label="Email Address"
                        error={touched.email && errors.email ? errors.email : undefined}
                        helperText="Changing your email will require re-verification"
                      />
                    )}
                  </Field>

                  <div className="flex space-x-3">
                    <Button
                      type="submit"
                      loading={isSubmitting || updateProfile.isPending}
                    >
                      Save Changes
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setIsEditing(false)}
                    >
                      Cancel
                    </Button>
                  </div>
                </Form>
              )}
            </Formik>
          ) : (
            <div className="space-y-4">
              <div>
                <label className="text-sm font-medium text-muted-foreground">First Name</label>
                <p className="text-foreground">{user.firstName}</p>
              </div>
              <div>
                <label className="text-sm font-medium text-muted-foreground">Last Name</label>
                <p className="text-foreground">{user.lastName}</p>
              </div>
              <div>
                <label className="text-sm font-medium text-muted-foreground">Email Address</label>
                <p className="text-foreground">{user.email}</p>
              </div>
              <div>
                <label className="text-sm font-medium text-muted-foreground">Account Provider</label>
                <p className="text-foreground">{user.provider}</p>
              </div>
              <div>
                <label className="text-sm font-medium text-muted-foreground">Member Since</label>
                <p className="text-foreground">{new Date(user.createdAt).toLocaleDateString()}</p>
              </div>
            </div>
          )}
        </Card>
      </div>

      <Card className="mt-8">
        <h2 className="text-lg font-semibold text-foreground mb-6">Account Integration</h2>
        
        {googleAuthStatus.isLoading ? (
          <PageSkeleton label="Loading Google account status" rows={1} />
        ) : googleAuthStatus.isError && !googleStatus ? (
          <ErrorState
            title="Unable to load Google account status"
            onRetry={() => void googleAuthStatus.refetch()}
          />
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border p-4">
            <div className="flex items-center">
              <svg className="w-8 h-8 mr-3" viewBox="0 0 24 24">
                <path
                  fill="#4285F4"
                  d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                />
                <path
                  fill="#34A853"
                  d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                />
                <path
                  fill="#EA4335"
                  d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                />
              </svg>
              <div>
                <h3 className="font-medium text-foreground">Google Account</h3>
                <p className="text-sm text-muted-foreground">
                  {googleStatus?.isLinked
                    ? 'Your Google account is connected'
                    : 'Connect your Google account for easier sign-in'}
                </p>
              </div>
            </div>
            <div>
              {googleStatus?.isLinked ? (
                <Button
                  variant="outline"
                  onClick={handleUnlinkGoogle}
                  loading={unlinkGoogle.isPending}
                  disabled={!googleStatus.canUnlink}
                >
                  Disconnect
                </Button>
              ) : (
                <Button
                  onClick={handleLinkGoogle}
                  loading={googleLoading}
                  disabled={googleLoading}
                >
                  Connect Google
                </Button>
              )}
            </div>
          </div>
        )}
        
        {googleStatus?.isLinked && !googleStatus.canUnlink && (
          <p className="mt-2 text-sm text-amber-600">
            You cannot disconnect Google as it's your only authentication method. Please set a password first.
          </p>
        )}
      </Card>
    </div>
  );
};

export default Profile;
