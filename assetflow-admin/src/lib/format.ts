const nf = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf0 = new Intl.NumberFormat('en-US', { maximumFractionDigits: 3 });

export function money(value: number | string | null | undefined, currency = 'ETB'): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(n)) return '—';
  return `${currency} ${nf.format(n)}`;
}

export function num(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'string' ? Number(value) : value;
  return Number.isFinite(n) ? nf0.format(n) : '—';
}

export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return `${value.toFixed(1)}%`;
}

export function date(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function today(): string {
  const d = new Date();
  const tz = d.getTimezoneOffset() * 60000;
  return new Date(d.getTime() - tz).toISOString().slice(0, 10);
}

export function daysAgo(days: number): string {
  const d = new Date(Date.now() - days * 86400000);
  const tz = d.getTimezoneOffset() * 60000;
  return new Date(d.getTime() - tz).toISOString().slice(0, 10);
}

export function humanize(value: string | null | undefined): string {
  if (!value) return '—';
  return value.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Validates a positive money amount with at most two decimals. Mirrors the API (NUMERIC(16,2), > 0). */
export function validateAmount(raw: string, { allowZero = false } = {}): string | null {
  const v = raw.trim().replace(/,/g, '');
  if (!v) return 'Enter an amount';
  if (!/^\d+(\.\d{1,2})?$/.test(v)) return 'Use a number with up to 2 decimals';
  const n = Number(v);
  if (!allowZero && n <= 0) return 'Must be greater than zero';
  if (n >= 1e14) return 'Amount is too large';
  return null;
}

export function validatePassword(p: string, min = 10): string | null {
  if (p.length < min) return `Use at least ${min} characters`;
  if (p.length > 128) return 'Use at most 128 characters';
  if (p.trim() !== p) return 'Must not start or end with a space';
  if (new Set(p).size < 4) return 'Too repetitive';
  return null;
}

export function statusTone(status: string | null | undefined): 'green' | 'red' | 'amber' | 'blue' | '' {
  const s = (status ?? '').toLowerCase();
  if (['active', 'paid', 'received', 'occupied', 'completed', 'applied'].includes(s)) return 'green';
  if (['inactive', 'outstanding', 'suspended', 'closed', 'disposed', 'locked'].includes(s)) return 'red';
  if (['partial', 'pending', 'maintenance', 'planning', 'vacant'].includes(s)) return 'amber';
  if (['advance'].includes(s)) return 'blue';
  return '';
}
