import { Link, useLocation } from 'react-router-dom';
import { useAppSelector } from '../../hooks/redux';
import { Button } from '../primitives/button';
import { Brand } from './Brand';

export default function Header() {
  const authenticated = useAppSelector(state => state.auth.isAuthenticated);
  const { pathname } = useLocation();

  return (
    <header className="border-b border-border bg-card">
      <div className="mx-auto flex h-16 max-w-300 items-center justify-between gap-4 px-4 sm:px-8">
        <Brand href={authenticated ? '/dashboard' : '/'} />
        {pathname !== '/login' && (
          <Button variant="ghost" asChild>
            <Link to={authenticated ? '/dashboard' : '/login'}>{authenticated ? 'Overview' : 'Sign in'}</Link>
          </Button>
        )}
      </div>
    </header>
  );
}
