import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAppSelector } from '../hooks/redux';
import { useCapabilities, type Capability } from '../hooks/useCapabilities';
import { AccessDenied } from '../pages/WorkspaceSection';
import { canOpenSection } from './Layout/workspaceRoutes';
import { ErrorState, PageSkeleton } from './workspace/Feedback';

interface ProtectedRouteProps {
  children: ReactNode;
  requireAuth?: boolean;
  requireVerification?: boolean;
  redirectTo?: string;
  anyOf?: readonly Capability[];
}

function CapabilityBoundary({ children, anyOf }: { children: ReactNode; anyOf: readonly Capability[] }) {
  const access = useCapabilities();

  if (access.isPending) return <PageSkeleton label="Checking access" />;
  if (access.isError) return <ErrorState title="Unable to check access" onRetry={() => void access.refetch()} />;
  return canOpenSection(anyOf, access.data.capabilities) ? children : <AccessDenied />;
}

export default function ProtectedRoute({
  children,
  requireAuth = true,
  requireVerification = false,
  redirectTo = '/login',
  anyOf,
}: ProtectedRouteProps) {
  const { isAuthenticated, user } = useAppSelector(state => state.auth);
  const location = useLocation();

  if (requireAuth && !isAuthenticated) {
    return <Navigate to={redirectTo} state={{ from: location }} replace />;
  }
  if (requireVerification && !user?.isEmailVerified) return <Navigate to="/verify-email" replace />;
  if (!requireAuth && isAuthenticated) return <Navigate to="/dashboard" replace />;

  return anyOf?.length ? <CapabilityBoundary anyOf={anyOf}>{children}</CapabilityBoundary> : children;
}
