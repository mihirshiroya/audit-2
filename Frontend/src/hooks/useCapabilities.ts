import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../api/client';
import { queryKeys } from '../api/queryKeys';
import type { components } from '../api/schema';
import { useAppSelector } from './redux';

type Capabilities = components['schemas']['Capabilities'];
export type Capability = Capabilities['capabilities'][number];

export function useCapabilities() {
  const userId = useAppSelector(({ auth }) => auth.isAuthenticated ? auth.user?.id : undefined);

  return useQuery({
    queryKey: queryKeys.auth.capabilities(userId),
    queryFn: async ({ signal }) => {
      const response = await apiClient.get('/api/v1/me/capabilities', { signal });
      return response.data;
    },
    enabled: Boolean(userId),
  });
}
