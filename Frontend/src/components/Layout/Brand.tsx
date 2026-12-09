import { ScanLine } from 'lucide-react';
import { Link } from 'react-router-dom';
import { cn } from '@/lib/utils';

export function Brand({ href, compact = false, className }: { href: string; compact?: boolean; className?: string }) {
  return (
    <Link to={href} aria-label="Audit Copilot" className={cn('inline-flex min-w-0 items-center gap-3 rounded-md', className)}>
      <span className="grid size-9 shrink-0 place-items-center rounded-md bg-workspace-accent text-workspace">
        <ScanLine aria-hidden="true" size={21} strokeWidth={2} />
      </span>
      {!compact && <span className="truncate text-[17px] font-semibold tracking-tight">Audit Copilot</span>}
    </Link>
  );
}
