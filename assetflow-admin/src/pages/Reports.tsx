import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, download } from '../lib/api';
import { errorText } from '../lib/hooks';
import { daysAgo, money, today } from '../lib/format';
import type { PLLine, PLReport } from '../lib/types';
import { DataTable, ErrorState, Field, Loading, PageHeader, Stat, Tabs, useToast } from '../components/ui';

type Tab = 'pl' | 'assets' | 'cash' | 'receivables' | 'payables';
interface CashFlow { points: { period_label: string; inflow: number; outflow: number; net: number }[]; total_inflow: number; total_outflow: number; net_cash_flow: number }
interface Recv { customer_id?: string; customer_name: string; outstanding_balance?: number; amount?: number; [k: string]: unknown }
interface Pay { supplier_id?: string; supplier_name: string; outstanding_payable?: number; amount?: number; [k: string]: unknown }

const plColumns = [
  { key: 'l', header: 'Line', render: (r: PLLine) => r.label, sortValue: (r: PLLine) => r.label },
  { key: 'r', header: 'Revenue', numeric: true, render: (r: PLLine) => money(r.revenue), sortValue: (r: PLLine) => r.revenue },
  { key: 'e', header: 'Expenses', numeric: true, render: (r: PLLine) => money(r.expenses), sortValue: (r: PLLine) => r.expenses },
  { key: 'p', header: 'Profit', numeric: true, render: (r: PLLine) => <span className={r.profit < 0 ? 'neg' : undefined}>{money(r.profit)}</span>, sortValue: (r: PLLine) => r.profit },
];

export default function Reports() {
  const toast = useToast();
  const [tab, setTab] = useState<Tab>('pl');
  const [range, setRange] = useState({ date_from: daysAgo(30), date_to: today(), group_by: 'week' });
  const valid = !range.date_from || !range.date_to || range.date_from <= range.date_to;
  const q = { date_from: range.date_from, date_to: range.date_to };

  const pl = useQuery({ queryKey: ['reports', 'pl', q], queryFn: () => api.get<PLReport>('/reports/profit-loss', q), enabled: valid && tab === 'pl' });
  const byAsset = useQuery({ queryKey: ['reports', 'asset', q], queryFn: () => api.get<PLLine[]>('/reports/profit-loss/by-asset', q), enabled: valid && tab === 'assets' });
  const cash = useQuery({ queryKey: ['reports', 'cash', range], queryFn: () => api.get<CashFlow>('/reports/cash-flow', range), enabled: valid && tab === 'cash' && !!range.date_from && !!range.date_to });
  const recv = useQuery({ queryKey: ['reports', 'recv'], queryFn: () => api.get<Recv[]>('/reports/receivables'), enabled: tab === 'receivables' });
  const pay = useQuery({ queryKey: ['reports', 'pay'], queryFn: () => api.get<Pay[]>('/reports/payables'), enabled: tab === 'payables' });

  async function exportPL(format: 'csv' | 'xlsx' | 'pdf') {
    try {
      await download('/reports/export', { report: 'profit-loss', format, ...q }, `profit-loss.${format}`);
    } catch (e) {
      toast(errorText(e) ?? 'Export failed', 'error');
    }
  }

  return (
    <>
      <PageHeader
        title="Reports"
        subtitle="Figures are computed by the server from the live ledger."
        actions={<><button className="btn" onClick={() => exportPL('csv')}>P&amp;L CSV</button><button className="btn" onClick={() => exportPL('xlsx')}>Excel</button><button className="btn btn-primary" onClick={() => exportPL('pdf')}>PDF</button></>}
      />
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="filters" style={{ borderBottom: 0 }}>
          <Field label="From">{(id) => <input id={id} type="date" className="input" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} />}</Field>
          <Field label="To">{(id) => <input id={id} type="date" className="input" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} />}</Field>
          <Field label="Group by">{(id) => <select id={id} className="input" value={range.group_by} onChange={(e) => setRange({ ...range, group_by: e.target.value })}><option value="day">Day</option><option value="week">Week</option><option value="month">Month</option></select>}</Field>
          {!valid && <div className="alert error">“From” must be before “To”.</div>}
        </div>
      </div>
      <Tabs tabs={[{ id: 'pl', label: 'Profit & loss' }, { id: 'assets', label: 'By asset' }, { id: 'cash', label: 'Cash flow' }, { id: 'receivables', label: 'Receivables' }, { id: 'payables', label: 'Payables' }]} value={tab} onChange={setTab} />

      {tab === 'pl' && (pl.isLoading ? <div className="card"><Loading /></div> : pl.isError ? <div className="card"><ErrorState error={pl.error} /></div> : pl.data && (
        <>
          <div className="grid grid-3" style={{ marginBottom: 16 }}>
            <Stat label="Revenue" value={money(pl.data.consolidated.revenue)} />
            <Stat label="Expenses" value={money(pl.data.consolidated.expenses)} />
            <Stat label="Profit" value={money(pl.data.consolidated.profit)} tone={pl.data.consolidated.profit >= 0 ? 'pos' : 'neg'} />
          </div>
          <div className="card"><DataTable rows={pl.data.by_category} rowKey={(r) => r.label} columns={plColumns} /></div>
        </>
      ))}
      {tab === 'assets' && <div className="card">{byAsset.isLoading ? <Loading /> : <DataTable rows={byAsset.data ?? []} rowKey={(r, i) => `${r.label}-${i}`} columns={plColumns} />}</div>}
      {tab === 'cash' && (cash.isLoading ? <div className="card"><Loading /></div> : cash.data && (
        <>
          <div className="grid grid-3" style={{ marginBottom: 16 }}>
            <Stat label="Inflow" value={money(cash.data.total_inflow)} />
            <Stat label="Outflow" value={money(cash.data.total_outflow)} />
            <Stat label="Net cash flow" value={money(cash.data.net_cash_flow)} tone={cash.data.net_cash_flow >= 0 ? 'pos' : 'neg'} />
          </div>
          <div className="card"><div className="card-body chart">
            <ResponsiveContainer>
              <BarChart data={cash.data.points}>
                <CartesianGrid stroke="#eef1f6" vertical={false} />
                <XAxis dataKey="period_label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} width={60} />
                <Tooltip formatter={(v: number) => money(v)} />
                <Legend />
                <Bar dataKey="inflow" name="Inflow" fill="#12805c" radius={[4, 4, 0, 0]} />
                <Bar dataKey="outflow" name="Outflow" fill="#c4302b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div></div>
        </>
      ))}
      {tab === 'receivables' && <div className="card">{recv.isLoading ? <Loading /> : recv.isError ? <ErrorState error={recv.error} /> : (
        <DataTable rows={recv.data ?? []} rowKey={(r, i) => `${r.customer_name}-${i}`} empty="Nobody owes money" columns={[
          { key: 'n', header: 'Customer', render: (r) => r.customer_name },
          { key: 'a', header: 'Outstanding', numeric: true, render: (r) => money((r.outstanding_balance ?? r.amount) as number) },
        ]} />
      )}</div>}
      {tab === 'payables' && <div className="card">{pay.isLoading ? <Loading /> : pay.isError ? <ErrorState error={pay.error} /> : (
        <DataTable rows={pay.data ?? []} rowKey={(r, i) => `${r.supplier_name}-${i}`} empty="Nothing owed to suppliers" columns={[
          { key: 'n', header: 'Supplier', render: (r) => r.supplier_name },
          { key: 'a', header: 'Outstanding', numeric: true, render: (r) => money((r.outstanding_payable ?? r.amount) as number) },
        ]} />
      )}</div>}
    </>
  );
}
