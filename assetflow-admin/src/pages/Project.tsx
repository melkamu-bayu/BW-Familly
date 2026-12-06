import { useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, newIdempotencyKey } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAccounts, useAction } from '../lib/hooks';
import { date, humanize, money, pct, today, validateAmount } from '../lib/format';
import type { ProjectDashboard, ProjectTxn } from '../lib/types';
import { Badge, ConfirmDialog, DataTable, ErrorState, Field, FormError, Loading, Modal, PageHeader, Stat } from '../components/ui';

const STATUSES = ['planning', 'active', 'suspended', 'completed', 'closed'];
const CATEGORIES = ['equipment', 'fuel', 'labor', 'transportation', 'materials', 'licensing', 'security', 'gold_sale', 'other'];

export default function Project() {
  const { can } = useAuth();
  const dash = useQuery({ queryKey: ['project', 'dash'], queryFn: () => api.get<ProjectDashboard>('/projects/gold-mining/dashboard') });
  const txns = useQuery({ queryKey: ['project', 'txns'], queryFn: () => api.get<ProjectTxn[]>('/projects/gold-mining/transactions') });
  const [adding, setAdding] = useState(false);
  const [nextStatus, setNextStatus] = useState<string | null>(null);
  const setStatus = useAction((status: string) => api.patch('/projects/gold-mining/status', { status }), { success: 'Project status updated', invalidate: [['project']] });
  const d = dash.data;

  if (dash.isError) return <div className="card"><ErrorState error={dash.error} onRetry={() => dash.refetch()} /></div>;

  return (
    <>
      <PageHeader
        title={d ? `Gold-Mining Project · ${d.name}` : 'Gold-Mining Project'}
        subtitle="Investment, operating costs, revenue and return on investment."
        actions={
          <>
            {can('projects', 'update') && d && (
              <select className="input" style={{ width: 170 }} aria-label="Project status" value={d.status} onChange={(e) => setNextStatus(e.target.value)}>
                {STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
              </select>
            )}
            {can('projects', 'create') && <button className="btn btn-primary" onClick={() => setAdding(true)}>+ Add entry</button>}
          </>
        }
      />
      {!d ? <div className="card"><Loading /></div> : (
        <div className="grid grid-4" style={{ marginBottom: 16 }}>
          <Stat label="Total investment" value={money(d.total_investment)} sub={<>Status <Badge value={d.status} /></>} />
          <Stat label="Expenses" value={money(d.total_expenses)} />
          <Stat label="Revenue" value={money(d.total_revenue)} />
          <Stat label="Net profit / ROI" value={money(d.net_profit)} tone={d.net_profit >= 0 ? 'pos' : 'neg'} sub={`ROI ${pct(d.roi)}`} />
        </div>
      )}
      <div className="card">
        <div className="card-header"><h2>Entries</h2></div>
        {txns.isLoading ? <Loading /> : (
          <DataTable rows={txns.data ?? []} empty="No project entries yet" columns={[
            { key: 'd', header: 'Date', render: (t) => date(t.txn_date), sortValue: (t) => t.txn_date },
            { key: 't', header: 'Type', render: (t) => <Badge value={t.txn_type} tone={t.txn_type === 'revenue' ? 'green' : t.txn_type === 'expense' ? 'red' : 'blue'} />, sortValue: (t) => t.txn_type },
            { key: 'c', header: 'Category', render: (t) => humanize(t.category) },
            { key: 'a', header: 'Amount', numeric: true, render: (t) => money(t.amount), sortValue: (t) => Number(t.amount) },
          ]} />
        )}
      </div>
      {adding && <EntryForm onClose={() => setAdding(false)} />}
      {nextStatus && (
        <ConfirmDialog
          title="Change project status?"
          message={<>Set the project status to <strong>{humanize(nextStatus)}</strong>? The change is recorded in the audit trail.</>}
          busy={setStatus.isPending}
          onCancel={() => setNextStatus(null)}
          onConfirm={() => setStatus.mutate(nextStatus, { onSettled: () => setNextStatus(null) })}
        />
      )}
    </>
  );
}

function EntryForm({ onClose }: { onClose: () => void }) {
  const accounts = useAccounts();
  const [f, setF] = useState({ txn_type: 'expense', category: 'fuel', amount: '', txn_date: today(), account_id: '' });
  const [err, setErr] = useState<string | null>(null);
  const [key] = useState(newIdempotencyKey);
  const save = useAction((body: Record<string, unknown>) => api.post('/projects/gold-mining/transactions', body), { success: 'Entry recorded', invalidate: [['project'], ['txns']] });
  function submit(e: FormEvent) {
    e.preventDefault();
    const a = validateAmount(f.amount);
    if (a) return setErr(a);
    if (f.txn_type !== 'investment' && !f.account_id) return setErr('Choose the account the money moved through, so balances and P&L stay correct');
    setErr(null);
    save.mutate({ txn_type: f.txn_type, category: f.category, amount: Number(f.amount), txn_date: f.txn_date, account_id: f.account_id || null, idempotency_key: key }, { onSuccess: onClose });
  }
  return (
    <Modal title="Add project entry" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="proj-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="proj-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Type">{(id) => <select id={id} className="input" value={f.txn_type} onChange={(e) => setF({ ...f, txn_type: e.target.value })}><option value="investment">Investment</option><option value="expense">Expense</option><option value="revenue">Revenue</option></select>}</Field>
        <Field label="Category">{(id) => <select id={id} className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{CATEGORIES.map((c) => <option key={c} value={c}>{humanize(c)}</option>)}</select>}</Field>
        <Field label="Amount (ETB)">{(id) => <input id={id} className="input" inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />}</Field>
        <Field label="Date">{(id) => <input id={id} type="date" className="input" max={today()} value={f.txn_date} onChange={(e) => setF({ ...f, txn_date: e.target.value })} />}</Field>
        <Field label="Account" full hint={f.txn_type === 'investment' ? 'Optional for investments' : 'Required: posts to the shared ledger'}>
          {(id) => <select id={id} className="input" value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}><option value="">—</option>{accounts.data?.filter((a) => a.status === 'active').map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}
        </Field>
      </form>
    </Modal>
  );
}
