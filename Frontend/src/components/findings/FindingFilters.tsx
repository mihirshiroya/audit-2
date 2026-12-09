import type { FindingFilterOptions } from '../../api/detection';
import { Button } from '../primitives/button';
import { FINDING_FILTER_KEYS, SEVERITY_LABELS, type FindingFilterKey } from './labels';

type Filters = Partial<Record<FindingFilterKey, string>>;

const fieldClass = 'h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';
const labelClass = 'flex flex-col gap-1.5 text-xs font-medium text-muted-foreground';

interface FindingFiltersProps {
  filters: Filters;
  options?: FindingFilterOptions;
  onChange: (values: Filters) => void;
}

export function FindingFilters({ filters, options, onChange }: FindingFiltersProps) {
  const select = (key: FindingFilterKey, label: string, all: string, items: { value: string; label: string }[]) => (
    <label className={labelClass}>
      <span>{label}</span>
      <select value={filters[key] ?? ''} onChange={event => onChange({ [key]: event.target.value || undefined })} className={fieldClass}>
        <option value="">{all}</option>
        {items.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
      </select>
    </label>
  );

  return (
    <form
      key={filters.search ?? ''}
      aria-label="Finding filters"
      className="grid gap-3 rounded-lg border border-border bg-card p-4 sm:grid-cols-2 lg:grid-cols-6"
      onSubmit={event => {
        event.preventDefault();
        const value = new FormData(event.currentTarget).get('search');
        onChange({ search: typeof value === 'string' && value.trim() ? value.trim() : undefined });
      }}
    >
      <label className={`${labelClass} sm:col-span-2`}>
        <span>Search</span>
        <span className="flex gap-2">
          <input type="search" name="search" defaultValue={filters.search ?? ''} placeholder="Title, vendor or record code" className={fieldClass} />
          <Button type="submit" variant="outline">Search</Button>
        </span>
      </label>
      {select('rule', 'Rule', 'All rules', options?.rules.map(rule => ({ value: rule.code, label: `${rule.code} ${rule.name}` })) ?? [])}
      {select('severity', 'Severity', 'All severities', (options?.severities ?? []).map(value => ({ value, label: SEVERITY_LABELS[value] })))}
      {select('status', 'Status', 'All statuses', options?.statuses.map(status => ({ value: status.value, label: status.label })) ?? [])}
      {select('department', 'Department', 'All departments', options?.departments.map(dept => ({ value: dept.id, label: dept.name })) ?? [])}
      {filters.control && select('control', 'Mapped control', 'All controls', [{ value: filters.control, label: filters.control }])}
      {((options?.engagements.length ?? 0) > 1 || filters.engagement) &&
        select('engagement', 'Engagement', 'All engagements', options?.engagements.map(item => ({ value: item.id, label: item.name })) ?? [])}
      <div className="flex items-end">
        <Button
          type="button"
          variant="ghost"
          onClick={() => onChange(Object.fromEntries(FINDING_FILTER_KEYS.map(key => [key, undefined])))}
        >
          Clear filters
        </Button>
      </div>
    </form>
  );
}
