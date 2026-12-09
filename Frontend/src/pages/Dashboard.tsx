import { ArrowRight, CircleCheck, KeyRound, Layers3, MailWarning, UserRound } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { useCapabilities } from '../hooks/useCapabilities';
import { Button } from '../components/primitives/button';
import { DemoDataBanner, ErrorState, PageSkeleton } from '../components/workspace/Feedback';
import { canOpenSection, workspaceRoutes } from '../components/Layout/workspaceRoutes';
import { OverviewAnalytics } from '../components/overview/OverviewAnalytics';
import { USER_ROLE_LABELS } from '../types';

const overviewLinks = ['/engagements', '/findings', '/remediation', '/reports'];

export default function Dashboard() {
  const { user, resendVerification } = useAuth();
  const access = useCapabilities();
  if (!user) return null;

  const sections = overviewLinks.flatMap(path => {
    const route = workspaceRoutes.find(item => item.path === path);
    return route && canOpenSection(route.anyOf, access.data?.capabilities ?? []) ? [route] : [];
  });
  const isDemo = user.email.toLowerCase().endsWith('@audit-copilot.test');
  const role = USER_ROLE_LABELS[access.data?.role ?? user.role];

  return (
    <div className="space-y-6 lg:space-y-8">
      {isDemo && <DemoDataBanner>You're signed in with a seeded demo account.</DemoDataBanner>}
      <section aria-labelledby="overview-title" className="workspace-feature animate-fade-in rounded-xl px-6 py-9 sm:px-9 sm:py-11 lg:px-12">
        <div className="mb-5 flex items-center gap-2 text-workspace-accent">
          <Layers3 aria-hidden="true" size={17} />
          <span className="font-mono text-xs tracking-[0.12em] uppercase">Audit workspace</span>
        </div>
        <h1 id="overview-title" className="text-4xl font-medium tracking-[-0.045em] sm:text-6xl">Overview</h1>
        <p className="mt-4 max-w-95 text-sm leading-relaxed text-workspace-muted sm:text-base">
          {user.firstName}, open the audit sections available to your role and manage your account.
        </p>
      </section>

      {!user.isEmailVerified && (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-risk-medium/25 bg-risk-medium/5 p-4">
          <p className="flex items-center gap-2 text-sm text-risk-medium"><MailWarning aria-hidden="true" size={17} /> Verify your email address.</p>
          <Button variant="outline" disabled={resendVerification.isPending} onClick={() => resendVerification.mutate()}>Resend verification</Button>
        </div>
      )}

      {access.data?.capabilities.includes('investigate') && <OverviewAnalytics />}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <section aria-labelledby="sections-title" className="min-w-0 rounded-lg border border-border bg-card">
          <div className="border-b border-border px-5 py-5 sm:px-6">
            <h2 id="sections-title" className="text-lg font-semibold tracking-tight">Audit sections</h2>
          </div>
          {access.isPending ? <div className="p-5"><PageSkeleton label="Loading audit access" rows={3} /></div> :
            access.isError ? <div className="p-5"><ErrorState onRetry={() => void access.refetch()} /></div> :
            sections.length ? (
              <ul className="divide-y divide-border">
                {sections.map(({ path, label, icon: Icon }) => (
                  <li key={path}>
                    <Link to={path} className="group flex min-h-15 items-center justify-between gap-3 px-5 py-3 text-sm font-semibold transition-colors hover:bg-muted focus-visible:-outline-offset-3 sm:px-6">
                      <span className="flex items-center gap-3"><Icon aria-hidden="true" size={18} className="text-primary" />{label}</span>
                      <ArrowRight aria-hidden="true" size={16} className="text-muted-foreground transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none" />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <p className="px-5 py-6 text-sm text-muted-foreground sm:px-6">Your account has no assigned audit sections.</p>}
        </section>

        <section aria-labelledby="account-title" className="min-w-0 rounded-lg border border-border bg-card">
          <div className="border-b border-border px-5 py-5 sm:px-6">
            <h2 id="account-title" className="text-lg font-semibold tracking-tight">Account access</h2>
          </div>
          <dl className="space-y-4 px-5 py-5 text-sm sm:px-6">
            <div className="flex flex-wrap justify-between gap-1"><dt className="text-muted-foreground">Role</dt><dd className="font-medium">{role}</dd></div>
            <div className="flex flex-wrap justify-between gap-1"><dt className="text-muted-foreground">Email status</dt><dd className="flex items-center gap-1.5 font-medium">{user.isEmailVerified ? <><CircleCheck aria-hidden="true" size={15} className="text-risk-low" /> Verified</> : 'Unverified'}</dd></div>
            {access.data?.reportsScoped && <div className="flex flex-wrap justify-between gap-1"><dt className="text-muted-foreground">Report access</dt><dd className="font-medium">Your assignments</dd></div>}
          </dl>
          <div className="flex flex-wrap gap-2 border-t border-border px-5 py-4 sm:px-6">
            <Button asChild variant="outline" size="sm"><Link to="/profile"><UserRound aria-hidden="true" /> View profile</Link></Button>
            <Button asChild variant="ghost" size="sm"><Link to="/security"><KeyRound aria-hidden="true" /> Security</Link></Button>
          </div>
        </section>
      </div>
    </div>
  );
}
