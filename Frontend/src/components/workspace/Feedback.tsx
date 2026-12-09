import { CircleAlert, FlaskConical, Inbox } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';

interface EmptyStateProps {
  title: string;
  description?: string;
  icon?: LucideIcon;
  action?: ReactNode;
}

export function EmptyState({ title, description, icon: Icon = Inbox, action }: EmptyStateProps) {
  return (
    <div className="grid justify-items-center gap-3 px-6 py-12 text-center sm:py-16">
      <span className="grid size-11 place-items-center rounded-lg border border-border bg-muted text-muted-foreground">
        <Icon className="size-5" aria-hidden="true" />
      </span>
      <div className="max-w-sm">
        <h2 className="text-base font-semibold text-foreground">{title}</h2>
        {description && <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

interface ErrorStateProps {
  title?: string;
  description?: string;
  onRetry?: () => void;
}

export function ErrorState({
  title = 'Unable to load this page',
  description = 'Try again in a moment.',
  onRetry,
}: ErrorStateProps) {
  return (
    <div className="rounded-lg border border-border bg-card px-5 py-6 sm:px-6">
      <div role="alert" className="flex gap-3">
        <CircleAlert className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden="true" />
        <div>
          <h2 className="font-semibold text-foreground">{title}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 rounded-md border border-border px-3 py-2 text-sm font-medium text-foreground hover:bg-muted"
        >
          Try again
        </button>
      )}
    </div>
  );
}

export function PageSkeleton({ label = 'Loading page', rows = 4 }: { label?: string; rows?: number }) {
  return (
    <div role="status" className="rounded-lg border border-border bg-card p-6">
      <span className="sr-only">{label}</span>
      <div aria-hidden="true" className="space-y-3 motion-safe:animate-pulse">
        <div className="mb-6 h-5 w-44 max-w-full rounded bg-muted" />
        {Array.from({ length: rows }, (_, row) => (
          <div key={row} className="h-8 w-full rounded bg-muted" />
        ))}
      </div>
    </div>
  );
}

export function DemoDataBanner({ children }: { children?: ReactNode }) {
  return (
    <aside aria-label="Demo data" className="flex items-start gap-3 rounded-lg border border-border bg-muted px-4 py-3">
      <FlaskConical className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <div className="text-sm leading-relaxed text-muted-foreground">
        <strong className="mr-2 font-semibold text-foreground">Demo data</strong>
        {children ?? 'This workspace uses fictional records.'}
      </div>
    </aside>
  );
}
