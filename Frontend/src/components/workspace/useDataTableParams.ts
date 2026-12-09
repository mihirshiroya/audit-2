import { useSearchParams } from 'react-router-dom';

type Ordering<Key extends string> = Key | `-${Key}`;

interface DataTableOptions<FilterKey extends string, SortKey extends string> {
  filterKeys: readonly FilterKey[];
  sortKeys: readonly SortKey[];
  defaultOrdering?: Ordering<SortKey>;
  pageSizes?: readonly number[];
}

const defaultPageSizes = [10, 25, 50] as const;

function parsePositiveInteger(value: string | null, fallback: number) {
  if (!value || !/^\d+$/.test(value)) return fallback;

  const integer = Number(value);
  return Number.isSafeInteger(integer) && integer > 0 ? integer : fallback;
}

export function useDataTableParams<FilterKey extends string, SortKey extends string>({
  filterKeys,
  sortKeys,
  defaultOrdering,
  pageSizes = defaultPageSizes,
}: DataTableOptions<FilterKey, SortKey>) {
  const [params, setParams] = useSearchParams();
  const defaultPageSize = pageSizes[0] ?? defaultPageSizes[0];
  const requestedSize = parsePositiveInteger(params.get('limit'), defaultPageSize);
  const pageSize = pageSizes.includes(requestedSize) ? requestedSize : defaultPageSize;
  const page = parsePositiveInteger(params.get('page'), 1);

  const isOrdering = (value?: string | null): value is Ordering<SortKey> =>
    sortKeys.some((key) => value === key || value === `-${key}`);

  const requestedOrdering = params.get('ordering');
  const ordering = isOrdering(requestedOrdering) ? requestedOrdering : defaultOrdering;
  const filters: Partial<Record<FilterKey, string>> = {};
  for (const key of filterKeys) {
    const value = params.get(key);
    if (value) filters[key] = value;
  }

  const update = (values: Record<string, string | undefined>) => {
    const nextParams = new URLSearchParams(params);
    for (const [key, value] of Object.entries(values)) {
      if (value) nextParams.set(key, value);
      else nextParams.delete(key);
    }
    if (nextParams.toString() !== params.toString()) {
      setParams(nextParams, { preventScrollReset: true });
    }
  };

  return {
    filters,
    ordering,
    page,
    pageSize,
    pageSizes,
    setPage: (nextPage: number) => update({ page: nextPage > 1 ? `${nextPage}` : undefined }),
    setPageSize: (nextSize: number) => {
      if (pageSizes.includes(nextSize)) {
        update({ limit: nextSize === defaultPageSize ? undefined : `${nextSize}`, page: undefined });
      }
    },
    setOrdering: (value?: string) => {
      update({ ordering: isOrdering(value) && value !== defaultOrdering ? value : undefined, page: undefined });
    },
    setFilters: (values: Partial<Record<FilterKey, string | undefined>>) => {
      const changes: Record<string, string | undefined> = { page: undefined };
      for (const key of filterKeys) {
        if (Object.hasOwn(values, key)) changes[key] = values[key];
      }
      update(changes);
    },
  };
}
