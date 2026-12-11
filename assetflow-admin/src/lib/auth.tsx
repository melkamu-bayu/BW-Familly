import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, onSessionExpired, refreshSession, request, tokens } from './api';
import { queryClient } from './queryClient';
import type { CurrentUser } from './types';

interface AuthContextValue {
  user: CurrentUser | null;
  status: 'loading' | 'authenticated' | 'anonymous';
  login: (email: string, password: string) => Promise<void>;
  /** Ends the session on the server. reason 'idle' = automatic sign-out after inactivity. */
  logout: (reason?: 'user' | 'idle') => Promise<void>;
  can: (resource: string, action: string) => boolean;
  reload: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [status, setStatus] = useState<AuthContextValue['status']>('loading');

  const loadMe = useCallback(async () => {
    const me = await api.get<CurrentUser>('/auth/me');
    setUser(me);
    setStatus('authenticated');
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      // Resume a session from the refresh token kept for this browser tab.
      if (tokens.refresh && (await refreshSession())) {
        try {
          await loadMe();
          return;
        } catch {
          /* fall through */
        }
      }
      if (!cancelled) setStatus('anonymous');
    })();
    const off = onSessionExpired(() => {
      queryClient.clear();
      setUser(null);
      setStatus('anonymous');
    });
    return () => {
      cancelled = true;
      off();
    };
  }, [loadMe]);

  const login = useCallback(
    async (email: string, password: string) => {
      const data = await request<{ access_token: string; refresh_token: string }>('/auth/login', {
        method: 'POST',
        body: { email: email.trim(), password },
        auth: false,
      });
      tokens.set(data.access_token, data.refresh_token);
      await loadMe();
    },
    [loadMe],
  );

  const logout = useCallback(async (reason: 'user' | 'idle' = 'user') => {
    const refresh = tokens.refresh;
    if (refresh) {
      try {
        await request('/auth/logout', { method: 'POST', body: { refresh_token: refresh, reason }, auth: false });
      } catch {
        /* best effort */
      }
    }
    tokens.clear();
    queryClient.clear();   // no data of this session stays in memory
    setUser(null);
    setStatus('anonymous');
  }, []);

  const can = useCallback(
    (resource: string, action: string) =>
      !!user && (user.permissions.includes('*') || user.permissions.includes(`${resource}:${action}`)),
    [user],
  );

  const value = useMemo(
    () => ({ user, status, login, logout, can, reload: loadMe }),
    [user, status, login, logout, can, loadMe],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
