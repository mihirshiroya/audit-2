import { FileText } from 'lucide-react';
import type { GeneratedReport } from '../../api/reports';
import { formatBytes, formatDateTime } from '../../lib/format';

interface ReportListProps {
  reports: GeneratedReport[];
  selectedId: string;
  onSelect: (id: string) => void;
}

export function ReportList({ reports, selectedId, onSelect }: ReportListProps) {
  return (
    <ul aria-label="Generated reports" className="flex flex-col overflow-hidden rounded-lg border border-border bg-card">
      {reports.map(report => {
        const active = report.id === selectedId;
        return (
          <li key={report.id} className="border-b border-border last:border-b-0">
            <button
              type="button"
              aria-current={active ? 'true' : undefined}
              onClick={() => onSelect(report.id)}
              className={`flex w-full items-start gap-3 px-4 py-3 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring ${active ? 'bg-primary/10' : 'hover:bg-muted'}`}
            >
              <FileText aria-hidden="true" className={`mt-0.5 size-4 shrink-0 ${active ? 'text-primary' : 'text-muted-foreground'}`} />
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-sm font-medium">{report.engagement.name}</span>
                  <span className="shrink-0 font-mono text-xs text-muted-foreground">v{report.version}</span>
                </span>
                <span className="text-xs text-muted-foreground">
                  Run {report.run.number} · {report.format.toUpperCase()}{report.pageCount > 0 ? ` · ${report.pageCount} pages` : ''} · {formatBytes(report.sizeBytes)}
                </span>
                <span className="text-xs text-muted-foreground">
                  {formatDateTime(report.createdAt)}{report.createdBy ? ` · ${report.createdBy.name}` : ''}
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
