import { QueryClient } from '@tanstack/react-query';
import { ApiError } from './api';

/** Shared cache of server data; cleared on every sign-out so nothing of the previous session stays in memory. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
    },
  },
});
