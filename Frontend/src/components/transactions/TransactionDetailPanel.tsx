import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { queryKeys } from '../../api/queryKeys';
import { transactionsApi, type TransactionDetail } from '../../api/transactions';
import { formatCount, formatDateTime, formatDay, formatMoney } from '../../lib/format';
import { ErrorState, PageSkeleton } from '../workspace/Feedback';
import { StatusBadge } from '../workspace/StatusBadge';

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="divide-y divide-border text-sm">
      {rows.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-6 gap-y-0.5 py-2">
          <dt className="text-muted-foreground">{term}</dt>
          <dd className="text-right font-medium">{value ?? '—'}</dd>
        </div>
      ))}
    </dl>
  );
}

function Block({ title, missing, children }: { title: string; missing?: string; children?: ReactNode }) {
  return (
    <section aria-label={title} className="rounded-lg border border-border bg-card px-4 py-3">
      <h3 className="text-sm font-semibold">{title}</h3>
      {children ?? <p className="mt-1 text-sm text-muted-foreground">{missing}</p>}
    </section>
  );
}

const person = (ref: { code: string; name: string } | null) => (ref ? `${ref.name} (${ref.code})` : '—');

function Body({ txn }: { txn: TransactionDetail }) {
  const po = txn.purchaseOrder;
  const invoice = txn.invoice;
  const payment = txn.payment;
  const vendor = txn.vendor;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <p className={`text-2xl font-semibold tabular-nums ${Number(txn.amount) < 0 ? 'text-risk-high' : ''}`}>
          {formatMoney(txn.amount, txn.currency)}
        </p>
        <StatusBadge tone={txn.status === 'posted' ? 'neutral' : 'warning'}>{txn.status}</StatusBadge>
      </div>
      <Facts rows={[
        ['Posted', formatDateTime(txn.postingDate)],
        ['Transaction date', formatDateTime(txn.transactionDate)],
        ['Department', txn.department?.name],
        ['Requester', person(txn.employee)],
        ['Approver', person(txn.approver)],
        ['Method', txn.paymentMethod || '—'],
        ['GL account', <span className="font-mono text-xs">{txn.glAccount || '—'}</span>],
      ]} />
      {txn.description && <p className="rounded-md bg-muted px-3 py-2 text-sm text-muted-foreground">{txn.description}</p>}

      <Block title="Purchase order" missing="No purchase order is linked to this transaction.">
        {po && (
          <div className="mt-1 flex flex-col gap-3">
            <Facts rows={[
              ['Number', <span className="font-mono text-xs">{po.number}</span>],
              ['Date', formatDay(po.poDate)],
              ['Total', formatMoney(po.totalAmount, po.currency)],
              ['Status', po.status],
              ['Requested by', person(po.requester)],
              ['Approved by', person(po.approver)],
            ]} />
            {po.items.length > 0 && (
              <table className="w-full text-left text-xs">
                <caption className="sr-only">Purchase order lines</caption>
                <thead className="text-muted-foreground">
                  <tr><th scope="col" className="py-1 font-semibold">Line</th><th scope="col" className="py-1 font-semibold">Item</th><th scope="col" className="py-1 text-right font-semibold">Qty</th><th scope="col" className="py-1 text-right font-semibold">Amount</th></tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {po.items.map(item => (
                    <tr key={item.lineNumber}>
                      <td className="py-1 tabular-nums">{item.lineNumber}</td>
                      <td className="py-1">{item.description}</td>
                      <td className="py-1 text-right tabular-nums">{formatCount(Number(item.quantity))}</td>
                      <td className="py-1 text-right tabular-nums">{formatMoney(item.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </Block>

      <Block title="Goods receipts" missing={po ? 'No goods receipt is recorded for this order.' : 'Not applicable without a purchase order.'}>
        {po && po.receipts.length > 0 && (
          <ul className="mt-1 divide-y divide-border text-sm">
            {po.receipts.map(receipt => (
              <li key={receipt.number} className="flex flex-wrap justify-between gap-2 py-2">
                <span className="font-mono text-xs">{receipt.number}</span>
                <span className="text-muted-foreground">{formatDay(receipt.receivedDate)} · {receipt.status}</span>
              </li>
            ))}
          </ul>
        )}
      </Block>

      <Block title="Invoice" missing="No invoice is linked to this transaction.">
        {invoice && (
          <Facts rows={[
            ['Invoice', <span className="font-mono text-xs">{invoice.code}</span>],
            ['Vendor invoice number', <span className="font-mono text-xs">{invoice.invoiceNumber}</span>],
            ['Date', formatDay(invoice.invoiceDate)],
            ['Amount', formatMoney(invoice.amount, invoice.currency)],
            ['Tax', formatMoney(invoice.taxAmount, invoice.currency)],
            ['Status', invoice.status],
          ]} />
        )}
      </Block>

      <Block title="Payment" missing="No payment is linked to this transaction.">
        {payment && (
          <Facts rows={[
            ['Reference', <span className="font-mono text-xs">{payment.reference}</span>],
            ['Date', formatDay(payment.paymentDate)],
            ['Amount', formatMoney(payment.amount, payment.currency)],
            ['Method', payment.method],
            ['Paid to account', <span className="font-mono text-xs">{payment.bankAccount || '—'}</span>],
          ]} />
        )}
      </Block>

      <Block title="Vendor" missing="No vendor is linked to this transaction.">
        {vendor && (
          <div className="mt-1 flex flex-col gap-3">
            <Facts rows={[
              ['Name', `${vendor.name} (${vendor.code})`],
              ['GSTIN', <span className="font-mono text-xs">{vendor.gstin || '—'}</span>],
              ['City', vendor.city || '—'],
              ['KYC', vendor.kycStatus],
              ['Onboarded', formatDay(vendor.onboardedOn)],
            ]} />
            <div>
              <h4 className="text-xs font-semibold text-muted-foreground">Bank account history</h4>
              <ol className="mt-1 divide-y divide-border text-sm">
                {vendor.bankHistory.map(bank => (
                  <li key={`${bank.accountNumber}-${bank.effectiveFrom}`} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span className="font-mono text-xs">{bank.accountNumber}</span>
                    <span className="flex items-center gap-2 text-xs text-muted-foreground">
                      {bank.bankName} · from {formatDay(bank.effectiveFrom)}
                      <StatusBadge tone={bank.verified ? 'success' : 'warning'}>{bank.verified ? 'Verified' : 'Unverified'}</StatusBadge>
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        )}
      </Block>
      <p className="text-xs text-muted-foreground">Bank account numbers are masked to the last four digits.</p>
    </div>
  );
}

export function TransactionDetailPanel({ id }: { id: string }) {
  const detail = useQuery({
    queryKey: queryKeys.transactions.detail(id),
    queryFn: ({ signal }) => transactionsApi.detail(id, signal),
  });
  if (detail.isPending) return <PageSkeleton label="Loading transaction" rows={6} />;
  if (detail.isError) return <ErrorState title="Unable to load this transaction" onRetry={() => void detail.refetch()} />;
  return <Body txn={detail.data} />;
}
