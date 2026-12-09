import { keepPreviousData, useQuery } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link, useSearchParams } from 'react-router-dom';
import { queryKeys } from '../../api/queryKeys';
import { transactionsApi, type TransactionListParams, type TransactionRow } from '../../api/transactions';
import { TransactionDetailPanel } from '../../components/transactions/TransactionDetailPanel';
import { TRANSACTION_FILTER_KEYS } from '../../components/transactions/filterKeys';
import { TransactionFilters } from '../../components/transactions/TransactionFilters';
import { Button } from '../../components/primitives/button';
import { DataTable } from '../../components/workspace/DataTable';
import { DemoDataBanner } from '../../components/workspace/Feedback';
import { SideSheet } from '../../components/workspace/SideSheet';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { useDataTableParams } from '../../components/workspace/useDataTableParams';
import { formatDay, formatMoney } from '../../lib/format';

const tableOptions = {
  filterKeys: TRANSACTION_FILTER_KEYS,
  sortKeys: ['postingDate', 'transactionDate', 'amount', 'code'],
  defaultOrdering: '-postingDate',
  pageSizes: [25, 50, 100],
} as const;

const noRows: TransactionRow[] = [];

function columns(open: (id: string) => void): ColumnDef<TransactionRow>[] {
  return [
    {
      accessorKey: 'code',
      header: 'Transaction',
      cell: ({ row: { original } }) => (
        <button
          type="button"
          onClick={() => open(original.id)}
          className="font-mono text-xs font-medium text-primary underline-offset-4 hover:underline"
        >
          {original.code}
        </button>
      ),
    },
    {
      accessorKey: 'postingDate',
      header: 'Posted',
      cell: ({ row }) => <time dateTime={row.original.postingDate} className="tabular-nums text-muted-foreground">{formatDay(row.original.postingDate)}</time>,
    },
    {
      id: 'vendor',
      header: 'Vendor',
      enableSorting: false,
      cell: ({ row: { original } }) => <span className="block max-w-56 truncate">{original.vendor?.name ?? '—'}</span>,
    },
    {
      id: 'department',
      header: 'Department',
      enableSorting: false,
      cell: ({ row }) => row.original.department?.name ?? '—',
    },
    {
      accessorKey: 'amount',
      header: () => <span className="block text-right">Amount</span>,
      cell: ({ row: { original } }) => (
        <span className={`block text-right tabular-nums ${Number(original.amount) < 0 ? 'text-risk-high' : ''}`}>
          {formatMoney(original.amount, original.currency)}
        </span>
      ),
    },
    {
      id: 'links',
      header: 'Documents',
      enableSorting: false,
      cell: ({ row: { original } }) => (
        <span className="flex gap-1 text-xs">
          {[['PO', original.purchaseOrder], ['INV', original.invoice], ['PAY', original.payment]].map(([label, ref]) => (
            <span key={label as string} className={`rounded px-1.5 py-0.5 font-mono ${ref ? 'bg-secondary text-secondary-foreground' : 'bg-muted text-muted-foreground/60 line-through'}`}>
              {label as string}
            </span>
          ))}
        </span>
      ),
    },
    {
      accessorKey: 'status',
      header: 'Status',
      enableSorting: false,
      cell: ({ row }) => <StatusBadge tone={row.original.status === 'posted' ? 'neutral' : 'warning'}>{row.original.status}</StatusBadge>,
    },
  ];
}

export default function TransactionExplorer() {
  const controls = useDataTableParams(tableOptions);
  const [searchParams, setSearchParams] = useSearchParams();
  const selected = searchParams.get('txn') ?? '';
  const setSelected = (id?: string) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set('txn', id);
    else next.delete('txn');
    setSearchParams(next, { preventScrollReset: true });
  };

  const params: TransactionListParams = {
    page: controls.page,
    pageSize: controls.pageSize,
    ordering: controls.ordering,
    ...controls.filters,
  };
  const datasetVersion = controls.filters.datasetVersion;
  const options = useQuery({
    queryKey: queryKeys.transactions.filters(datasetVersion),
    queryFn: ({ signal }) => transactionsApi.filters(datasetVersion, signal),
  });
  const list = useQuery({
    queryKey: queryKeys.transactions.list(params),
    queryFn: ({ signal }) => transactionsApi.list(params, signal),
    placeholderData: keepPreviousData,
  });
  const hasFilters = TRANSACTION_FILTER_KEYS.some(key => key !== 'datasetVersion' && controls.filters[key]);
  const noData = options.isSuccess && !options.data.datasetVersion;

  return (
    <section className="flex flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-balance">Transactions</h1>
          <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground text-pretty">
            Ledger postings from the latest loaded dataset version. Open a transaction to see its purchase order, receipts, invoice, payment and vendor.
          </p>
        </div>
        {options.data?.datasetVersion && (
          <p className="text-xs text-muted-foreground">Dataset: <span className="font-medium text-foreground">{options.data.datasetVersion.label}</span></p>
        )}
      </header>
      <DemoDataBanner>Transactions come from a synthetic dataset for a fictional company.</DemoDataBanner>

      <TransactionFilters filters={controls.filters} options={options.data} onChange={controls.setFilters} />

      <DataTable
        label="Transactions"
        rows={list.data?.data ?? noRows}
        rowCount={list.data?.pagination.total ?? 0}
        columns={columns(id => setSelected(id))}
        controls={controls}
        getRowId={row => row.id}
        isLoading={list.isPending}
        isError={list.isError}
        onRetry={() => void list.refetch()}
        emptyTitle={noData ? 'No dataset loaded yet' : hasFilters ? 'No transactions match' : 'No transactions'}
        emptyDescription={noData ? 'Upload and validate a dataset on the Data page first.' : hasFilters ? 'Change the filters or clear them.' : undefined}
        emptyAction={noData ? <Button asChild variant="outline" size="sm"><Link to="/data">Go to data sources</Link></Button> : undefined}
      />

      <SideSheet
        open={Boolean(selected)}
        onOpenChange={open => { if (!open) setSelected(); }}
        title={list.data?.data.find(row => row.id === selected)?.code ?? 'Transaction'}
        description="Related procure-to-pay records"
      >
        {selected && <TransactionDetailPanel id={selected} />}
      </SideSheet>
    </section>
  );
}
