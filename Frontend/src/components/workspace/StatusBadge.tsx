import type { ReactNode } from 'react';

const colors = {
  neutral: 'bg-muted text-muted-foreground',
  info: 'bg-primary/10 text-primary',
  success: 'bg-risk-low/10 text-risk-low',
  warning: 'bg-risk-medium/10 text-risk-medium',
  danger: 'bg-risk-high/10 text-risk-high',
};

export function StatusBadge({ children, tone = 'neutral' }: { children: ReactNode; tone?: keyof typeof colors }) {
  return (
    <span className={`inline-flex max-w-full items-center rounded-md px-2 py-0.5 text-xs font-medium ${colors[tone]}`}>
      {children}
    </span>
  );
}
