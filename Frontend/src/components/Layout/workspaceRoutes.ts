import {
  Activity, ArrowLeftRight, Bot, BriefcaseBusiness, Building2, ChartNoAxesCombined, ClipboardList,
  Database, FileText, Flag, LayoutDashboard, ListChecks, MessagesSquare, Search, Settings, ShieldCheck, Users,
  type LucideIcon,
} from 'lucide-react';
import type { Capability } from '../../hooks/useCapabilities';

type WorkspaceRoute = {
  path: string;
  label: string;
  icon: LucideIcon;
  description: string;
  anyOf?: readonly Capability[];
};

type WorkspaceGroup = { label: string; items: WorkspaceRoute[] };

export const workspaceGroups: WorkspaceGroup[] = [
  {
    label: 'Workspace',
    items: [
      { path: '/dashboard', label: 'Overview', icon: LayoutDashboard, description: 'Your audit workspace.' },
      { path: '/engagements', label: 'Engagements', icon: BriefcaseBusiness, anyOf: ['run_audit'], description: 'Audit plans and engagement history will appear here.' },
      { path: '/data', label: 'Data', icon: Database, anyOf: ['upload_data'], description: 'Uploaded datasets and validation results will appear here.' },
      { path: '/transactions', label: 'Transactions', icon: ArrowLeftRight, anyOf: ['investigate'], description: 'Transactions will appear after a dataset is validated.' },
    ],
  },
  {
    label: 'Assurance',
    items: [
      { path: '/findings', label: 'Findings', icon: Flag, anyOf: ['investigate'], description: 'Findings will appear once audit runs produce exceptions for review.' },
      { path: '/investigations', label: 'Investigations', icon: Search, anyOf: ['investigate'], description: 'Investigation cases and evidence requests will appear here.' },
      { path: '/controls', label: 'Controls', icon: ShieldCheck, anyOf: ['run_audit'], description: 'Control mappings and test results will appear here.' },
      { path: '/vendors', label: 'Vendors', icon: Building2, anyOf: ['investigate'], description: 'Vendor records and payment histories will appear here.' },
      { path: '/remediation', label: 'Remediation', icon: ListChecks, anyOf: ['assign_remediation', 'submit_evidence'], description: 'Corrective actions and evidence submissions will appear here.' },
    ],
  },
  {
    label: 'Knowledge',
    items: [
      { path: '/policies', label: 'Policies', icon: FileText, anyOf: ['run_audit'], description: 'Policy versions and clauses will appear here.' },
      { path: '/reports', label: 'Reports', icon: ChartNoAxesCombined, anyOf: ['view_reports'], description: 'Published audit reports in your scope will appear here.' },
      { path: '/assistant', label: 'Assistant', icon: MessagesSquare, anyOf: ['investigate'], description: 'Ask grounded questions about audit data and policies.' },
      { path: '/ai', label: 'AI', icon: Bot, anyOf: ['investigate'], description: 'Policy retrieval metrics and labeled evaluation cases.' },
    ],
  },
  {
    label: 'Administration',
    items: [
      { path: '/audit-logs', label: 'Audit logs', icon: Activity, anyOf: ['manage_users'], description: 'Recorded changes to audit records will appear here.' },
      { path: '/settings', label: 'Settings', icon: Settings, anyOf: ['manage_users'], description: 'Workspace rules and model configuration will appear here.' },
      { path: '/admin', label: 'Admin', icon: Users, anyOf: ['manage_users'], description: 'Manage accounts and workspace access.' },
    ],
  },
];

export const workspaceRoutes = workspaceGroups.flatMap(group => group.items);

export const accountRoutes = [
  { path: '/profile', label: 'Profile' },
  { path: '/security', label: 'Security' },
  { path: '/admin/users', label: 'Users' },
];

export const canOpenSection = (anyOf: readonly Capability[] | undefined, granted: readonly Capability[]) =>
  !anyOf?.length || anyOf.some(capability => granted.includes(capability));

export const getBreadcrumbs = (pathname: string) => {
  if (pathname.startsWith('/admin/users/')) {
    return [
      { path: '/admin', label: 'Admin' },
      { path: '/admin/users', label: 'Users' },
      { path: pathname, label: 'User details', icon: ClipboardList },
    ];
  }
  if (pathname === '/admin/users') return [{ path: '/admin', label: 'Admin' }, accountRoutes[2]];

  const engagements = { path: '/engagements', label: 'Engagements' };
  if (pathname === '/engagements/new') return [engagements, { path: pathname, label: 'New engagement' }];
  const engagement = /^\/engagements\/([^/]+)(\/edit)?$/.exec(pathname);
  if (engagement) {
    const detail = { path: `/engagements/${engagement[1]}`, label: 'Engagement' };
    return engagement[2] ? [engagements, detail, { path: pathname, label: 'Edit' }] : [engagements, detail];
  }

  const finding = /^\/findings\/([^/]+)$/.exec(pathname);
  if (finding) return [{ path: '/findings', label: 'Findings' }, { path: pathname, label: 'Finding' }];

  if (/^\/assistant\/runs\/[^/]+$/.test(pathname)) {
    return [{ path: '/assistant', label: 'Assistant' }, { path: pathname, label: 'Trace' }];
  }

  const detail = /^\/(vendors|investigations|controls|remediation)\/([^/]+)$/.exec(pathname);
  if (detail) {
    const parent = workspaceRoutes.find(route => route.path === `/${detail[1]}`);
    const labels = { vendors: 'Vendor', investigations: 'Case', controls: 'Control', remediation: 'Corrective action' };
    if (parent) return [parent, { path: pathname, label: detail[2] === 'new' ? 'New' : labels[detail[1] as keyof typeof labels] }];
  }

  const current = [...workspaceRoutes, ...accountRoutes].find(route => route.path === pathname);
  return current ? [current] : [];
};
