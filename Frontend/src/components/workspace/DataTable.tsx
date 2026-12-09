import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight } from 'lucide-react';
import type { ReactNode } from 'react';
import { flexRender, getCoreRowModel, useReactTable } from '@tanstack/react-table';
import type { ColumnDef, SortingState } from '@tanstack/react-table';
import { Button } from '../primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from './Feedback';
import type { useDataTableParams } from './useDataTableParams';

type TableControls = Pick<ReturnType<typeof useDataTableParams>,
  'ordering' | 'page' | 'pageSize' | 'pageSizes' | 'setOrdering' | 'setPage' | 'setPageSize'
>;

interface DataTableProps<Row> {
  label: string;
  rows: Row[];
  columns: ColumnDef<Row>[];
  rowCount: number;
  controls: TableControls;
  getRowId: (row: Row) => string;
  isLoading?: boolean;
  isError?: boolean;
  onRetry?: () => void;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: ReactNode;
}

export function DataTable<Row>({
  label,
  rows,
  columns,
  rowCount,
  controls,
  getRowId,
  isLoading,
  isError,
  onRetry,
  emptyTitle = 'No results',
  emptyDescription,
  emptyAction,
}: DataTableProps<Row>) {
  const { ordering, page, pageSize, pageSizes, setPage, setPageSize, setOrdering } = controls;
  const descending = ordering?.startsWith('-') ?? false;
  const sorting: SortingState = ordering ? [{ id: descending ? ordering.slice(1) : ordering, desc: descending }] : [];
  const pagination = { pageIndex: page - 1, pageSize };
  const pageCount = Math.max(1, Math.ceil(rowCount / pageSize));

  const table = useReactTable({
    data: rows,
    columns,
    pageCount,
    getCoreRowModel: getCoreRowModel(),
    getRowId,
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
    sortDescFirst: false,
    enableMultiSort: false,
    enableSortingRemoval: false,
    state: { pagination, sorting },
    onPaginationChange: (update) => {
      const next = typeof update === 'function' ? update(pagination) : update;
      setPage(next.pageIndex + 1);
    },
    onSortingChange: (update) => {
      const next = typeof update === 'function' ? update(sorting) : update;
      const sort = next[0];
      setOrdering(sort && `${sort.desc ? '-' : ''}${sort.id}`);
    },
  });

  if (isLoading) return <PageSkeleton label={`Loading ${label.toLowerCase()}`} />;
  if (isError) return <ErrorState title={`Unable to load ${label.toLowerCase()}`} onRetry={onRetry} />;

  return (
    <div className="rounded-lg border border-border bg-card">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{label}</caption>
          <thead className="bg-muted/65 text-muted-foreground">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id} className="border-b border-border">
                {group.headers.map((header) => {
                  const order = header.column.getIsSorted();
                  const Icon = order === 'asc' ? ArrowUp : order === 'desc' ? ArrowDown : ArrowUpDown;
                  const sortDirection = order === 'asc' ? 'ascending' : order === 'desc' ? 'descending' : undefined;
                  const title = flexRender(header.column.columnDef.header, header.getContext());
                  return (
                    <th
                      key={header.id}
                      colSpan={header.colSpan}
                      scope={header.colSpan > 1 ? 'colgroup' : 'col'}
                      aria-sort={sortDirection}
                      className="whitespace-nowrap px-4 py-3 text-xs font-semibold sm:px-5"
                    >
                      {!header.isPlaceholder && (header.column.getCanSort() ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="inline-flex min-h-7 items-center gap-2 rounded px-1 hover:text-foreground"
                        >
                          {title}<Icon className="size-3.5" aria-hidden="true" />
                        </button>
                      ) : title)}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-border text-foreground">
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="hover:bg-muted/45">
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="whitespace-nowrap px-4 py-3 sm:px-5">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && (
        <EmptyState
          title={page > pageCount ? 'Page unavailable' : emptyTitle}
          description={page > pageCount ? 'This page is outside the current results.' : emptyDescription}
          action={page > pageCount ? (
            <Button type="button" variant="outline" size="sm" onClick={() => setPage(1)}>Go to first page</Button>
          ) : emptyAction}
        />
      )}
      {(rowCount > 0 || page > 1) && (
        <nav aria-label={`${label} pagination`} className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 sm:px-5">
          <span aria-live="polite" className="text-sm tabular-nums text-muted-foreground">
            {rows.length > 0 ? `${(page - 1) * pageSize + 1}–${(page - 1) * pageSize + rows.length} of ${rowCount}` : `${rowCount} results`}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {pageSizes.length > 1 && (
              <label className="mr-1 flex items-center gap-2 text-sm text-muted-foreground">
                Rows per page
                <select
                  value={pageSize}
                  onChange={(event) => setPageSize(Number(event.target.value))}
                  className="h-8 rounded-md border border-border bg-background px-2 text-foreground"
                >
                  {pageSizes.map((size) => <option key={size} value={size}>{size}</option>)}
                </select>
              </label>
            )}
            <Button
              type="button"
              variant="outline"
              size="icon"
              aria-label="Previous page"
              disabled={!table.getCanPreviousPage()}
              onClick={() => table.previousPage()}
            >
              <ChevronLeft aria-hidden="true" />
            </Button>
            <Button
              type="button"
              variant="outline"
              size="icon"
              aria-label="Next page"
              disabled={!table.getCanNextPage()}
              onClick={() => table.nextPage()}
            >
              <ChevronRight aria-hidden="true" />
            </Button>
          </div>
        </nav>
      )}
    </div>
  );
}
