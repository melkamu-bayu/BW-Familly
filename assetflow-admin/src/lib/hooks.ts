import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query';
import { api } from './api';
import type { Account, BusinessUnit } from './types';
import { useToast } from '../components/ui';

export function useAccounts() {
  return useQuery({ queryKey: ['accounts'], queryFn: () => api.get<Account[]>('/accounts') });
}

export function useBusinessUnits() {
  return useQuery({ queryKey: ['business-units'], queryFn: () => api.get<BusinessUnit[]>('/business-units'), staleTime: 60_000 });
}

/**
 * Wraps a write: shows a success toast, invalidates the given queries and
 * surfaces the API's error message on failure.
 */
export function useAction<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  { success, invalidate = [] }: { success?: string; invalidate?: QueryKey[] } = {},
) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      invalidate.forEach((key) => qc.invalidateQueries({ queryKey: key }));
      // Any write can move balances and dashboard figures.
      qc.invalidateQueries({ queryKey: ['dashboard'] });
      qc.invalidateQueries({ queryKey: ['accounts'] });
      if (success) toast(success, 'success');
    },
  });
}

export function errorText(error: unknown): string | null {
  if (!error) return null;
  return error instanceof Error ? error.message : 'Request failed';
}
