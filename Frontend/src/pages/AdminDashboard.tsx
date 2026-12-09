import { useQuery } from '@tanstack/react-query';
import { ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { adminApi } from '../api/admin';
import { queryKeys } from '../api/queryKeys';
import { Button } from '../components/primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from '../components/workspace/Feedback';

export default function AdminDashboard() {
  const query = useQuery({
    queryKey: queryKeys.users.stats(),
    queryFn: async () => (await adminApi.getUserStats()).data.data,
  });
  const stats = query.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold tracking-tight">Admin</h1>
        <Button asChild><Link to="/admin/users">Manage users <ArrowRight aria-hidden="true" /></Link></Button>
      </div>
      {query.isPending ? <PageSkeleton label="Loading user statistics" /> :
        query.isError ? <ErrorState title="Unable to load user statistics" onRetry={() => void query.refetch()} /> :
        stats && (
          <>
            <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {[
                ['Total users', stats.totalUsers],
                ['Active users', stats.activeUsers],
                ['Verified users', stats.verifiedUsers],
                ['New users (7 days)', stats.recentUsers],
              ].map(([label, value]) => (
                <div key={label} className="rounded-lg border border-border bg-card p-5">
                  <dt className="text-sm text-muted-foreground">{label}</dt>
                  <dd className="mt-2 text-3xl font-semibold tracking-tight tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
            <section className="overflow-hidden rounded-lg border border-border bg-card">
              <h2 className="border-b border-border px-5 py-4 text-lg font-semibold">User breakdown</h2>
              {stats.breakdown.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead className="bg-muted text-muted-foreground">
                      <tr>{['Role', 'Provider', 'Email verified', 'Active', 'Count'].map(label => <th key={label} scope="col" className="px-5 py-3 font-medium">{label}</th>)}</tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {stats.breakdown.map(item => (
                        <tr key={[item.role, item.provider, item.isEmailVerified, item.isActive].join(':')}>
                          <th scope="row" className="whitespace-nowrap px-5 py-3 font-medium">{item.role}</th>
                          <td className="px-5 py-3">{item.provider}</td>
                          <td className="px-5 py-3">{item.isEmailVerified ? 'Yes' : 'No'}</td>
                          <td className="px-5 py-3">{item.isActive ? 'Yes' : 'No'}</td>
                          <td className="px-5 py-3 tabular-nums">{item._count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <EmptyState title="No user records" />}
            </section>
          </>
        )}
    </div>
  );
}
