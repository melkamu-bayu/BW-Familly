import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../lib/api';
import { daysAgo, money, num, pct, today } from '../lib/format';
import type { Insight, Product, Summary } from '../lib/types';
import { Empty, ErrorState, Loading, PageHeader, Stat } from '../components/ui';
import { useAuth } from '../lib/auth';

interface Perf { category: string; code: string; revenue: number; expense: number; profit: number; percentage_contribution: number }
interface Trend { metric_group_by: string; points: { period_label: string; revenue: number; expense: number; profit: number }[] }

const compact = (v: number) => new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(v);

export default function Dashboard() {
  const { can } = useAuth();
  const summary = useQuery({ queryKey: ['dashboard', 'summary'], queryFn: () => api.get<Summary>('/dashboard/summary') });
  const perf = useQuery({ queryKey: ['dashboard', 'performance'], queryFn: () => api.get<Perf[]>('/dashboard/business-performance') });
  const trend = useQuery({
    queryKey: ['analytics', 'trend', 'week'],
    queryFn: () => api.get<Trend>('/analytics/trends', { date_from: daysAgo(84), date_to: today(), group_by: 'week' }),
  });
  const insights = useQuery({ queryKey: ['analytics', 'insights'], queryFn: () => api.get<Insight[]>('/analytics/insights') });
  const lowStock = useQuery({
    queryKey: ['shop', 'products', 'low'],
    queryFn: () => api.get<Product[]>('/shop/products', { low_stock_only: true }),
    enabled: can('shop', 'read'),
  });

  const s = summary.data;
  const cur = s?.currency ?? 'ETB';

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Consolidated performance across every business unit." />

      {summary.isLoading ? (
        <div className="card"><Loading /></div>
      ) : summary.isError ? (
        <div className="card"><ErrorState error={summary.error} onRetry={() => summary.refetch()} /></div>
      ) : s ? (
        <div className="grid grid-4" style={{ marginBottom: 16 }}>
          <Stat label="Cash & bank balance" value={money(s.cash_and_bank_balance, cur)} sub="Across all accounts" />
          <Stat label="Revenue this month" value={money(s.this_month.revenue, cur)} sub={`Today ${money(s.today.revenue, cur)}`} />
          <Stat label="Expenses this month" value={money(s.this_month.expense, cur)} sub={`Today ${money(s.today.expense, cur)}`} />
          <Stat
            label="Net profit this month"
            value={money(s.this_month.net_profit, cur)}
            tone={s.this_month.net_profit >= 0 ? 'pos' : 'neg'}
            sub={`All time ${money(s.all_time.net_profit, cur)}`}
          />
        </div>
      ) : null}

      <div className="grid grid-2" style={{ marginBottom: 16 }}>
        <div className="card">
          <div className="card-header"><h2>Last 12 weeks</h2><span className="muted">Revenue vs expenses</span></div>
          <div className="card-body chart">
            {trend.isLoading ? <Loading /> : trend.isError ? <ErrorState error={trend.error} /> : trend.data?.points.length ? (
              <ResponsiveContainer>
                <LineChart data={trend.data.points} margin={{ left: 4, right: 12, top: 8 }}>
                  <CartesianGrid stroke="#eef1f6" vertical={false} />
                  <XAxis dataKey="period_label" tick={{ fontSize: 11 }} />
                  <YAxis tickFormatter={compact} tick={{ fontSize: 11 }} width={48} />
                  <Tooltip formatter={(v: number) => money(v, cur)} />
                  <Legend />
                  <Line type="monotone" dataKey="revenue" name="Revenue" stroke="#0b6bdc" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="expense" name="Expenses" stroke="#c4302b" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            ) : <Empty title="No transactions in the last 12 weeks" />}
          </div>
        </div>
        <div className="card">
          <div className="card-header"><h2>By business category</h2><span className="muted">All time</span></div>
          <div className="card-body chart">
            {perf.isLoading ? <Loading /> : perf.isError ? <ErrorState error={perf.error} /> : perf.data?.length ? (
              <ResponsiveContainer>
                <BarChart data={perf.data} margin={{ left: 4, right: 12, top: 8 }}>
                  <CartesianGrid stroke="#eef1f6" vertical={false} />
                  <XAxis dataKey="category" tick={{ fontSize: 11 }} />
                  <YAxis tickFormatter={compact} tick={{ fontSize: 11 }} width={48} />
                  <Tooltip formatter={(v: number) => money(v, cur)} />
                  <Legend />
                  <Bar dataKey="revenue" name="Revenue" fill="#0b6bdc" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="expense" name="Expenses" fill="#e0868a" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <Empty title="No categories" />}
          </div>
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-header"><h2>Category contribution</h2></div>
          {perf.data?.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Category</th><th className="num">Revenue</th><th className="num">Expenses</th><th className="num">Profit</th><th className="num" title="Share of total profit">Profit share</th></tr></thead>
                <tbody>
                  {perf.data.map((p) => (
                    <tr key={p.code}>
                      <td>{p.category}</td>
                      <td className="num">{money(p.revenue, cur)}</td>
                      <td className="num">{money(p.expense, cur)}</td>
                      <td className={`num ${p.profit < 0 ? 'neg' : ''}`}>{money(p.profit, cur)}</td>
                      <td className="num">{pct(p.percentage_contribution)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : perf.isLoading ? <Loading /> : <Empty title="No data" />}
        </div>
        <div className="stack">
          <div className="card">
            <div className="card-header"><h2>Insights</h2><span className="muted">Computed from live data</span></div>
            <div className="card-body">
              {insights.isLoading ? <Loading rows={3} /> : insights.data?.length ? (
                <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6 }}>
                  {insights.data.map((i, idx) => (
                    <li key={idx} className={i.severity === 'warning' ? 'neg' : undefined}>{i.text}</li>
                  ))}
                </ul>
              ) : <span className="muted">No insights yet — record some transactions first.</span>}
            </div>
          </div>
          {can('shop', 'read') && (
            <div className="card">
              <div className="card-header"><h2>Low stock</h2></div>
              {lowStock.data?.length ? (
                <div className="table-wrap"><table className="table">
                  <thead><tr><th>Product</th><th className="num">On hand</th><th className="num">Minimum</th></tr></thead>
                  <tbody>
                    {lowStock.data.slice(0, 6).map((p) => (
                      <tr key={p.id}><td>{p.name}</td><td className="num neg">{num(p.current_quantity)} {p.unit}</td><td className="num">{num(p.min_stock_level)}</td></tr>
                    ))}
                  </tbody>
                </table></div>
              ) : <Empty title="All products are above their minimum level" />}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
