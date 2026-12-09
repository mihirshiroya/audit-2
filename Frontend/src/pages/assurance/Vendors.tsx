import { useQuery } from '@tanstack/react-query';
import type { ColumnDef } from '@tanstack/react-table';
import { Link, useParams } from 'react-router-dom';
import { assuranceApi, type VendorRow } from '../../api/assurance';
import { SEVERITY_TONE } from '../../components/findings/labels';
import { EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { RiskScore } from '../../components/workspace/RiskScore';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { formatCount, formatDay, formatMoney } from '../../lib/format';
import { AssuranceList, FindingLinks, Header, linkClass, Panel } from './AssuranceLayout';
import { label } from './form';

const columns: ColumnDef<VendorRow>[] = [
  { accessorKey: 'name', header: 'Vendor', cell: ({ row: { original: vendor } }) => (
    <div><Link to={`/vendors/${vendor.id}`} className={linkClass}>{vendor.name}</Link>
      <p className="font-mono text-xs text-muted-foreground">{vendor.code} · {vendor.city}</p></div>
  ) },
  { accessorKey: 'kycStatus', header: 'KYC', cell: ({ getValue }) => label(String(getValue())) },
  { accessorKey: 'totalPaid', header: 'Total paid', cell: ({ row }) => formatMoney(row.original.totalPaid) },
  { accessorKey: 'transactions', header: 'Transactions' },
  { accessorKey: 'bankChanges', header: 'Bank changes' },
  { accessorKey: 'openFindings', header: 'Open findings' },
  { id: 'riskScore', header: 'Highest finding risk', cell: ({ row }) => (
    row.original.topRiskScore == null ? '—' : <RiskScore score={row.original.topRiskScore} />
  ) },
];

export function Vendors() {
  return <AssuranceList scope="vendors" title="Vendors"
    description="Review vendor payment history, bank changes and open findings for the active dataset."
    columns={columns} load={assuranceApi.vendors} defaultOrdering="-riskScore"
    sortKeys={['name', 'totalPaid', 'transactions', 'openFindings', 'riskScore']} emptyTitle="No vendors in the active dataset"
    filters={[
      { key: 'search', name: 'Vendor name or code' },
      { key: 'risk', name: 'Risk', choices: [{ value: 'flagged', label: 'Flagged vendors' }] },
    ]} />;
}

export function VendorDetail() {
  const { id = '' } = useParams();
  const result = useQuery({ queryKey: ['vendors', 'detail', id], queryFn: ({ signal }) => assuranceApi.vendor(id, signal) });
  if (result.isPending) return <PageSkeleton label="Loading vendor" />;
  if (result.isError) return <ErrorState title="Unable to load vendor" onRetry={() => void result.refetch()} />;
  const vendor = result.data;

  return <section className="grid gap-6">
    <Header title={vendor.name}
      description={`${vendor.code} · ${vendor.city} · KYC ${label(vendor.kycStatus).toLowerCase()} · Onboarded ${formatDay(vendor.onboardedOn)}`}
      action={<RiskScore score={vendor.riskScore} />} />
    <dl className="grid grid-cols-2 gap-5 rounded-lg border border-border bg-card p-5 lg:grid-cols-4">
      {[
        ['Total paid', formatMoney(vendor.totals.paid)],
        ['Largest posting', formatMoney(vendor.totals.largest)],
        ['Transactions', formatCount(vendor.totals.transactions)],
        ['Payments', formatCount(vendor.totals.payments)],
      ].map(([name, value]) => <div key={name}>
        <dt className="text-sm text-muted-foreground">{name}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
      </div>)}
    </dl>
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="Risk indicators">
        {!vendor.indicators.length && <EmptyState title="No risk indicators" />}
        <ul className="divide-y divide-border">{vendor.indicators.map(indicator => <li key={indicator.code} className="space-y-1 py-3">
          <StatusBadge tone={SEVERITY_TONE[indicator.severity]}>{label(indicator.severity)}</StatusBadge>
          <p className="text-sm font-medium">{indicator.title}</p>
          <p className="text-sm text-muted-foreground">{indicator.detail}</p>
        </li>)}</ul>
      </Panel>
      <Panel title="Bank-change timeline">
        {!vendor.bankTimeline.length && <EmptyState title="No bank history" />}
        <ol className="divide-y divide-border">{vendor.bankTimeline.map((bank, index) => <li key={index} className="py-3 text-sm">
          <div className="flex flex-wrap justify-between gap-2">
            <strong>{bank.bankName} · {bank.accountNumber}</strong>
            <StatusBadge tone={bank.verified ? 'success' : 'warning'}>{bank.verified ? 'Verified' : 'Unverified'}</StatusBadge>
          </div>
          <p className="mt-1 text-muted-foreground">
            {formatDay(bank.effectiveFrom)} · {bank.kind === 'initial' ? 'Initial record' : 'Account changed'}
            {bank.changedBy && ` · ${bank.changedBy.code}`} · {bank.paymentsWithin30Days} payments within 30 days
          </p>
        </li>)}</ol>
      </Panel>
      <Panel title="Monthly activity">
        <p className="text-sm text-muted-foreground">{vendor.datasetVersion.label}</p>
        {!vendor.monthly.length && <EmptyState title="No payments to display" />}
        <dl className="divide-y divide-border">{vendor.monthly.map(month => <div key={month.month} className="flex justify-between gap-3 py-2 text-sm">
          <dt>{formatDay(`${month.month}-01`).split(' ').slice(1).join(' ')}</dt>
          <dd className="text-right tabular-nums">{formatMoney(month.amount)} · {formatCount(month.count)} postings</dd>
        </div>)}</dl>
      </Panel>
      <Panel title="Findings"><FindingLinks findings={vendor.findings} /></Panel>
    </div>
  </section>;
}
