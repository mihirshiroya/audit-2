import { LockKeyhole } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Button } from '../components/primitives/button';
import { EmptyState } from '../components/workspace/Feedback';
import type { workspaceRoutes } from '../components/Layout/workspaceRoutes';

export function WorkspaceSection({ route }: { route: (typeof workspaceRoutes)[number] }) {
  const Icon = route.icon;
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-semibold tracking-tight">{route.label}</h1>
      <div className="rounded-lg border border-border bg-card">
        <EmptyState title="No records to display" description={route.description} icon={Icon} />
      </div>
    </div>
  );
}

export function AccessDenied() {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-semibold tracking-tight">Access denied</h1>
      <EmptyState
        title="This section requires additional access"
        description="Contact your workspace administrator if you need access to this section."
        icon={LockKeyhole}
        action={<Button asChild><Link to="/dashboard">Back to Overview</Link></Button>}
      />
    </div>
  );
}
