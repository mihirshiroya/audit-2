import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { toast } from 'react-toastify';
import { adminApi } from '../api/admin';
import { apiErrorMessage } from '../api/errors';
import { queryKeys } from '../api/queryKeys';
import { Input } from '../components/Ui/Input';
import { Button } from '../components/primitives/button';
import { ConfirmDialog } from '../components/workspace/ConfirmDialog';
import { ErrorState, PageSkeleton } from '../components/workspace/Feedback';
import { useAppSelector } from '../hooks/redux';
import { USER_ROLE_LABELS, type User, type UserRole } from '../types';

const accountFields = [
  ['firstName', 'First name'], ['lastName', 'Last name'], ['email', 'Email address'],
] as const;

function AccountDetail({ user }: { user: User }) {
  const loggedInId = useAppSelector(state => state.auth.user?.id);
  const [draft, setDraft] = useState<Pick<User, 'firstName' | 'lastName' | 'email'> | null>(null);
  const [selectedRole, setRole] = useState<UserRole | null>(null);
  const navigate = useNavigate();
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: async ({ request }: { request: () => Promise<unknown>; message: string }) => {
      await request();
    },
    onSuccess: async (_, { message }) => {
      await client.invalidateQueries({ queryKey: queryKeys.users.all });
      toast.success(message);
    },
  });
  const role = selectedRole ?? user.role;
  const busy = mutation.isPending;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(16rem,2fr)]">
      <section className="rounded-lg border border-border bg-card p-5 sm:p-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Account information</h2>
          {!draft && <Button variant="outline" onClick={() => {
            mutation.reset();
            setDraft({ firstName: user.firstName, lastName: user.lastName, email: user.email });
          }}>Edit user</Button>}
        </div>
        {draft ? (
          <form className="space-y-4" onSubmit={event => {
            event.preventDefault();
            void mutation.mutateAsync({ request: () => adminApi.updateUser(user.id, draft), message: 'User updated' })
              .then(() => setDraft(null)).catch(() => undefined);
          }}>
            {accountFields.map(([key, label]) => (
              <Input key={key} label={label} value={draft[key]} required type={key === 'email' ? 'email' : 'text'}
                onChange={event => setDraft({ ...draft, [key]: event.target.value })} />
            ))}
            {mutation.isError && <p role="alert" className="text-sm text-destructive">{apiErrorMessage(mutation.error, 'Unable to save the account.')}</p>}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>Save changes</Button>
              <Button type="button" variant="ghost" disabled={busy} onClick={() => setDraft(null)}>Cancel</Button>
            </div>
          </form>
        ) : (
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            {[
              ...accountFields.map(([key, label]) => [label, user[key]]),
              ['Role', USER_ROLE_LABELS[user.role]], ['Provider', user.provider],
              ['Email status', user.isEmailVerified ? 'Verified' : 'Unverified'],
              ['Account status', user.isActive ? 'Active' : 'Inactive'],
              ['Joined', new Date(user.createdAt).toLocaleDateString()],
              ['Last updated', new Date(user.updatedAt).toLocaleDateString()],
              ...(user.lastLoginAt ? [['Last sign-in', new Date(user.lastLoginAt).toLocaleString()]] : []),
            ].map(([label, value]) => (
              <div className="min-w-0" key={label}>
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="mt-1 wrap-break-word font-medium">{value}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>
      <section className="space-y-4 rounded-lg border border-border bg-card p-5 sm:p-6">
        <h2 className="text-lg font-semibold">Access controls</h2>
        {user.id === loggedInId ? <p className="text-sm text-muted-foreground">Another administrator can change your role or account status.</p> : (
          <>
            <label className="block text-sm font-medium">
              Role
              <select value={role} onChange={event => setRole(event.target.value as UserRole)}
                className="mt-2 block h-10 w-full rounded-md border border-input bg-card px-3">
                {Object.entries(USER_ROLE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <ConfirmDialog
              trigger={<Button variant="outline" disabled={role === user.role || busy}>Change role</Button>}
              title="Change user role?"
              description={`Set this account's role to ${USER_ROLE_LABELS[role]}.`}
              confirmLabel="Change role"
              onConfirm={async () => {
                await mutation.mutateAsync({ request: () => adminApi.updateUserRole(user.id, role), message: 'User role updated' });
                setRole(null);
              }}
            />
            <div className="flex flex-wrap gap-2 border-t border-border pt-4">
              {user.isActive ? (
                <ConfirmDialog
                  trigger={<Button variant="outline" disabled={busy}>Deactivate user</Button>}
                  title="Deactivate user?" description="This account will lose access to Audit Copilot."
                  confirmLabel="Deactivate user" destructive
                  onConfirm={() => mutation.mutateAsync({ request: () => adminApi.deactivateUser(user.id), message: 'User deactivated' })}
                />
              ) : (
                <Button variant="outline" disabled={busy} onClick={() => mutation.mutate({
                  request: () => adminApi.activateUser(user.id), message: 'User activated',
                })}>Activate user</Button>
              )}
              <ConfirmDialog
                trigger={<Button variant="destructive" disabled={busy}>Delete user</Button>}
                title="Delete user?" description="This permanently deletes the account."
                confirmLabel="Delete user" destructive
                onConfirm={async () => {
                  await mutation.mutateAsync({ request: () => adminApi.deleteUser(user.id), message: 'User deleted' });
                  navigate('/admin/users');
                }}
              />
            </div>
          </>
        )}
      </section>
    </div>
  );
}

export default function UserDetail() {
  const { id = '' } = useParams<{ id: string }>();
  const user = useQuery({
    queryKey: queryKeys.users.detail(id),
    queryFn: async () => (await adminApi.getUserById(id)).data.data.user,
  });

  return (
    <div className="space-y-6">
      <Button variant="ghost" size="sm" asChild><Link to="/admin/users"><ArrowLeft aria-hidden="true" /> Users</Link></Button>
      <h1 className="text-3xl font-semibold tracking-tight">User details</h1>
      {user.isPending ? <PageSkeleton label="Loading user" /> :
        user.isError ? <ErrorState title="Unable to load user" onRetry={() => void user.refetch()} /> :
        <AccountDetail key={user.data.id} user={user.data} />}
    </div>
  );
}
