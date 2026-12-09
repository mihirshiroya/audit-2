export const TRANSACTION_FILTER_KEYS = [
  'search', 'vendor', 'department', 'status', 'dateFrom', 'dateTo', 'amountMin', 'amountMax', 'datasetVersion',
] as const;

export type TransactionFilterKey = (typeof TRANSACTION_FILTER_KEYS)[number];
