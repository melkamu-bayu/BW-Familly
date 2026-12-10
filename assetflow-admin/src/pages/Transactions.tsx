import { useMemo, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api, download, newIdempotencyKey } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAccounts, useAction, useBusinessUnits } from '../lib/hooks';
import { date, humanize, money, today, validateAmount } from '../lib/format';
import type { Txn } from '../lib/types';
import { Badge, ConfirmDialog, Empty, ErrorState, Field, FormError, Loading, Modal, PageHeader, Pager, Tabs, useToast } from '../components/ui';

type Kind = 'revenue' | 'expense';
const PER_PAGE = 50;

const REVENUE_CATEGORIES = ['trip_income', 'rental_income', 'monthly_rent', 'product_sales', 'gold_sales', 'service_income', 'other'];
const EXPENSE_CATEGORIES = ['fuel', 'maintenance', 'salary', 'spare_parts', 'insurance', 'tax', 'utilities', 'rent', 'transport', 'other'];

export default function Transactions() {
  const { can } = useAuth();
  const toast = useToast();
  const [kind, setKind] = useState<Kind>('revenue');
  const [filters, setFilters] = useState({ business_unit_id: '', category: '', date_from: '', date_to: '' });
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Txn | null>(null);
  const units = useBusinessUnits();
  const accounts = useAccounts();

  const path = kind === 'revenue' ? '/revenue' : '/expenses';
  const list = useQuery({
    queryKey: ['txns', kind, filters, page],
    queryFn: () => api.get<Txn[]>(path, { ...filters, page, per_page: PER_PAGE }),
  });

  const unitName = useMemo(() => new Map(units.data?.map((u) => [u.id, u.name])), [units.data]);
  const accountName = useMemo(() => new Map(accounts.data?.map((a) => [a.id, a.name])), [accounts.data]);

  const remove = useAction((id: string) => api.del(`${path}/${id}`), {
    success: `${kind === 'revenue' ? 'Revenue' : 'Expense'} deleted`,
    invalidate: [['txns']],
  });

  const setFilter = (k: keyof typeof filters, v: string) => {
    setFilters((f) => ({ ...f, [k]: v }));
    setPage(1);
  };

  async function exportAs(format: 'csv' | 'xlsx' | 'pdf') {
    try {
      await download('/reports/export', { report: kind, format, date_from: filters.date_from, date_to: filters.date_to }, `${kind}.${format}`);
    } catch (e) {
      toast(errorText(e) ?? 'Export failed', 'error');
    }
  }

  const canCreate = can(kind, 'create');
  const canDelete = can(kind, 'delete');
  const rows = list.data ?? [];
  const total = rows.reduce((sum, r) => sum + Number(r.amount), 0);

  return (
    <>
      <PageHeader
        title="Revenue & Expenses"
        subtitle="Every financial entry, from the mobile app, shop, rentals and business ventures."
        actions={
          <>
            {can('imports', 'create') && <Link className="btn" to="/imports">Import from Excel</Link>}
            {can('reports', 'read') && (
              <>
                <button className="btn" onClick={() => exportAs('csv')}>Export CSV</button>
                <button className="btn" onClick={() => exportAs('xlsx')}>Excel</button>
                <button className="btn" onClick={() => exportAs('pdf')}>PDF</button>
              </>
            )}
            {canCreate && <button className="btn btn-primary" onClick={() => setCreating(true)}>+ New {kind}</button>}
          </>
        }
      />
      <Tabs
        tabs={[{ id: 'revenue', label: 'Revenue' }, { id: 'expense', label: 'Expenses' }]}
        value={kind}
        onChange={(k) => { setKind(k); setPage(1); setFilters((f) => ({ ...f, category: '' })); }}
      />
      <div className="card">
        <div className="filters">
          <Field label="Business unit">
            {(id) => (
              <select id={id} className="input" value={filters.business_unit_id} onChange={(e) => setFilter('business_unit_id', e.target.value)}>
                <option value="">All units</option>
                {units.data?.map((u) => <option key={u.id} value={u.id}>{u.name} · {u.category_name}</option>)}
              </select>
            )}
          </Field>
          <Field label="Category">
            {(id) => (
              <select id={id} className="input" value={filters.category} onChange={(e) => setFilter('category', e.target.value)}>
                <option value="">All categories</option>
                {(kind === 'revenue' ? REVENUE_CATEGORIES : EXPENSE_CATEGORIES.concat('inventory_purchase', 'project_expense')).map((c) => (
                  <option key={c} value={c}>{humanize(c)}</option>
                ))}
              </select>
            )}
          </Field>
          <Field label="From">{(id) => <input id={id} type="date" className="input" value={filters.date_from} onChange={(e) => setFilter('date_from', e.target.value)} />}</Field>
          <Field label="To">{(id) => <input id={id} type="date" className="input" value={filters.date_to} onChange={(e) => setFilter('date_to', e.target.value)} />}</Field>
          <div className="spacer" style={{ flex: 1 }} />
          <div className="muted">Page total: <strong>{money(total)}</strong></div>
        </div>
        {list.isLoading ? <Loading /> : list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : rows.length === 0 ? (
          <Empty title={`No ${kind === 'revenue' ? 'revenue' : 'expenses'} match these filters`} />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Code</th><th>Date</th><th>Business unit</th><th>Category</th><th>Account</th><th>Status</th><th className="num">Amount</th>{canDelete && <th />}</tr>
              </thead>
              <tbody>
                {rows.map((t) => (
                  <tr key={t.id}>
                    <td className="code">{t.transaction_code}</td>
                    <td>{date(t.txn_date)}</td>
                    <td>{unitName.get(t.business_unit_id) ?? '—'}</td>
                    <td>{humanize(t.category)}{t.description ? <div className="muted" style={{ fontSize: 12 }}>{t.description}</div> : null}</td>
                    <td>{accountName.get(t.account_id) ?? '—'}</td>
                    <td><Badge value={t.payment_status} /></td>
                    <td className="num">{money(t.amount, t.currency)}</td>
                    {canDelete && (
                      <td className="row-actions"><button className="btn btn-sm" onClick={() => setDeleting(t)}>Delete</button></td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager page={page} hasNext={rows.length === PER_PAGE} onPage={setPage} />
      </div>

      {creating && <TxnForm kind={kind} onClose={() => setCreating(false)} />}
      {deleting && (
        <ConfirmDialog
          title={`Delete ${deleting.transaction_code}?`}
          message={<>This removes {money(deleting.amount, deleting.currency)} from reports and recalculates the account balance. The entry is kept in the audit trail (soft delete).</>}
          confirmLabel="Delete"
          danger
          busy={remove.isPending}
          onCancel={() => setDeleting(null)}
          onConfirm={() => remove.mutate(deleting.id, { onSuccess: () => setDeleting(null), onError: (e) => toast(errorText(e) ?? 'Failed', 'error') })}
        />
      )}
    </>
  );
}

function TxnForm({ kind, onClose }: { kind: Kind; onClose: () => void }) {
  const units = useBusinessUnits();
  const accounts = useAccounts();
  const [form, setForm] = useState({
    business_unit_id: '', account_id: '', category: '', description: '', amount: '', txn_date: today(),
    reference: '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [key] = useState(newIdempotencyKey);
  const save = useAction(
    (body: Record<string, unknown>) => api.post(kind === 'revenue' ? '/revenue' : '/expenses', body),
    { success: `${kind === 'revenue' ? 'Revenue' : 'Expense'} recorded`, invalidate: [['txns']] },
  );

  const set = (k: keyof typeof form, v: string) => setForm((f) => ({ ...f, [k]: v }));

  function submit(e: FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!form.business_unit_id) errs.business_unit_id = 'Choose a business unit';
    if (!form.account_id) errs.account_id = 'Choose an account';
    if (!form.category) errs.category = 'Choose a category';
    const amountErr = validateAmount(form.amount);
    if (amountErr) errs.amount = amountErr;
    if (!form.txn_date) errs.txn_date = 'Choose a date';
    if (form.txn_date > today()) errs.txn_date = 'Date cannot be in the future';
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body: Record<string, unknown> = {
      business_unit_id: form.business_unit_id,
      account_id: form.account_id,
      category: form.category,
      description: form.description.trim() || null,
      amount: form.amount.replace(/,/g, ''),
      txn_date: form.txn_date,
      // Entries recorded here are settled cash movements: the API adds every
      // revenue/expense to its account balance regardless of payment_status.
      payment_status: kind === 'revenue' ? 'received' : 'paid',
      idempotency_key: key,
    };
    if (form.reference.trim()) body[kind === 'revenue' ? 'reference_number' : 'invoice_number'] = form.reference.trim();
    save.mutate(body, { onSuccess: onClose });
  }

  const categories = kind === 'revenue' ? REVENUE_CATEGORIES : EXPENSE_CATEGORIES;
  return (
    <Modal
      title={kind === 'revenue' ? 'Record revenue' : 'Record expense'}
      onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" form="txn-form" type="submit" disabled={save.isPending}>
            {save.isPending ? <span className="spinner" /> : 'Save'}
          </button>
        </>
      }
    >
      <FormError error={errorText(save.error)} />
      <form id="txn-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Business unit" error={errors.business_unit_id}>
          {(id) => (
            <select id={id} className="input" value={form.business_unit_id} onChange={(e) => set('business_unit_id', e.target.value)}>
              <option value="">Select…</option>
              {units.data?.map((u) => <option key={u.id} value={u.id}>{u.name} · {u.category_name}</option>)}
            </select>
          )}
        </Field>
        <Field label={kind === 'revenue' ? 'Deposit to account' : 'Paid from account'} error={errors.account_id}>
          {(id) => (
            <select id={id} className="input" value={form.account_id} onChange={(e) => set('account_id', e.target.value)}>
              <option value="">Select…</option>
              {accounts.data?.filter((a) => a.status === 'active').map((a) => <option key={a.id} value={a.id}>{a.name} ({money(a.current_balance, a.currency)})</option>)}
            </select>
          )}
        </Field>
        <Field label="Category" error={errors.category}>
          {(id) => (
            <select id={id} className="input" value={form.category} onChange={(e) => set('category', e.target.value)}>
              <option value="">Select…</option>
              {categories.map((c) => <option key={c} value={c}>{humanize(c)}</option>)}
            </select>
          )}
        </Field>
        <Field label="Amount (ETB)" error={errors.amount}>
          {(id) => <input id={id} className="input" inputMode="decimal" value={form.amount} onChange={(e) => set('amount', e.target.value)} placeholder="0.00" />}
        </Field>
        <Field label="Date" error={errors.txn_date}>
          {(id) => <input id={id} className="input" type="date" max={today()} value={form.txn_date} onChange={(e) => set('txn_date', e.target.value)} />}
        </Field>
        <Field label={kind === 'revenue' ? 'Reference number' : 'Invoice number'} hint="Optional">
          {(id) => <input id={id} className="input" maxLength={60} value={form.reference} onChange={(e) => set('reference', e.target.value)} />}
        </Field>
        <Field label="Description" full hint="Optional">
          {(id) => <textarea id={id} className="input" value={form.description} onChange={(e) => set('description', e.target.value)} />}
        </Field>
      </form>
    </Modal>
  );
}
