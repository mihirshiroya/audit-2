import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import { adminApi } from '../api/admin';
import { queryKeys } from '../api/queryKeys';
import { Button } from '../components/primitives/button';
import { ConfirmDialog } from '../components/workspace/ConfirmDialog';
import { DataTable } from '../components/workspace/DataTable';
import { StatusBadge } from '../components/workspace/StatusBadge';
import { useDataTableParams } from '../components/workspace/useDataTableParams';
import { useAppSelector } from '../hooks/redux';
import { USER_ROLE_LABELS } from '../types';
import type { User, UserFilters, UserRole } from '../types';

const tableOptions = {
  filterKeys: ['search', 'role', 'provider', 'verified'],
  sortKeys: ['name', 'role', 'createdAt'],
  defaultOrdering: '-createdAt',
} as const;

const noUsers: User[] = [];
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
const fieldClass = 'h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';

const userActions = {
  activate: adminApi.activateUser,
  deactivate: adminApi.deactivateUser,
  delete: adminApi.deleteUser,
};

const actionMessages = {
  activate: 'User activated',
  deactivate: 'User deactivated',
  delete: 'User deleted',
};

type Action = keyof typeof userActions;

export default function UsersManagement() {
  const controls = useDataTableParams(tableOptions);
  const queryClient = useQueryClient();
  const currentUserId = useAppSelector((state) => state.auth.user?.id);
  const { search, role, provider, verified } = controls.filters;
  const validRole = role && Object.hasOwn(USER_ROLE_LABELS, role) ? role as UserRole : undefined;
  const filters: UserFilters = {
    page: controls.page,
    limit: controls.pageSize,
    ordering: controls.ordering,
    search,
    role: validRole,
    provider: provider === 'LOCAL' || provider === 'GOOGLE' ? provider : undefined,
    verified: verified === 'true' ? true : verified === 'false' ? false : undefined,
  };
  const users = useQuery({
    queryKey: queryKeys.users.list(filters),
    queryFn: async ({ signal }) => (await adminApi.getAllUsers(filters, signal)).data.data,
  });
  const changeUser = useMutation({
    mutationFn: async ({ action, userId }: { action: Action; userId: string }) => {
      await userActions[action](userId);
    },
    onSuccess: async (_, { action }) => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.users.all });
      toast.success(actionMessages[action]);
    },
  });
  const clearFilters = () => controls.setFilters({
    search: undefined,
    role: undefined,
    provider: undefined,
    verified: undefined,
  });

  const columns: ColumnDef<User>[] = [
    {
      id: 'name',
      accessorFn: (user) => `${user.firstName} ${user.lastName}`,
      header: 'Name',
      cell: ({ row: { original: user } }) => (
        <div className="flex items-center gap-3">
          <div className="grid size-8 shrink-0 place-items-center overflow-hidden rounded-full bg-primary/10 text-xs font-semibold text-primary">
            {user.avatar ? <img src={user.avatar} alt="" className="size-full object-cover" /> : (
              <span aria-hidden="true">{user.firstName.charAt(0)}{user.lastName.charAt(0)}</span>
            )}
          </div>
          <div>
            <Link to={`/admin/users/${encodeURIComponent(user.id)}`} className="rounded font-medium text-foreground hover:text-primary hover:underline">
              {[user.firstName, user.lastName].filter(Boolean).join(' ') || user.email}
            </Link>
            <p className="mt-0.5 text-xs text-muted-foreground">{user.email}</p>
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'role',
      header: 'Role',
      cell: ({ row }) => <StatusBadge tone={row.original.role === 'ADMIN' ? 'info' : 'neutral'}>{USER_ROLE_LABELS[row.original.role]}</StatusBadge>,
    },
    {
      accessorKey: 'provider',
      header: 'Sign-in method',
      enableSorting: false,
      cell: ({ row }) => row.original.provider === 'GOOGLE' ? 'Google' : 'Password',
    },
    {
      id: 'status',
      header: 'Status',
      cell: ({ row: { original: user } }) => (
        <div className="flex items-center gap-2">
          <StatusBadge tone={user.isActive ? 'success' : 'danger'}>{user.isActive ? 'Active' : 'Inactive'}</StatusBadge>
          <StatusBadge tone={user.isEmailVerified ? 'neutral' : 'warning'}>{user.isEmailVerified ? 'Verified' : 'Unverified'}</StatusBadge>
        </div>
      ),
    },
    {
      accessorKey: 'createdAt',
      header: 'Joined',
      cell: ({ row }) => dateFormat.format(new Date(row.original.createdAt)),
    },
    {
      id: 'actions',
      header: 'Actions',
      cell: ({ row: { original: user } }) => (
        user.id === currentUserId ? (
          <span className="text-xs text-muted-foreground">Your account</span>
        ) : (
          <div className="flex items-center gap-1">
            {user.isActive ? (
              <ConfirmDialog
                trigger={<Button type="button" variant="ghost" size="sm" disabled={changeUser.isPending}>Deactivate</Button>}
                title="Deactivate account?"
                description={`${user.email} will be signed out and unable to sign in until the account is reactivated.`}
                confirmLabel="Deactivate account"
                onConfirm={() => changeUser.mutateAsync({ userId: user.id, action: 'deactivate' })}
              />
            ) : (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={changeUser.isPending}
                onClick={() => changeUser.mutate({ userId: user.id, action: 'activate' })}
              >
                Activate
              </Button>
            )}
            <ConfirmDialog
              trigger={<Button type="button" variant="ghost" size="sm" disabled={changeUser.isPending}>Delete</Button>}
              title="Delete account?"
              description={`The account for ${user.email} and its sessions will be permanently deleted.`}
              confirmLabel="Delete account"
              destructive
              onConfirm={() => changeUser.mutateAsync({ userId: user.id, action: 'delete' })}
            />
          </div>
        )
      ),
    },
  ];

  return (
    <section className="mx-auto max-w-7xl space-y-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight text-foreground">Users</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">Find accounts, review access and manage sign-in status.</p>
      </header>

      <form
        aria-label="User filters"
        className="flex flex-wrap items-end gap-3 rounded-lg border border-border bg-card p-4"
        onSubmit={(event) => {
          event.preventDefault();
          const value = new FormData(event.currentTarget).get('user-search');
          controls.setFilters({ search: typeof value === 'string' ? value.trim() : undefined });
        }}
      >
        <label className="min-w-48 flex-1 space-y-1.5 text-xs font-medium text-muted-foreground">
          <span>Search users</span>
          <input
            key={search}
            type="search"
            name="user-search"
            defaultValue={search ?? ''}
            placeholder="Name or email"
            className={fieldClass}
          />
        </label>
        <label className="w-36 max-w-full space-y-1.5 text-xs font-medium text-muted-foreground">
          <span>Role</span>
          <select value={validRole ?? ''} onChange={(event) => controls.setFilters({ role: event.target.value })} className={fieldClass}>
            <option value="">All roles</option>
            {Object.entries(USER_ROLE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="w-36 max-w-full space-y-1.5 text-xs font-medium text-muted-foreground">
          <span>Sign-in method</span>
          <select
            value={filters.provider ?? ''}
            onChange={(event) => controls.setFilters({ provider: event.target.value })}
            className={fieldClass}
          >
            <option value="">All methods</option>
            <option value="LOCAL">Password</option>
            <option value="GOOGLE">Google</option>
          </select>
        </label>
        <label className="w-36 max-w-full space-y-1.5 text-xs font-medium text-muted-foreground">
          <span>Email status</span>
          <select
            value={filters.verified?.toString() ?? ''}
            onChange={(event) => controls.setFilters({ verified: event.target.value })}
            className={fieldClass}
          >
            <option value="">All statuses</option>
            <option value="true">Verified</option>
            <option value="false">Unverified</option>
          </select>
        </label>
        <div className="flex gap-2">
          <Button type="submit">Search</Button>
          <Button type="reset" variant="outline" onClick={clearFilters}>Clear filters</Button>
        </div>
      </form>

      <DataTable
        label="Users"
        rows={users.data?.users ?? noUsers}
        rowCount={users.data?.pagination.totalCount ?? 0}
        columns={columns}
        controls={controls}
        getRowId={(user) => user.id}
        isLoading={users.isPending}
        isError={users.isError}
        onRetry={() => { void users.refetch(); }}
        emptyTitle="No users found"
        emptyDescription="Search for another name or change your filters."
      />
    </section>
  );
}

