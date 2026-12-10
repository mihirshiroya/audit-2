import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { ChevronDown, ChevronRight, KeyRound, LogOut, Menu, PanelLeft, UserRound, X } from 'lucide-react';
import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { Button } from '../primitives/button';
import { useAppSelector } from '../../hooks/redux';
import { useAuth } from '../../hooks/useAuth';
import { useCapabilities } from '../../hooks/useCapabilities';
import { USER_ROLE_LABELS } from '../../types';
import { cn } from '@/lib/utils';
import { Brand } from './Brand';
import { NotificationsMenu } from './NotificationsMenu';
import { canOpenSection, getBreadcrumbs, workspaceGroups } from './workspaceRoutes';

const menuItem = 'flex min-h-10 cursor-pointer items-center gap-3 rounded-sm px-3 text-sm outline-none data-highlighted:bg-muted';

function AccountMenu() {
  const user = useAppSelector(state => state.auth.user);
  const { logout } = useAuth();
  if (!user) return null;

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button type="button" variant="ghost" className="h-11 gap-2 px-2" aria-label="Account menu">
          <span aria-hidden="true" className="grid size-8 place-items-center rounded-full bg-secondary text-xs text-primary">
            {user.firstName[0]}{user.lastName[0]}
          </span>
          <span className="hidden max-w-40 truncate md:block">{user.firstName} {user.lastName}</span>
          <ChevronDown aria-hidden="true" className="text-muted-foreground" />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={8} className="z-50 w-64 rounded-lg border border-border bg-popover p-1 text-popover-foreground shadow-lg">
          <DropdownMenu.Label className="px-3 py-2">
            <span className="block truncate text-sm font-semibold">{user.email}</span>
            <span className="text-xs text-muted-foreground">{USER_ROLE_LABELS[user.role]}</span>
          </DropdownMenu.Label>
          <DropdownMenu.Separator className="mx-2 my-1 h-px bg-border" />
          <DropdownMenu.Item asChild className={menuItem}>
            <Link to="/profile"><UserRound aria-hidden="true" size={16} /> Profile</Link>
          </DropdownMenu.Item>
          <DropdownMenu.Item asChild className={menuItem}>
            <Link to="/security"><KeyRound aria-hidden="true" size={16} /> Security</Link>
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="mx-2 my-1 h-px bg-border" />
          <DropdownMenu.Item className={cn(menuItem, 'text-destructive')} onSelect={() => logout.mutate(false)} disabled={logout.isPending}>
            <LogOut aria-hidden="true" size={16} /> Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

function WorkspaceNavigation({ collapsed, mobileOpen, onNavigate }: { collapsed: boolean; mobileOpen: boolean; onNavigate: () => void }) {
  const { data } = useCapabilities();
  const capabilities = data?.capabilities ?? [];
  return (
    <aside className={cn(
      'workspace-nav min-w-0 bg-workspace text-workspace-foreground md:sticky md:top-0 md:flex md:h-dvh md:flex-col',
      mobileOpen ? 'flex flex-col' : 'hidden',
    )}>
      <div className="hidden h-16 shrink-0 items-center border-b border-white/10 px-5 md:flex">
        <Brand href="/dashboard" compact={collapsed} />
      </div>
      <nav id="workspace-navigation" aria-label="Audit workspace" className="min-h-0 overflow-y-auto px-3 py-4 md:grow">
        {workspaceGroups.map(group => {
          const items = group.items.filter(route => canOpenSection(route.anyOf, capabilities));
          if (!items.length) return null;
          return (
            <div key={group.label} className={cn('mb-4 last:mb-0', collapsed && 'md:mb-3')}>
              <p className={cn('px-3 pb-1 font-mono text-[10px] tracking-[0.14em] text-workspace-muted uppercase', collapsed && 'md:sr-only')}>
                {group.label}
              </p>
              <ul className="space-y-0.5">
                {items.map(({ path, label, icon: Icon }) => (
                  <li key={path}>
                    <NavLink
                      to={path}
                      onClick={onNavigate}
                      aria-label={label}
                      title={collapsed ? label : undefined}
                      className={({ isActive }) => cn(
                        'flex min-h-10 items-center gap-3 rounded-md px-3 text-sm transition-colors',
                        collapsed && 'md:justify-center md:px-0',
                        isActive ? 'bg-workspace-active font-semibold text-workspace-accent' : 'text-workspace-muted hover:bg-white/8 hover:text-workspace-foreground',
                      )}
                    >
                      <Icon aria-hidden="true" size={17} strokeWidth={1.8} className="shrink-0" />
                      <span className={cn('truncate', collapsed && 'md:sr-only')}>{label}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </nav>
    </aside>
  );
}

export function WorkspaceLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const { pathname } = useLocation();
  const crumbs = getBreadcrumbs(pathname);

  return (
    <div className={cn('min-h-dvh bg-background md:grid', collapsed ? 'md:grid-cols-[4.75rem_minmax(0,1fr)]' : 'md:grid-cols-[15rem_minmax(0,1fr)]')}>
      <a href="#workspace-main" className="skip-link">Skip to content</a>
      <div className="sticky top-0 z-40 flex h-16 items-center justify-between gap-2 border-b border-border bg-card px-4 md:hidden">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={mobileOpen ? 'Close workspace navigation' : 'Open workspace navigation'}
          aria-controls="workspace-navigation"
          aria-expanded={mobileOpen}
          onClick={() => setMobileOpen(open => !open)}
        >
          {mobileOpen ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}
        </Button>
        <Brand href="/dashboard" />
        <AccountMenu />
      </div>
      <WorkspaceNavigation collapsed={collapsed} mobileOpen={mobileOpen} onNavigate={() => setMobileOpen(false)} />
      <div className="min-w-0">
        <header className="flex min-h-11 items-center justify-between gap-3 border-b border-border bg-card px-4 md:sticky md:top-0 md:z-30 md:min-h-16 md:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="hidden md:inline-flex"
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-controls="workspace-navigation"
              aria-expanded={!collapsed}
              onClick={() => setCollapsed(value => !value)}
            >
              <PanelLeft aria-hidden="true" />
            </Button>
            <nav aria-label="Breadcrumb">
              <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                {crumbs.map((crumb, index) => (
                  <li key={crumb.path} className="flex items-center gap-2">
                    {index > 0 && <ChevronRight aria-hidden="true" size={13} className="text-muted-foreground" />}
                    {index === crumbs.length - 1
                      ? <span aria-current="page" className="font-semibold">{crumb.label}</span>
                      : <Link className="text-muted-foreground hover:text-foreground" to={crumb.path}>{crumb.label}</Link>}
                  </li>
                ))}
              </ol>
            </nav>
          </div>
          <div className="flex items-center gap-1">
            <NotificationsMenu />
            <div className="hidden md:block"><AccountMenu /></div>
          </div>
        </header>
        <main id="workspace-main" tabIndex={-1} className="mx-auto w-full max-w-350 px-4 py-6 outline-none sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
