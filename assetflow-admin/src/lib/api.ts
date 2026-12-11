/**
 * Thin, typed client for the AssetFlow API.
 *
 * - Access token lives in memory; the refresh token in sessionStorage
 *   (cleared when the tab closes).
 * - Concurrent 401s share ONE refresh call: the API rotates refresh tokens,
 *   so parallel refreshes would look like token theft and revoke every session.
 */

/**
 * Production default is same-origin ("/api/v1"): Cloudflare Pages proxies it
 * to the API Worker (functions/api/[[path]].ts). Override with
 * VITE_API_BASE_URL (e.g. http://localhost:8000/api/v1 for local dev).
 */
export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1';

const REFRESH_KEY = 'assetflow.refresh';

export class ApiError extends Error {
  status: number;
  details: unknown;
  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

let accessToken: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;
const sessionListeners = new Set<() => void>();

export const tokens = {
  get access() {
    return accessToken;
  },
  get refresh() {
    try {
      return sessionStorage.getItem(REFRESH_KEY);
    } catch {
      return null;
    }
  },
  set(access: string, refresh: string) {
    accessToken = access;
    try {
      sessionStorage.setItem(REFRESH_KEY, refresh);
    } catch {
      /* storage unavailable: session lasts until reload */
    }
  },
  clear() {
    accessToken = null;
    try {
      sessionStorage.removeItem(REFRESH_KEY);
    } catch {
      /* ignore */
    }
  },
};

const NOTICE_KEY = 'assetflow.signout-notice';

/** A message for the sign-in page explaining why the user was signed out. */
export function setSignoutNotice(message: string): void {
  try { sessionStorage.setItem(NOTICE_KEY, message); } catch { /* storage unavailable */ }
}
export function takeSignoutNotice(): string | null {
  try {
    const m = sessionStorage.getItem(NOTICE_KEY);
    sessionStorage.removeItem(NOTICE_KEY);
    return m;
  } catch {
    return null;
  }
}

export const IDLE_SIGNOUT_MESSAGE = 'You have been logged out due to inactivity. Please sign in again.';

/** The user's 'Log out after inactivity' limit, shared by the timer and the settings form. */
type IdleListener = (minutes: number) => void;
const idleListeners = new Set<IdleListener>();
export function publishIdleLimit(minutes: number): void {
  for (const l of idleListeners) l(minutes);
}
export function onIdleLimit(listener: IdleListener): () => void {
  idleListeners.add(listener);
  return () => idleListeners.delete(listener);
}

/** Called when the session can no longer be refreshed (user must sign in). */
export function onSessionExpired(listener: () => void): () => void {
  sessionListeners.add(listener);
  return () => sessionListeners.delete(listener);
}

function messageFrom(body: unknown, status: number): string {
  if (body && typeof body === 'object') {
    const b = body as Record<string, unknown>;
    if (typeof b.error === 'string' && b.error !== 'Validation failed') return b.error;
    if (Array.isArray(b.detail) && b.detail.length) {
      const first = b.detail[0] as { loc?: unknown[]; msg?: string };
      const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : undefined;
      return field ? `${String(field).replace(/_/g, ' ')}: ${first.msg}` : first.msg ?? 'Validation failed';
    }
    if (typeof b.detail === 'string') return b.detail;
  }
  if (status === 0) return 'Cannot reach the BW Family Asset Manager server. Check your connection.';
  if (status === 403) return 'You do not have permission to do this.';
  if (status === 404) return 'Not found.';
  if (status >= 500) return 'The server had a problem. Please try again.';
  return `Request failed (${status})`;
}

async function doRefresh(): Promise<boolean> {
  const refresh = tokens.refresh;
  if (!refresh) return false;
  try {
    let res: Response | null = null;
    // A busy server (5xx) is not a rejected session: retry before giving up,
    // so reloading the page doesn't sign the user out.
    for (let attempt = 1; attempt <= 4; attempt++) {
      res = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      if (res.status < 500) break;
      await new Promise((r) => setTimeout(r, 1000 * attempt));
    }
    if (res && res.status === 401) {
      // e.g. "Signed out after 15 minutes of inactivity" (server-side idle timeout)
      try {
        const detail = ((await res.json()) as { detail?: unknown }).detail;
        if (typeof detail === 'string' && /inactivity/i.test(detail)) setSignoutNotice(detail);
      } catch { /* non-JSON */ }
    }
    if (!res || !res.ok) return false;
    const data = (await res.json()) as { access_token: string; refresh_token: string };
    tokens.set(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

export function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = doRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function buildUrl(path: string, query?: Query): string {
  const base = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
  const url = new URL(`${API_BASE_URL}${path}`, base);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
    }
  }
  return url.toString();
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Query;
  raw?: boolean;
  auth?: boolean;
  /** Automatic polling: the server does not count it as user activity (idle timeout). */
  background?: boolean;
}

export async function request<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, query, raw = false, auth = true, background = false } = opts;

  const send = async (): Promise<Response> => {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (body !== undefined && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
    if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`;
    if (background) headers['X-Background-Request'] = '1';
    return fetch(buildUrl(path, query), {
      method,
      headers,
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  };

  // 503 means the API could not reach the database (e.g. Neon waking from
  // auto-suspend). Nothing was written, and money writes carry idempotency
  // keys, so a short retry is safe.
  const sendWithWake = async (): Promise<Response> => {
    let r = await send();
    for (let attempt = 1; r.status === 503 && attempt <= 3; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 800 * attempt));
      r = await send();
    }
    return r;
  };

  let res: Response;
  try {
    res = await sendWithWake();
    if (res.status === 401 && auth) {
      if (await refreshSession()) {
        res = await sendWithWake();
      } else {
        tokens.clear();
        sessionListeners.forEach((l) => l());
      }
    }
  } catch {
    throw new ApiError(0, messageFrom(null, 0));
  }

  if (!res.ok) {
    let parsed: unknown = null;
    try {
      parsed = await res.json();
    } catch {
      /* non-JSON */
    }
    throw new ApiError(res.status, messageFrom(parsed, res.status), parsed);
  }
  if (raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, opts?: { background?: boolean }) => request<T>(path, { query, ...opts }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PATCH', body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body }),
  del: <T>(path: string, body?: unknown, query?: Query) => request<T>(path, { method: 'DELETE', body, query }),
};

/** Downloads an authenticated file (report export, backup). */
export async function download(path: string, query: Query, fallbackName: string): Promise<void> {
  const res = await request<Response>(path, { query, raw: true });
  const blob = await res.blob();
  const disposition = res.headers.get('Content-Disposition') ?? '';
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = match?.[1] ?? fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

/**
 * Multipart upload with progress (fetch has no upload progress). Retries once
 * after refreshing an expired session, like `request`.
 */
export function upload<T>(path: string, file: File, onProgress?: (fraction: number) => void): Promise<T> {
  const send = (): Promise<{ status: number; body: unknown }> =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', buildUrl(path));
      xhr.setRequestHeader('Accept', 'application/json');
      if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
      xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
      xhr.onload = () => {
        let body: unknown = null;
        try { body = JSON.parse(xhr.responseText); } catch { /* non-JSON */ }
        resolve({ status: xhr.status, body });
      };
      xhr.onerror = () => reject(new ApiError(0, messageFrom(null, 0)));
      const form = new FormData();
      form.append('file', file);
      xhr.send(form);
    });
  return (async () => {
    let r = await send();
    if (r.status === 401 && (await refreshSession())) r = await send();
    if (r.status === 401) { tokens.clear(); sessionListeners.forEach((l) => l()); }
    if (r.status < 200 || r.status >= 300) throw new ApiError(r.status, messageFrom(r.body, r.status), r.body);
    return r.body as T;
  })();
}
