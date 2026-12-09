import { Check } from 'lucide-react';
import type { EngagementStatus } from '../../api/audits';
import { cn } from '@/lib/utils';
import { LIFECYCLE, stageIndex } from './lifecycle';

export function LifecycleStepper({ status }: { status: EngagementStatus }) {
  const current = stageIndex(status);

  return (
    <ol aria-label="Engagement lifecycle" className="grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-7">
      {LIFECYCLE.map((stage, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <li
            key={stage.status}
            aria-current={active ? 'step' : undefined}
            className={cn(
              'relative flex min-h-28 flex-col gap-2 bg-card px-4 py-4',
              active && 'bg-primary text-primary-foreground',
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className={cn('font-mono text-xs tabular-nums', active ? 'text-primary-foreground/75' : 'text-muted-foreground')}>
                {String(index + 1).padStart(2, '0')}
              </span>
              {done && <Check aria-hidden="true" className="size-4 text-risk-low" />}
            </div>
            <span className="text-sm font-semibold leading-snug">{stage.label}</span>
            <span className={cn('text-xs leading-relaxed', active ? 'text-primary-foreground/80' : 'text-muted-foreground')}>
              {stage.summary}
            </span>
            <span className="sr-only">{done ? '(completed)' : active ? '(current stage)' : '(not started)'}</span>
          </li>
        );
      })}
    </ol>
  );
}
