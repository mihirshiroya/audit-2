import type { TransactionFilterOptions } from '../../api/transactions';
import { Button } from '../primitives/button';
import { TRANSACTION_FILTER_KEYS, type TransactionFilterKey } from './filterKeys';

type Filters = Partial<Record<TransactionFilterKey, string>>;

const fieldClass = 'h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground';
const labelClass = 'flex flex-col gap-1.5 text-xs font-medium text-muted-foreground';

interface TransactionFiltersProps {
  filters: Filters;
  options?: TransactionFilterOptions;
  onChange: (values: Filters) => void;
}

export function TransactionFilters({ filters, options, onChange }: TransactionFiltersProps) {
  const read = (form: FormData, key: string) => {
    const value = form.get(key);
    return typeof value === 'string' && value.trim() ? value.trim() : undefined;
  };

  return (
    <form
      key={JSON.stringify(filters)}
      aria-label="Transaction filters"
      className="grid gap-3 rounded-lg border border-border bg-card p-4 sm:grid-cols-2 lg:grid-cols-4"
      onSubmit={event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        onChange({
          search: read(form, 'search'),
          dateFrom: read(form, 'dateFrom'),
          dateTo: read(form, 'dateTo'),
          amountMin: read(form, 'amountMin'),
          amountMax: read(form, 'amountMax'),
        });
      }}
    >
      <label className={`${labelClass} sm:col-span-2`}>
        <span>Search</span>
        <input type="search" name="search" defaultValue={filters.search ?? ''} placeholder="Code, description or vendor" className={fieldClass} />
      </label>
      <label className={labelClass}>
        <span>Vendor</span>
        <select value={filters.vendor ?? ''} onChange={event => onChange({ vendor: event.target.value || undefined })} className={fieldClass}>
          <option value="">All vendors</option>
          {options?.vendors.map(vendor => <option key={vendor.id} value={vendor.id}>{vendor.name}</option>)}
        </select>
      </label>
      <label className={labelClass}>
        <span>Department</span>
        <select value={filters.department ?? ''} onChange={event => onChange({ department: event.target.value || undefined })} className={fieldClass}>
          <option value="">All departments</option>
          {options?.departments.map(department => <option key={department.id} value={department.id}>{department.name}</option>)}
        </select>
      </label>
      <label className={labelClass}>
        <span>Status</span>
        <select value={filters.status ?? ''} onChange={event => onChange({ status: event.target.value || undefined })} className={fieldClass}>
          <option value="">All statuses</option>
          {options?.statuses.map(status => <option key={status} value={status}>{status}</option>)}
        </select>
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className={labelClass}>
          <span>Posted from</span>
          <input type="date" name="dateFrom" defaultValue={filters.dateFrom ?? ''} className={fieldClass} />
        </label>
        <label className={labelClass}>
          <span>Posted to</span>
          <input type="date" name="dateTo" defaultValue={filters.dateTo ?? ''} className={fieldClass} />
        </label>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className={labelClass}>
          <span>Min amount (₹)</span>
          <input type="number" inputMode="decimal" name="amountMin" defaultValue={filters.amountMin ?? ''} className={fieldClass} />
        </label>
        <label className={labelClass}>
          <span>Max amount (₹)</span>
          <input type="number" inputMode="decimal" name="amountMax" defaultValue={filters.amountMax ?? ''} className={fieldClass} />
        </label>
      </div>
      <div className="flex items-end gap-2">
        <Button type="submit">Apply</Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => onChange(Object.fromEntries(TRANSACTION_FILTER_KEYS.filter(key => key !== 'datasetVersion').map(key => [key, undefined])))}
        >
          Clear
        </Button>
      </div>
    </form>
  );
}
