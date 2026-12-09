import { ArrowRight } from 'lucide-react';
import { Link, Navigate } from 'react-router-dom';
import { Button } from '../components/primitives/button';
import { useAppSelector } from '../hooks/redux';

export default function Home() {
  const authenticated = useAppSelector(state => state.auth.isAuthenticated);
  if (authenticated) return <Navigate to="/dashboard" replace />;

  return (
    <section className="workspace-feature animate-fade-in mx-auto my-5 flex min-h-[calc(100dvh-6.5rem)] max-w-300 items-center rounded-xl px-6 py-12 sm:my-8 sm:px-12 lg:px-18">
      <div className="max-w-160">
        <h1 className="text-5xl font-medium tracking-[-0.045em] sm:text-7xl">Internal audit workspace</h1>
        <p className="mt-5 max-w-95 text-base leading-relaxed text-workspace-muted sm:text-lg">
          Access Audit Copilot with an account for your assigned audit role.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Button asChild size="lg" className="bg-workspace-accent text-workspace hover:bg-workspace-accent/85">
            <Link to="/login">Sign in <ArrowRight aria-hidden="true" /></Link>
          </Button>
          <Button asChild size="lg" variant="outline" className="border-white/25 bg-transparent text-workspace-foreground hover:bg-white/10">
            <Link to="/register">Create account</Link>
          </Button>
        </div>
      </div>
    </section>
  );
}
