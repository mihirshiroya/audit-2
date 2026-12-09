import api from './config';

type Ref<Extra> = ({ id: string } & Extra) | null;
type Envelope<T> = { success: boolean; message: string; data: T };
type Page<T> = {
  success: boolean;
  data: T[];
  pagination: { page: number; pageSize: number; total: number; totalPages: number };
};

export interface TransactionRow {
  id: string;
  code: string;
  transactionDate: string;
  postingDate: string;
  amount: string;
  currency: string;
  status: string;
  paymentMethod: string;
  glAccount: string;
  description: string;
  vendor: Ref<{ code: string; name: string }>;
  department: Ref<{ code: string; name: string }>;
  employee: Ref<{ code: string; name: string }>;
  purchaseOrder: Ref<{ number: string }>;
  invoice: Ref<{ code: string; invoiceNumber: string }>;
  payment: Ref<{ reference: string }>;
}

export interface TransactionDetail extends Omit<TransactionRow, 'purchaseOrder' | 'invoice' | 'payment' | 'vendor'> {
  approver: Ref<{ code: string; name: string }>;
  purchaseOrder: Ref<{
    number: string; poDate: string; totalAmount: string; currency: string; status: string;
    requester: Ref<{ code: string; name: string }>;
    approver: Ref<{ code: string; name: string }>;
    items: { lineNumber: number; description: string; quantity: string; unitPrice: string; amount: string }[];
    receipts: { number: string; receivedDate: string; quantityReceived: string; status: string }[];
  }>;
  invoice: Ref<{
    code: string; invoiceNumber: string; invoiceDate: string; amount: string; taxAmount: string;
    currency: string; status: string;
  }>;
  payment: Ref<{
    reference: string; paymentDate: string; amount: string; currency: string; method: string; bankAccount: string;
  }>;
  vendor: Ref<{
    code: string; name: string; gstin: string; city: string; kycStatus: string; onboardedOn: string;
    bankHistory: { accountNumber: string; ifsc: string; bankName: string; effectiveFrom: string; verified: boolean }[];
  }>;
}

export interface TransactionFilterOptions {
  datasetVersion: { id: string; label: string } | null;
  vendors: { id: string; code: string; name: string }[];
  departments: { id: string; code: string; name: string }[];
  statuses: string[];
}

export interface TransactionListParams {
  page: number;
  pageSize: number;
  ordering?: string;
  vendor?: string;
  department?: string;
  status?: string;
  dateFrom?: string;
  dateTo?: string;
  amountMin?: string;
  amountMax?: string;
  search?: string;
}

export const transactionsApi = {
  list: async (params: TransactionListParams, signal?: AbortSignal) =>
    (await api.get<Page<TransactionRow>>('/v1/transactions', { params, signal })).data,

  filters: async (datasetVersion?: string, signal?: AbortSignal) =>
    (await api.get<Envelope<TransactionFilterOptions>>('/v1/transactions/filters', {
      params: { datasetVersion }, signal,
    })).data.data,

  detail: async (id: string, signal?: AbortSignal) =>
    (await api.get<Envelope<TransactionDetail>>(`/v1/transactions/${encodeURIComponent(id)}`, { signal })).data.data,
};
