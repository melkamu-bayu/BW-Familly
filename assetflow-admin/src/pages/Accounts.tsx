import { useMemo, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, newIdempotencyKey } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAccounts, useAction } from '../lib/hooks';
import { date, humanize, money, today, validateAmount } from '../lib/format';
import type { Account, Transfer } from '../lib/types';
import { Badge, DataTable, ErrorState, Field, FormError, Loading, Modal, PageHeader, Stat } from '../components/ui';

export default function Accounts() {
  const { can } = useAuth();
  const accounts = useAccounts();
  const transfers = useQuery({ queryKey: ['transfers'], queryFn: () => api.get<Transfer[]>('/accounts/transfers/history', { per_page: 100 }) });
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Account | null>(null);
  const [transferring, setTransferring] = useState(false);
  const names = useMemo(() => new Map(accounts.data?.map((a) => [a.id, a.name])), [accounts.data]);
  const total = (accounts.data ?? []).filter((a) => a.currency === 'ETB').reduce((s, a) => s + Number(a.current_balance), 0);

  return (
    <>
      <PageHeader
        title="Accounts"
        subtitle="Cash, bank and mobile-money balances. Balances are recomputed by the server from every transaction."
        actions={
          <>
            {can('accounts', 'update') && <button className="btn" onClick={() => setTransferring(true)} disabled={(accounts.data?.length ?? 0) < 2}>Transfer</button>}
            {can('accounts', 'create') && <button className="btn btn-primary" onClick={() => setCreating(true)}>+ New account</button>}
          </>
        }
      />
      <div className="grid grid-3" style={{ marginBottom: 16 }}>
        <Stat label="Total (ETB accounts)" value={money(total)} />
        <Stat label="Active accounts" value={(accounts.data ?? []).filter((a) => a.status === 'active').length} />
        <Stat label="Transfers recorded" value={transfers.data?.length ?? '—'} sub="Most recent 100" />
      </div>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-header"><h2>Accounts</h2></div>
        {accounts.isLoading ? <Loading /> : accounts.isError ? <ErrorState error={accounts.error} /> : (
          <DataTable
            rows={accounts.data ?? []}
            onRowClick={can('accounts', 'update') ? setEditing : undefined}
            columns={[
              { key: 'name', header: 'Name', render: (a) => <strong>{a.name}</strong>, sortValue: (a) => a.name },
              { key: 'type', header: 'Type', render: (a) => humanize(a.account_type), sortValue: (a) => a.account_type },
              { key: 'number', header: 'Number', render: (a) => a.account_number ?? '—' },
              { key: 'status', header: 'Status', render: (a) => <Badge value={a.status} /> },
              { key: 'opening', header: 'Opening', numeric: true, render: (a) => money(a.opening_balance, a.currency) },
              { key: 'balance', header: 'Current balance', numeric: true, render: (a) => <strong>{money(a.current_balance, a.currency)}</strong>, sortValue: (a) => Number(a.current_balance) },
            ]}
          />
        )}
      </div>
      <div className="card">
        <div className="card-header"><h2>Transfer history</h2></div>
        {transfers.isLoading ? <Loading /> : (
          <DataTable
            rows={transfers.data ?? []}
            empty="No transfers yet"
            columns={[
              { key: 'date', header: 'Date', render: (t) => date(t.transfer_date), sortValue: (t) => t.transfer_date },
              { key: 'from', header: 'From', render: (t) => names.get(t.from_account_id) ?? '—' },
              { key: 'to', header: 'To', render: (t) => names.get(t.to_account_id) ?? '—' },
              { key: 'amount', header: 'Amount', numeric: true, render: (t) => money(t.amount), sortValue: (t) => Number(t.amount) },
            ]}
          />
        )}
      </div>
      {creating && <AccountForm onClose={() => setCreating(false)} />}
      {editing && <AccountForm account={editing} onClose={() => setEditing(null)} />}
      {transferring && <TransferForm accounts={accounts.data ?? []} onClose={() => setTransferring(false)} />}
    </>
  );
}

function AccountForm({ account, onClose }: { account?: Account; onClose: () => void }) {
  const [form, setForm] = useState({
    name: account?.name ?? '',
    account_type: account?.account_type ?? 'bank',
    account_number: account?.account_number ?? '',
    opening_balance: account ? String(Number(account.opening_balance ?? 0)) : '0',
    currency: account?.currency ?? 'ETB',
    status: account?.status ?? 'active',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useAction(
    (body: Record<string, unknown>) => (account ? api.patch(`/accounts/${account.id}`, body) : api.post('/accounts', body)),
    { success: account ? 'Account updated' : 'Account created', invalidate: [['accounts']] },
  );
  const set = (k: keyof typeof form, v: string) => setForm((f) => ({ ...f, [k]: v }));

  function submit(e: FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!form.name.trim()) errs.name = 'Name is required';
    const ob = validateAmount(form.opening_balance || '0', { allowZero: true });
    if (ob) errs.opening_balance = ob;
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body: Record<string, unknown> = account
      ? { name: form.name.trim(), account_number: form.account_number || null, opening_balance: form.opening_balance, status: form.status }
      : { name: form.name.trim(), account_type: form.account_type, account_number: form.account_number || null, opening_balance: form.opening_balance, currency: form.currency };
    save.mutate(body, { onSuccess: onClose });
  }

  return (
    <Modal
      title={account ? `Edit ${account.name}` : 'New account'}
      onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="acct-form" disabled={save.isPending}>Save</button></>}
    >
      <FormError error={errorText(save.error)} />
      <form id="acct-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Name" error={errors.name}>{(id) => <input id={id} className="input" maxLength={100} value={form.name} onChange={(e) => set('name', e.target.value)} />}</Field>
        {!account && (
          <Field label="Type">
            {(id) => (
              <select id={id} className="input" value={form.account_type} onChange={(e) => set('account_type', e.target.value)}>
                {['cash', 'bank', 'mobile_money', 'other'].map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
              </select>
            )}
          </Field>
        )}
        <Field label="Account number" hint="Optional">{(id) => <input id={id} className="input" maxLength={60} value={form.account_number} onChange={(e) => set('account_number', e.target.value)} />}</Field>
        <Field label="Opening balance" error={errors.opening_balance} hint={account ? 'Changing it recalculates the current balance' : undefined}>
          {(id) => <input id={id} className="input" inputMode="decimal" value={form.opening_balance} onChange={(e) => set('opening_balance', e.target.value)} />}
        </Field>
        {!account && (
          <Field label="Currency">{(id) => <select id={id} className="input" value={form.currency} onChange={(e) => set('currency', e.target.value)}><option>ETB</option><option>USD</option><option>EUR</option></select>}</Field>
        )}
        {account && (
          <Field label="Status">{(id) => <select id={id} className="input" value={form.status} onChange={(e) => set('status', e.target.value)}><option value="active">Active</option><option value="inactive">Inactive</option></select>}</Field>
        )}
      </form>
    </Modal>
  );
}

function TransferForm({ accounts, onClose }: { accounts: Account[]; onClose: () => void }) {
  const active = accounts.filter((a) => a.status === 'active');
  const [form, setForm] = useState({ from: active[0]?.id ?? '', to: active[1]?.id ?? '', amount: '', transfer_date: today() });
  const [error, setError] = useState<string | null>(null);
  const [key] = useState(newIdempotencyKey);
  const save = useAction((body: Record<string, unknown>) => api.post('/accounts/transfer', body), { success: 'Transfer recorded', invalidate: [['transfers']] });
  const from = active.find((a) => a.id === form.from);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (form.from === form.to) return setError('Choose two different accounts.');
    const amountErr = validateAmount(form.amount);
    if (amountErr) return setError(amountErr);
    setError(null);
    save.mutate(
      { from_account_id: form.from, to_account_id: form.to, amount: form.amount.replace(/,/g, ''), transfer_date: form.transfer_date, idempotency_key: key },
      { onSuccess: onClose },
    );
  }

  return (
    <Modal
      title="Transfer between accounts"
      onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="xfer-form" disabled={save.isPending}>Transfer</button></>}
    >
      <FormError error={error ?? errorText(save.error)} />
      <form id="xfer-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="From">{(id) => <select id={id} className="input" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })}>{active.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}</Field>
        <Field label="To">{(id) => <select id={id} className="input" value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })}>{active.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}</Field>
        <Field label="Amount" hint={from ? `Available: ${money(from.current_balance, from.currency)}` : undefined}>
          {(id) => <input id={id} className="input" inputMode="decimal" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />}
        </Field>
        <Field label="Date">{(id) => <input id={id} className="input" type="date" max={today()} value={form.transfer_date} onChange={(e) => setForm({ ...form, transfer_date: e.target.value })} />}</Field>
      </form>
    </Modal>
  );
}
