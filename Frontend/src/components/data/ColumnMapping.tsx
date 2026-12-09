import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CircleAlert } from 'lucide-react';
import { useState } from 'react';
import { datasetsApi, type ColumnMapping as Mapping, type DatasetVersion } from '../../api/datasets';
import { queryKeys } from '../../api/queryKeys';
import { formatCount } from '../../lib/format';
import { Button } from '../primitives/button';
import { ErrorState, PageSkeleton } from '../workspace/Feedback';

const LOAD_ORDER = [
  'vendors', 'employees', 'vendor_bank_history', 'approval_matrix', 'purchase_orders',
  'purchase_order_items', 'goods_receipts', 'invoices', 'payments', 'transactions',
];
const label = (kind: string) => kind.replaceAll('_', ' ');

interface ColumnMappingProps {
  version: DatasetVersion;
  onValidated: (version: DatasetVersion) => void;
}

export function ColumnMapping({ version, onValidated }: ColumnMappingProps) {
  const queryClient = useQueryClient();
  const schema = useQuery({
    queryKey: queryKeys.datasets.schema(),
    queryFn: ({ signal }) => datasetsApi.schema(signal),
    staleTime: Infinity,
  });
  const [mapping, setMapping] = useState<Mapping>(() =>
    Object.fromEntries(version.files.map(file => [file.kind, { ...file.columnMapping }])),
  );

  const validate = useMutation({
    mutationFn: () => datasetsApi.validate(version.datasetId, version.id, mapping),
    onSuccess: async result => {
      queryClient.setQueryData(queryKeys.datasets.version(result.datasetId, result.id), result);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.datasets.list() }),
        queryClient.invalidateQueries({ queryKey: queryKeys.transactions.all }),
      ]);
      onValidated(result);
    },
  });

  if (schema.isPending) return <PageSkeleton label="Loading column definitions" />;
  if (schema.isError) return <ErrorState title="Unable to load column definitions" onRetry={() => void schema.refetch()} />;

  const files = [...version.files].sort((a, b) => LOAD_ORDER.indexOf(a.kind) - LOAD_ORDER.indexOf(b.kind));
  const unmapped = files.flatMap(file =>
    (schema.data[file.kind] ?? [])
      .filter(column => column.required && !mapping[file.kind]?.[column.name])
      .map(column => `${file.kind}.${column.name}`),
  );

  return (
    <section aria-labelledby="mapping-title" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="mapping-title" className="text-lg font-semibold tracking-tight">Map columns</h2>
          <p className="mt-1 max-w-xl text-sm leading-relaxed text-muted-foreground text-pretty">
            Matching column names and common ERP headers are mapped for you. Check each file, then validate. Rows load only
            when every file passes the structural checks.
          </p>
        </div>
        <Button type="button" disabled={validate.isPending || unmapped.length > 0} onClick={() => validate.mutate()}>
          {validate.isPending ? 'Validating…' : 'Validate and load'}
        </Button>
      </div>

      {unmapped.length > 0 && (
        <p role="status" className="flex items-start gap-2 rounded-md border border-risk-medium/25 bg-risk-medium/5 px-4 py-3 text-sm text-risk-medium">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <span>Map the required columns first: <span className="font-mono text-xs">{unmapped.join(', ')}</span></span>
        </p>
      )}

      <div className="flex flex-col gap-3">
        {files.map(file => {
          const columns = schema.data[file.kind] ?? [];
          const mappedCount = columns.filter(column => mapping[file.kind]?.[column.name]).length;
          return (
            <details key={file.id} open={columns.some(c => c.required && !mapping[file.kind]?.[c.name])} className="group rounded-lg border border-border bg-card">
              <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 px-5 py-3.5 [&::-webkit-details-marker]:hidden">
                <span className="flex items-center gap-3">
                  <span className="font-mono text-sm">{file.kind}.csv</span>
                  <span className="text-xs text-muted-foreground tabular-nums">{formatCount(file.rowCount)} rows</span>
                </span>
                <span className="text-xs text-muted-foreground tabular-nums">
                  {mappedCount} of {columns.length} columns mapped
                  <span className="ml-2 text-primary group-open:hidden">Show</span>
                  <span className="ml-2 hidden text-primary group-open:inline">Hide</span>
                </span>
              </summary>
              <div className="overflow-x-auto border-t border-border">
                <table className="w-full text-left text-sm">
                  <caption className="sr-only">Column mapping for {label(file.kind)}</caption>
                  <thead className="bg-muted/65 text-xs text-muted-foreground">
                    <tr>
                      <th scope="col" className="px-5 py-2.5 font-semibold">Expected column</th>
                      <th scope="col" className="px-5 py-2.5 font-semibold">Type</th>
                      <th scope="col" className="px-5 py-2.5 font-semibold">Column in your file</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {columns.map(column => {
                      const value = mapping[file.kind]?.[column.name] ?? '';
                      return (
                        <tr key={column.name}>
                          <th scope="row" className="px-5 py-2 font-mono text-xs font-normal">
                            {column.name}
                            {column.required && <span className="ml-1 text-risk-high" aria-label="required">*</span>}
                          </th>
                          <td className="px-5 py-2 text-xs text-muted-foreground">
                            {column.type}{column.references ? ` → ${label(column.references)}` : ''}
                          </td>
                          <td className="px-5 py-2">
                            <select
                              aria-label={`${file.kind} ${column.name}`}
                              value={value}
                              onChange={event => setMapping(current => ({
                                ...current,
                                [file.kind]: { ...current[file.kind], [column.name]: event.target.value },
                              }))}
                              className={`h-8 w-full min-w-44 rounded-md border bg-background px-2 text-sm ${
                                column.required && !value ? 'border-risk-medium' : 'border-input'
                              }`}
                            >
                              <option value="">Not mapped</option>
                              {file.columns.map(source => <option key={source} value={source}>{source}</option>)}
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </details>
          );
        })}
      </div>
    </section>
  );
}
