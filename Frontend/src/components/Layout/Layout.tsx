import { Outlet } from 'react-router-dom';
import Header from './Header';

export default function Layout() {
  return (
    <div className="min-h-dvh bg-background">
      <a href="#public-main" className="skip-link">Skip to content</a>
      <Header />
      <main id="public-main" tabIndex={-1} className="outline-none">
        <Outlet />
      </main>
    </div>
  );
}
