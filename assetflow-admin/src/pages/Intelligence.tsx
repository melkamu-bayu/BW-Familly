/* eslint-disable @typescript-eslint/no-explicit-any */
/**
 * BW AI Business Intelligence.
 * Every figure is computed by the API from recorded transactions; this page
 * only displays it, with the formula, period and coverage next to it.
 */
import { useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Area, Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { api } from '../lib/api';
import { date, dateTime, humanize, money, pct } from '../lib/format';
import { Badge, Empty, ErrorState, Field, FormError, Loading, PageHeader, Stat, Tabs, useToast } from '../components/ui';

type Tab = 'overview' | 'forecasts' | 'risks' | 'market' | 'advisor' | 'planner' | 'simulator' | 'reports';
const TABS: { id: Tab; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'forecasts', label: 'Forecasts' },
  { id: 'risks', label: 'Risks & alerts' },
  { id: 'market', label: 'Ethiopian market' },
  { id: 'advisor', label: 'AI advisor' },
  { id: 'planner', label: 'Growth planner' },
  { id: 'simulator', label: 'What-if simulator' },
  { id: 'reports', label: 'Reports' },
];

const compact = (v: number) => new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(v);
const SEV_TONE: Record<string, string> = { critical: 'red', high: 'red', medium: 'amber', low: 'blue' };
const BAND_TONE: Record<string, string> = { strong: 'green', fair: 'blue', weak: 'amber', critical: 'red' };

function useStatus() {
  return useQuery({ queryKey: ['bi', 'status'], queryFn: () => api.get<any>('/intelligence/status') });
}

export default function Intelligence() {
  const [tab, setTab] = useState<Tab>('overview');
  const status = useStatus();
  const ai = status.data?.ai;
  return (
    <>
      <PageHeader
        title="BW AI Business Intelligence"
        subtitle="Performance, forecasts, risks and growth options computed from BW Family's recorded transactions."
        actions={ai ? <span className="muted" style={{ fontSize: 12 }} data-testid="ai-mode">{ai.configured ? `AI wording: ${ai.provider} · ${ai.model}` : 'Deterministic engine (no AI provider configured)'}</span> : null}
      />
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      {tab === 'overview' && <Overview />}
      {tab === 'forecasts' && <Forecasts />}
      {tab === 'risks' && <Risks canGenerate={!!status.data?.can_generate} />}
      {tab === 'market' && <Market canManage={!!status.data?.can_manage} />}
      {tab === 'advisor' && <Advisor />}
      {tab === 'planner' && <Planner />}
      {tab === 'simulator' && <Simulator canSave={!!status.data?.can_generate} />}
      {tab === 'reports' && <Reports canGenerate={!!status.data?.can_generate} />}
    </>
  );
}

function Card({ title, sub, children, testId }: { title: string; sub?: ReactNode; children: ReactNode; testId?: string }) {
  return (
    <div className="card" data-testid={testId}>
      <div className="card-header"><h2>{title}</h2>{sub && <span className="muted" style={{ fontSize: 12 }}>{sub}</span>}</div>
      <div className="card-body">{children}</div>
    </div>
  );
}

function CoverageBanner({ coverage }: { coverage: any }) {
  if (!coverage) return null;
  const none = coverage.revenue_rows + coverage.expense_rows === 0;
  return (
    <div className={`alert ${none ? 'warn' : coverage.complete_months < 6 ? 'info' : 'info'}`} style={{ marginBottom: 16 }} data-testid="coverage">
      {none
        ? 'No revenue or expense transactions are recorded yet. Figures below show 0 and anything that needs history is marked "insufficient data" rather than estimated.'
        : `Data coverage: ${coverage.revenue_rows} revenue and ${coverage.expense_rows} expense records, ${date(coverage.first_date)} – ${date(coverage.last_date)} (${coverage.complete_months} complete month(s)).`}
    </div>
  );
}

function Query<T>({ q, children }: { q: { isLoading: boolean; isError: boolean; error: unknown; data?: T; refetch: () => unknown }; children: (d: T) => ReactNode }) {
  if (q.isLoading) return <div className="card"><Loading /></div>;
  if (q.isError) return <div className="card"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  return q.data ? <>{children(q.data)}</> : null;
}

function List({ items }: { items: string[] }) {
  return <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6 }}>{items.map((t, i) => <li key={i}>{t}</li>)}</ul>;
}

/* ---------------- Overview ---------------- */

function Overview() {
  const q = useQuery({ queryKey: ['bi', 'overview'], queryFn: () => api.get<any>('/intelligence/overview') });
  return (
    <Query q={q}>
      {(d) => {
        const l12 = d.last_12_months;
        const lm = d.last_month;
        return (
          <div className="stack">
            <CoverageBanner coverage={d.coverage} />
            <Card title="Executive summary" sub={`as of ${date(d.as_of)}`} testId="exec-summary">
              <p style={{ marginTop: 0, fontWeight: 600 }}>{d.summary.headline}</p>
              <div className="grid grid-2">
                <div><h3 className="muted" style={{ fontSize: 13 }}>Going well</h3><List items={d.summary.going_well} /></div>
                <div><h3 className="muted" style={{ fontSize: 13 }}>Deteriorating</h3><List items={d.summary.deteriorating} /></div>
                <div><h3 className="muted" style={{ fontSize: 13 }}>Needs attention</h3><List items={d.summary.needs_attention} /></div>
                <div><h3 className="muted" style={{ fontSize: 13 }}>Opportunities</h3><List items={d.summary.opportunities.length ? d.summary.opportunities : ['None identified from current records.']} /></div>
              </div>
              <h3 className="muted" style={{ fontSize: 13 }}>Management priorities</h3>
              <ol style={{ margin: 0, paddingLeft: 18 }}>{d.summary.priorities.map((p: string) => <li key={p}>{p}</li>)}</ol>
              <p className="muted" style={{ fontSize: 12, marginBottom: 0 }}>{d.summary.basis}</p>
            </Card>

            <div className="grid grid-4">
              <Stat label="Business health score" value={d.health.score == null ? 'Insufficient data' : `${d.health.score} / 100`}
                sub={d.health.score == null ? d.health.reason : <Badge value={d.health.band} tone={BAND_TONE[d.health.band]} />} />
              <Stat label={`Revenue, last 12 months`} value={money(l12.revenue)} sub={l12.period} />
              <Stat label="Net profit, last 12 months" value={money(l12.net_profit)} tone={l12.net_profit >= 0 ? 'pos' : 'neg'} sub={`Net margin ${pct(l12.net_margin_pct)} · gross ${pct(l12.gross_margin_pct)}`} />
              <Stat label="Cash & bank" value={money(d.cash.cash_and_bank.value)} sub={d.cash.runway_months.value == null ? 'Runway: insufficient data' : `Runway ≈ ${d.cash.runway_months.value} months`} />
            </div>
            <div className="grid grid-4">
              <Stat label={`Last month (${lm.period}) revenue`} value={money(lm.revenue)} sub={`Expenses ${money(lm.expenses)}`} />
              <Stat label="Gross profit, last 12 months" value={money(l12.gross_profit)} sub="Revenue − direct costs" />
              <Stat label="Receivables / payables" value={`${money(d.cash.receivables.value)}`} sub={`Payables ${money(d.cash.payables.value)}`} />
              <Stat label="Asset utilization (30 days)" value={d.utilization.utilization_pct == null ? 'Insufficient data' : pct(d.utilization.utilization_pct)}
                sub={`${d.utilization.earning_assets} of ${d.utilization.active_assets} active vehicles/machines earned revenue`} />
            </div>

            <Card title="Period comparisons" sub="Only shown when both periods have records">
              <div className="table-wrap"><table className="table"><thead><tr><th>Comparison</th><th className="num">Revenue</th><th className="num">Expenses</th><th className="num">Net profit</th><th className="num">Margin</th></tr></thead>
                <tbody>{d.comparisons.map((c: any) => (
                  <tr key={c.key}><td>{c.label}<div className="muted" style={{ fontSize: 12 }}>{c.status === 'ok' ? `${c.current.period} vs ${c.previous.period}` : c.reason}</div></td>
                    {c.status === 'ok' ? <>
                      <td className="num">{pct(c.change.revenue_pct)}</td><td className="num">{pct(c.change.expenses_pct)}</td>
                      <td className="num">{pct(c.change.net_profit_pct)}</td><td className="num">{c.change.net_margin_pts == null ? '—' : `${c.change.net_margin_pts > 0 ? '+' : ''}${c.change.net_margin_pts} pts`}</td>
                    </> : <td colSpan={4} className="num muted">insufficient data</td>}
                  </tr>))}</tbody></table></div>
            </Card>

            <div className="grid grid-2">
              <Card title="Business lines" sub="Last 12 months">
                {d.business_lines.some((b: any) => b.revenue || b.expenses) ? (
                  <div className="chart"><ResponsiveContainer>
                    <BarChart data={d.business_lines} margin={{ left: 4, right: 12, top: 8 }}>
                      <CartesianGrid stroke="#eef1f6" vertical={false} /><XAxis dataKey="name" tick={{ fontSize: 11 }} />
                      <YAxis tickFormatter={compact} tick={{ fontSize: 11 }} width={48} /><Tooltip formatter={(v: number) => money(v)} /><Legend />
                      <Bar dataKey="revenue" name="Revenue" fill="#0b6bdc" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="expenses" name="Expenses" fill="#e0868a" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="net_profit" name="Net profit" fill="#2f9e6e" radius={[4, 4, 0, 0]} />
                    </BarChart></ResponsiveContainer></div>
                ) : <Empty title="No business-line activity recorded" />}
              </Card>
              <Card title="Health score components" sub={d.health.method}>
                <div className="table-wrap"><table className="table"><tbody>{d.health.components.map((c: any) => (
                  <tr key={c.key}><td>{c.label}<div className="muted" style={{ fontSize: 12 }}>{c.available ? c.rule : c.reason}</div></td>
                    <td className="num">{c.weight}%</td><td className="num">{c.available ? c.score : '—'}</td></tr>))}</tbody></table></div>
              </Card>
            </div>

            <Card title="Revenue streams" sub="Last 12 complete months, by business line and revenue type">
              {d.revenue_streams.length ? (
                <div className="table-wrap"><table className="table"><thead><tr><th>Business line</th><th>Revenue type</th><th className="num">Revenue</th><th className="num">Share</th></tr></thead>
                  <tbody>{d.revenue_streams.map((r: any) => <tr key={r.business_code + r.category}><td>{humanize(r.business_code)}</td><td>{humanize(r.category)}</td>
                    <td className="num">{money(r.revenue)}</td><td className="num">{pct(r.share_pct)}</td></tr>)}</tbody></table></div>
              ) : <Empty title="No revenue recorded in the last 12 months" />}
            </Card>

            <Card title="Targets vs actual" sub="Set targets in the Growth planner tab">
              {d.targets.length ? (
                <div className="table-wrap"><table className="table"><thead><tr><th>Period</th><th>Metric</th><th>Business</th><th className="num">Target</th><th className="num">Actual</th><th className="num">Achieved</th></tr></thead>
                  <tbody>{d.targets.map((t: any) => <tr key={t.id}><td>{t.period}{!t.complete && <span className="muted"> (in progress)</span>}</td><td>{humanize(t.metric)}</td><td>{humanize(t.business_code)}</td>
                    <td className="num">{money(t.target)}</td><td className="num">{money(t.actual)}</td><td className="num">{pct(t.achievement_pct)}</td></tr>)}</tbody></table></div>
              ) : <Empty title="No targets set" />}
            </Card>
            <p className="muted" style={{ fontSize: 12 }}>Definitions: {Object.entries(d.definitions).map(([k, v]) => `${humanize(k)} = ${v}`).join('; ')}. Engine {d.engine_version}.</p>
          </div>
        );
      }}
    </Query>
  );
}

/* ---------------- Forecasts ---------------- */

function ForecastChart({ f }: { f: any }) {
  const fmt = (v: number) => (f.unit === '%' ? `${Math.round(v * 10) / 10}%` : money(v));
  const data = useMemo(() => {
    const hist = f.history.map((h: any) => ({ period: h.period, actual: h.actual }));
    // Bridge: the forecast line and ranges start at the last actual point.
    if (hist.length) { const last = hist[hist.length - 1]; Object.assign(last, { forecast: last.actual, lo95: last.actual, w95: 0, lo80: last.actual, w80: 0 }); }
    const fc = f.forecast.map((p: any) => ({ period: p.period, forecast: p.value, lo95: p.lo95, w95: p.hi95 - p.lo95, lo80: p.lo80, w80: p.hi80 - p.lo80, hi95: p.hi95, hi80: p.hi80 }));
    return [...hist, ...fc];
  }, [f]);
  return (
    <div className="chart"><ResponsiveContainer>
      <ComposedChart data={data} margin={{ left: 4, right: 12, top: 8 }}>
        <CartesianGrid stroke="#eef1f6" vertical={false} /><XAxis dataKey="period" tick={{ fontSize: 11 }} />
        <YAxis tickFormatter={compact} tick={{ fontSize: 11 }} width={52} />
        <Tooltip content={({ active, payload, label }: any) => {
          if (!active || !payload?.length) return null;
          const p = payload[0].payload;
          return (
            <div className="card" style={{ padding: 8, fontSize: 12 }}>
              <strong>{label}</strong>
              {p.actual != null && <div>Actual: {fmt(p.actual)}</div>}
              {p.hi80 != null && <><div>Forecast: {fmt(p.forecast)}</div><div>80% range: {fmt(p.lo80)} – {fmt(p.hi80)}</div><div>95% range: {fmt(p.lo95)} – {fmt(p.hi95)}</div></>}
            </div>
          );
        }} />
        <Legend />
        {/* Stacked bands: an invisible base at the lower bound plus the band width. */}
        <Area dataKey="lo95" stackId="b95" stroke="none" fill="none" legendType="none" isAnimationActive={false} />
        <Area dataKey="w95" stackId="b95" name="95% range" stroke="none" fill="#0b6bdc" fillOpacity={0.1} isAnimationActive={false} />
        <Area dataKey="lo80" stackId="b80" stroke="none" fill="none" legendType="none" isAnimationActive={false} />
        <Area dataKey="w80" stackId="b80" name="80% range" stroke="none" fill="#0b6bdc" fillOpacity={0.2} isAnimationActive={false} />
        <Line dataKey="actual" name="Actual" stroke="#1f2937" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="forecast" name="Forecast" stroke="#0b6bdc" strokeWidth={2} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
      </ComposedChart></ResponsiveContainer></div>
  );
}

function Forecasts() {
  const [horizon, setHorizon] = useState(12);
  const [scope, setScope] = useState('ALL');
  const q = useQuery({ queryKey: ['bi', 'forecasts', horizon, scope], queryFn: () => api.get<any>('/intelligence/forecasts', { horizon, business_code: scope }) });
  return (
    <div className="stack">
      <div className="filters" style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        <Field label="Horizon">{(id) => <select id={id} className="input" value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>{[3, 6, 12, 24].map((h) => <option key={h} value={h}>{h} months</option>)}</select>}</Field>
        <Field label="Business line">{(id) => <select id={id} className="input" value={scope} onChange={(e) => setScope(e.target.value)}>
          {['ALL', 'VEHICLES', 'MACHINES', 'RENTAL_HOUSES', 'SHOP', 'PROJECT'].map((c) => <option key={c} value={c}>{c === 'ALL' ? 'Whole business' : c === 'PROJECT' ? 'Business Ventures' : humanize(c)}</option>)}</select>}</Field>
      </div>
      <Query q={q}>
        {(d) => (
          <>
            <CoverageBanner coverage={d.coverage} />
            {Object.entries(d.metrics).map(([key, f]: [string, any]) => (
              <Card key={key} title={f.label} sub={f.status === 'ok' ? `${f.method_label} · ${f.horizon_provided} month(s)` : 'Insufficient data'} testId={`forecast-${key}`}>
                {f.status === 'ok' ? (
                  <>
                    <ForecastChart f={f} />
                    {f.validation?.comparison && (
                      <p className="muted" style={{ fontSize: 12 }}>Validation: model chosen by {f.validation.selected_by} on the last {f.validation.holdout_months} months held out.{' '}
                        {f.validation.comparison.map((c: any) => `${c.label}: MAE ${money(c.mae)}, sMAPE ${pct(c.smape_pct)}`).join(' · ')}</p>
                    )}
                    {f.interval_note && <p className="muted" style={{ fontSize: 12 }}>{f.interval_note}</p>}
                    {f.limitations?.length > 0 && <div className="alert warn"><List items={f.limitations} /></div>}
                  </>
                ) : <Empty title={f.status === 'not_supported' ? 'Not available yet' : 'Insufficient data'}>{f.reason}</Empty>}
              </Card>
            ))}
            <Card title="Assumptions, factors and limitations">
              <div className="grid grid-2">
                <div><h3 className="muted" style={{ fontSize: 13 }}>Assumptions</h3><List items={d.assumptions} /></div>
                <div><h3 className="muted" style={{ fontSize: 13 }}>Outside factors that can move results</h3><List items={d.influencing_factors} /></div>
              </div>
              <p className="muted" style={{ fontSize: 12, marginBottom: 0 }}>{d.methodology} Engine {d.engine_version}.</p>
            </Card>
          </>
        )}
      </Query>
    </div>
  );
}

/* ---------------- Risks ---------------- */

function Risks({ canGenerate }: { canGenerate: boolean }) {
  const toast = useToast();
  const q = useQuery({ queryKey: ['bi', 'alerts'], queryFn: () => api.get<any>('/intelligence/alerts') });
  const notify = useMutation({
    mutationFn: () => api.post<any>('/intelligence/alerts/notify'),
    onSuccess: (r) => toast(`${r.notifications_created} new notification(s) sent to management`),
    onError: (e: Error) => toast(e.message, 'error'),
  });
  return (
    <Query q={q}>
      {(d) => (
        <div className="stack">
          <div className="grid grid-4">
            {(['critical', 'high', 'medium', 'low'] as const).map((s) => <Stat key={s} label={humanize(s)} value={d.counts[s]} tone={s === 'critical' && d.counts[s] ? 'neg' : undefined} />)}
          </div>
          {canGenerate && <div><button className="btn" onClick={() => notify.mutate()} disabled={notify.isPending}>Notify management of critical & high alerts</button></div>}
          {d.items.length === 0 ? <Empty title="No alerts" /> : d.items.map((a: any) => (
            <div className="card" key={a.key} data-testid="alert">
              <div className="card-header"><h2 style={{ fontSize: 15 }}><Badge value={a.severity} tone={SEV_TONE[a.severity]} /> {a.title}</h2><span className="muted" style={{ fontSize: 12 }}>{humanize(a.category)} · {a.urgency}</span></div>
              <div className="card-body" style={{ display: 'grid', gap: 6, fontSize: 14 }}>
                <div><strong>What happened:</strong> {a.what_happened}</div>
                <div><strong>Why it matters:</strong> {a.why_it_matters}</div>
                {a.estimated_impact_etb != null && <div><strong>Estimated impact:</strong> {money(a.estimated_impact_etb)} <span className="muted">({a.impact_basis})</span></div>}
                <div><strong>Recommended action:</strong> {a.recommended_action}</div>
                <details><summary className="muted" style={{ cursor: 'pointer' }}>Evidence</summary><pre style={{ whiteSpace: 'pre-wrap', fontSize: 12 }}>{JSON.stringify(a.evidence, null, 2)}</pre></details>
              </div>
            </div>
          ))}
        </div>
      )}
    </Query>
  );
}

/* ---------------- Market ---------------- */

function Market({ canManage }: { canManage: boolean }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [topic, setTopic] = useState('all');
  const [pending, setPending] = useState(false);
  const q = useQuery({ queryKey: ['bi', 'market', pending], queryFn: () => api.get<any>('/intelligence/market', { include_pending: pending }) });
  const refresh = useMutation({
    mutationFn: (t: string) => api.post<any>(`/intelligence/market/refresh?topic=${t}`),
    onSuccess: (r) => { toast(`${r.saved_pending_review.length} item(s) saved for review`); qc.invalidateQueries({ queryKey: ['bi', 'market'] }); },
    onError: (e: Error) => toast(e.message, 'error'),
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: string }) => api.post<any>(`/intelligence/market/${id}/${action}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['bi', 'market'] }),
  });
  return (
    <Query q={q}>
      {(d) => {
        const topics = ['all', ...Array.from(new Set<string>(d.items.map((i: any) => i.topic)))];
        const items = d.items.filter((i: any) => topic === 'all' || i.topic === topic);
        return (
          <div className="stack">
            <div className="alert info">{d.note} Research date: {date(d.research_date)}.</div>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
              <Field label="Topic">{(id) => <select id={id} className="input" value={topic} onChange={(e) => setTopic(e.target.value)}>{topics.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}</select>}</Field>
              {canManage && <>
                <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={pending} onChange={(e) => setPending(e.target.checked)} /> Show items awaiting review</label>
                <button className="btn" disabled={refresh.isPending || topic === 'all'} onClick={() => refresh.mutate(topic)} title="Needs an AI provider with web search; results wait for your review">Search the web for new {topic === 'all' ? '(pick a topic)' : humanize(topic)} sources</button>
              </>}
            </div>
            {items.map((i: any) => (
              <div className="card" key={i.id} data-testid="research-item">
                <div className="card-header"><h2 style={{ fontSize: 15 }}>{i.title}</h2>
                  <span style={{ display: 'flex', gap: 6 }}><Badge value={i.fact_type} tone="blue" /><Badge value={i.reliability} />{i.status !== 'approved' && <Badge value={i.status} tone="amber" />}{i.stale && <Badge value="review due" tone="amber" />}</span></div>
                <div className="card-body" style={{ fontSize: 14, display: 'grid', gap: 8 }}>
                  <div className="muted" style={{ fontSize: 12 }}>{i.publisher} · published {i.published_on ? date(i.published_on) : 'date not stated'} · researched {date(i.researched_on)} · <a href={i.url} target="_blank" rel="noreferrer noopener">source</a></div>
                  <div><strong>Findings (paraphrased from the source)</strong><List items={i.findings} /></div>
                  {i.implications && <div><strong>Interpretation for BW Family</strong> <span className="muted">(AI-generated hypothesis, not a fact)</span><div>{i.implications}</div></div>}
                  <div className="muted" style={{ fontSize: 12 }}>Relevant to: {i.business_lines.map(humanize).join(', ')}</div>
                  {canManage && i.status === 'pending_review' && <div style={{ display: 'flex', gap: 8 }}>
                    <button className="btn btn-sm btn-primary" onClick={() => act.mutate({ id: i.id, action: 'approve' })}>Approve after checking the source</button>
                    <button className="btn btn-sm" onClick={() => act.mutate({ id: i.id, action: 'archive' })}>Discard</button></div>}
                </div>
              </div>
            ))}
          </div>
        );
      }}
    </Query>
  );
}

/* ---------------- Advisor ---------------- */

interface Msg { role: 'user' | 'assistant'; content: string; payload?: any }
const SAMPLE = ['How is the business performing?', 'What are the biggest risks?', 'Which assets are underutilized?', 'What happens if fuel prices increase by 20%?', 'What should management prioritize this month?', 'Which market opportunities fit us?'];

function Advisor() {
  const [conv, setConv] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const ask = useMutation({
    mutationFn: (question: string) => api.post<any>('/intelligence/advisor', { question, conversation_id: conv }),
    onSuccess: (r) => { setConv(r.conversation_id); setMsgs((m) => [...m, { role: 'assistant', content: r.text, payload: r }]); },
  });
  const send = (q: string) => { if (!q.trim()) return; setMsgs((m) => [...m, { role: 'user', content: q }]); setText(''); ask.mutate(q); };
  const onSubmit = (e: FormEvent) => { e.preventDefault(); send(text); };
  return (
    <div className="stack">
      <div className="alert info">Answers use the company's recorded data, approved market research and the forecasting engine. Every number comes from the calculation engine; AI wording (when configured) is checked against those numbers. English and Amharic questions are understood.</div>
      <div className="card"><div className="card-body stack" data-testid="advisor-thread" style={{ minHeight: 160 }}>
        {msgs.length === 0 && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{SAMPLE.map((s) => <button key={s} className="btn btn-sm" onClick={() => send(s)}>{s}</button>)}</div>}
        {msgs.map((m, i) => m.role === 'user'
          ? <div key={i} style={{ alignSelf: 'flex-end', background: 'var(--brand-50)', padding: '8px 12px', borderRadius: 10, maxWidth: '80%' }}>{m.content}</div>
          : <AdvisorAnswer key={i} r={m.payload} />)}
        {ask.isPending && <div className="muted">Analysing…</div>}
        {ask.isError && <FormError error={(ask.error as Error).message} />}
      </div></div>
      <form onSubmit={onSubmit} style={{ display: 'flex', gap: 8 }}>
        <input className="input" style={{ flex: 1 }} aria-label="Ask the advisor" placeholder="Ask about performance, risks, forecasts, costs, expansion… (English or አማርኛ)" value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
        <button className="btn btn-primary" disabled={ask.isPending || !text.trim()}>Ask</button>
        {conv && <button type="button" className="btn" onClick={() => { setConv(null); setMsgs([]); }}>New conversation</button>}
      </form>
    </div>
  );
}

function AdvisorAnswer({ r }: { r: any }) {
  return (
    <div style={{ background: 'var(--surface-2)', padding: 12, borderRadius: 10, display: 'grid', gap: 8 }} data-testid="advisor-answer">
      <div style={{ whiteSpace: 'pre-wrap' }}>{r.text}</div>
      {r.table?.rows?.length > 0 && (
        <div className="table-wrap"><table className="table"><thead><tr>{r.table.columns.map((c: string) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{r.table.rows.map((row: any[], i: number) => <tr key={i}>{row.map((v, j) => <td key={j} className={typeof v === 'number' ? 'num' : ''}>{typeof v === 'number' ? v.toLocaleString('en-US', { maximumFractionDigits: 1 }) : String(v ?? '—')}</td>)}</tr>)}</tbody></table></div>
      )}
      {r.facts?.length > 0 && <details><summary className="muted" style={{ cursor: 'pointer' }}>Evidence ({r.facts.length})</summary>
        <ul style={{ fontSize: 13 }}>{r.facts.map((f: any, i: number) => <li key={i}>{f.label}: {f.unit === 'ETB' ? money(f.value) : `${f.value}${f.unit === '%' ? '%' : ` ${f.unit ?? ''}`}`} <span className="muted">({f.source})</span></li>)}</ul></details>}
      {r.actions?.length > 0 && <div><strong>Suggested actions</strong><List items={r.actions} /></div>}
      {r.uncertainty && <div className="muted" style={{ fontSize: 13 }}><strong>Uncertainty:</strong> {r.uncertainty}</div>}
      {r.links?.length > 0 && <div style={{ fontSize: 12 }}>Supporting records: {r.links.map((l: any) => <Link key={l.path} to={l.path} style={{ marginRight: 10 }}>{l.label}</Link>)}</div>}
      {r.sources?.length > 0 && <div className="muted" style={{ fontSize: 12 }}>Sources: {r.sources.map((s: any) => <a key={s.slug} href={s.url} target="_blank" rel="noreferrer noopener" style={{ marginRight: 8 }}>{s.publisher} ({s.published_on ?? 'n.d.'})</a>)}</div>}
      <div className="muted" style={{ fontSize: 11 }}>Worded by {r.phrased_by === 'engine' ? 'the calculation engine' : r.phrased_by}{r.ai_note ? ` · ${r.ai_note}` : ''}</div>
    </div>
  );
}

/* ---------------- Planner ---------------- */

const HORIZONS = [{ id: '30d', label: '30 days' }, { id: '90d', label: '90 days' }, { id: '6m', label: '6 months' }, { id: '12m', label: '12 months' }, { id: '36m', label: '3 years' }];

function Planner() {
  const [h, setH] = useState('90d');
  const q = useQuery({ queryKey: ['bi', 'plan', h], queryFn: () => api.get<any>('/intelligence/plans', { horizon: h }) });
  return (
    <div className="stack">
      <Tabs tabs={HORIZONS.map((x) => ({ id: x.id, label: x.label }))} value={h} onChange={setH} />
      <Query q={q}>
        {(p) => (
          <>
            <Card title={p.title} sub={p.current_position.health.score == null ? 'Health: insufficient data' : `Health ${p.current_position.health.score}/100`}>
              <strong>Objectives</strong><List items={p.objectives} />
            </Card>
            <Card title="Scenarios" sub="Quantified initiatives only">
              <div className="grid grid-3">{Object.entries(p.scenarios).map(([k, s]: [string, any]) => <Stat key={k} label={humanize(k)} value={money(s.annual_benefit_quantified)} sub={`Investment ${money(s.investment_quantified)}`} />)}</div>
              <p className="muted" style={{ fontSize: 12, marginBottom: 0 }}>{p.scenario_note}</p>
            </Card>
            {p.initiatives.map((i: any, idx: number) => (
              <div className="card" key={i.key} data-testid="initiative">
                <div className="card-header"><h2 style={{ fontSize: 15 }}>#{idx + 1} {i.title}</h2><span><Badge value={`score ${i.score}`} tone="blue" /> <Badge value={i.business_line} /></span></div>
                <div className="card-body" style={{ display: 'grid', gap: 8, fontSize: 14 }}>
                  <div>{i.objective}</div>
                  <div><strong>Actions</strong><List items={i.actions} /></div>
                  <div><strong>Evidence</strong><List items={i.evidence.map((e: any) => e.type === 'research' ? `${e.title} (${e.publisher}, ${e.published_on ?? 'n.d.'})` : e.detail)} /></div>
                  <div className="muted" style={{ fontSize: 12 }}>Ratings (1–5, {i.ratings_basis}): {Object.entries(i.ratings).map(([k, v]) => `${humanize(k)} ${v}`).join(' · ')}</div>
                  {i.quantified ? <div><strong>Quantified:</strong> {i.quantified.basis}</div> : i.inputs_needed.length > 0 && <div className="alert warn">Not quantified – needs: {i.inputs_needed.join('; ')}</div>}
                  <div className="muted" style={{ fontSize: 12 }}>KPIs: {i.kpis.join(', ')} · Risks: {i.risks.join(', ')}</div>
                </div>
              </div>
            ))}
            <Card title="Timeline, risks and success indicators">
              <div className="table-wrap"><table className="table"><thead><tr><th>Initiative</th><th className="num">Start month</th><th className="num">Benefit from month</th></tr></thead>
                <tbody>{p.timeline.map((t: any) => <tr key={t.initiative}><td>{t.initiative}</td><td className="num">{t.start_month}</td><td className="num">{t.benefit_from_month}</td></tr>)}</tbody></table></div>
              <div className="grid grid-2" style={{ marginTop: 12 }}><div><strong>Risks</strong><List items={p.risks} /></div><div><strong>Success indicators</strong><List items={p.success_indicators} /></div></div>
              <p className="muted" style={{ fontSize: 12 }}>{p.disclaimer}</p>
            </Card>
            <TargetForm />
          </>
        )}
      </Query>
    </div>
  );
}

function TargetForm() {
  const toast = useToast();
  const qc = useQueryClient();
  const [f, setF] = useState({ period_month: new Date().toISOString().slice(0, 7), metric: 'revenue', business_code: 'ALL', value: '' });
  const save = useMutation({
    mutationFn: () => api.post('/intelligence/targets', { ...f, value: Number(f.value) }),
    onSuccess: () => { toast('Target saved'); qc.invalidateQueries({ queryKey: ['bi'] }); },
    onError: (e: Error) => toast(e.message, 'error'),
  });
  const status = useStatus();
  if (!status.data?.can_generate) return null;
  return (
    <Card title="Set a target" sub="Targets are compared with actual recorded results">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
        <Field label="Month">{(id) => <input id={id} className="input" type="month" value={f.period_month} onChange={(e) => setF({ ...f, period_month: e.target.value })} />}</Field>
        <Field label="Metric">{(id) => <select id={id} className="input" value={f.metric} onChange={(e) => setF({ ...f, metric: e.target.value })}>{['revenue', 'expenses', 'net_profit', 'gross_profit'].map((m) => <option key={m} value={m}>{humanize(m)}</option>)}</select>}</Field>
        <Field label="Business line">{(id) => <select id={id} className="input" value={f.business_code} onChange={(e) => setF({ ...f, business_code: e.target.value })}>{['ALL', 'VEHICLES', 'MACHINES', 'RENTAL_HOUSES', 'SHOP', 'PROJECT'].map((m) => <option key={m} value={m}>{m === 'PROJECT' ? 'Business Ventures' : humanize(m)}</option>)}</select>}</Field>
        <Field label="Target (ETB)">{(id) => <input id={id} className="input" inputMode="decimal" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} />}</Field>
        <button className="btn btn-primary" disabled={!(Number(f.value) > 0) || save.isPending}>Save target</button>
      </form>
    </Card>
  );
}

/* ---------------- Simulator ---------------- */

const ASSUMPTION_FIELDS: [string, string][] = [
  ['price_change_pct', 'Price / rate change %'], ['revenue_growth_pct_per_year', 'Volume growth % per year'],
  ['purchase_cost_change_pct', 'Fuel, parts & purchase cost change %'], ['operating_cost_change_pct', 'Other operating cost change %'],
  ['employee_cost_change_pct', 'Employee cost change %'], ['inventory_cost_change_pct', 'Inventory cost change %'],
  ['fx_depreciation_pct', 'Birr depreciation %'], ['import_share_pct', 'Import share of direct costs %'],
  ['investment_amount', 'New investment (ETB, month 1)'], ['investment_monthly_revenue', 'Investment revenue / month (ETB)'],
  ['investment_monthly_cost', 'Investment running cost / month (ETB)'], ['expansion_cost', 'Expansion cost (ETB, month 1)'],
  ['loan_amount', 'Loan amount (ETB)'], ['loan_interest_rate_pct', 'Loan interest % per year'], ['loan_term_months', 'Loan term (months)'],
];
const BASE_FIELDS: [string, string][] = [
  ['monthly_revenue', 'Monthly revenue'], ['monthly_direct_costs', 'Monthly direct costs'], ['monthly_operating_costs', 'Monthly operating costs'],
  ['monthly_employee_costs', '…of which employees'], ['monthly_inventory_costs', '…of which inventory (in direct)'], ['starting_cash', 'Starting cash'],
];

function Simulator({ canSave }: { canSave: boolean }) {
  const toast = useToast();
  const baseQ = useQuery({ queryKey: ['bi', 'baseline'], queryFn: () => api.get<any>('/intelligence/simulator/baseline') });
  const [manual, setManual] = useState<Record<string, string>>({});
  const [a, setA] = useState<Record<string, string>>({ months: '12' });
  const fromRecords = baseQ.data?.available;
  const run = useMutation({
    mutationFn: (save: boolean) => api.post<any>('/intelligence/simulate', {
      baseline: fromRecords ? null : Object.fromEntries(BASE_FIELDS.map(([k]) => [k, Number(manual[k] || 0)])),
      assumptions: Object.fromEntries(Object.entries(a).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)])),
      save, title: save ? 'What-if scenario' : undefined,
    }),
    onSuccess: (r) => r.saved_report_id && toast('Scenario saved to Reports (not to the accounts)'),
  });
  const r = run.data;
  return (
    <div className="stack">
      <div className="alert warn">Simulation only: nothing here is written to revenue, expenses or account balances.</div>
      <Card title="Baseline" sub={fromRecords ? baseQ.data.baseline.notes.join(' ') : 'Manual baseline (assumptions)'}>
        {baseQ.isLoading ? <Loading /> : fromRecords ? (
          <div className="grid grid-3">{BASE_FIELDS.map(([k, l]) => <Stat key={k} label={l} value={money(baseQ.data.baseline[k])} />)}</div>
        ) : (
          <>
            <p className="muted" style={{ marginTop: 0 }}>{baseQ.data?.reason}</p>
            <div className="grid grid-3">{BASE_FIELDS.map(([k, l]) => <Field key={k} label={`${l} (ETB)`}>{(id) => <input id={id} className="input" inputMode="decimal" value={manual[k] ?? ''} onChange={(e) => setManual({ ...manual, [k]: e.target.value })} />}</Field>)}</div>
          </>
        )}
      </Card>
      <Card title="Assumptions">
        <div className="grid grid-3">
          <Field label="Months to simulate">{(id) => <input id={id} className="input" inputMode="numeric" value={a.months} onChange={(e) => setA({ ...a, months: e.target.value })} />}</Field>
          {ASSUMPTION_FIELDS.map(([k, l]) => <Field key={k} label={l}>{(id) => <input id={id} className="input" inputMode="decimal" value={a[k] ?? ''} placeholder="0" onChange={(e) => setA({ ...a, [k]: e.target.value })} />}</Field>)}
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
          <button className="btn btn-primary" onClick={() => run.mutate(false)} disabled={run.isPending}>Run simulation</button>
          {canSave && <button className="btn" onClick={() => run.mutate(true)} disabled={run.isPending}>Run and save scenario</button>}
        </div>
        {run.isError && <div style={{ marginTop: 12 }}><FormError error={(run.error as Error).message} /></div>}
      </Card>
      {r && (
        <Card title={r.label} testId="sim-result">
          <div className="grid grid-4">
            <Stat label="Net profit (simulated)" value={money(r.totals.net_profit)} tone={r.totals.net_profit >= 0 ? 'pos' : 'neg'} sub={`Baseline ${money(r.totals.baseline_net_profit)}`} />
            <Stat label="Change vs baseline" value={money(r.totals.change_vs_baseline)} tone={r.totals.change_vs_baseline >= 0 ? 'pos' : 'neg'} />
            <Stat label="Ending cash" value={money(r.totals.ending_cash)} sub={`Baseline ${money(r.totals.baseline_ending_cash)}`} />
            <Stat label="Break-even revenue / month" value={money(r.break_even_monthly_revenue)} sub={`Contribution margin ${pct(r.contribution_margin_pct)}`} />
          </div>
          {r.loan_monthly_payment && <p>Loan payment: {money(r.loan_monthly_payment)} per month.</p>}
          {r.investment_payback_months && <p>Investment pays back in month {r.investment_payback_months}.</p>}
          {r.warnings.length > 0 && <div className="alert error"><List items={r.warnings} /></div>}
          <div className="chart"><ResponsiveContainer>
            <ComposedChart data={r.months} margin={{ left: 4, right: 12, top: 8 }}>
              <CartesianGrid stroke="#eef1f6" vertical={false} /><XAxis dataKey="month" tick={{ fontSize: 11 }} /><YAxis tickFormatter={compact} tick={{ fontSize: 11 }} width={52} />
              <Tooltip formatter={(v: number) => money(v)} /><Legend />
              <Bar dataKey="net_profit" name="Simulated net profit" fill="#0b6bdc" />
              <Line dataKey="baseline_net_profit" name="Baseline net profit" stroke="#6b7280" dot={false} />
              <Line dataKey="cash_balance" name="Cash (simulated)" stroke="#2f9e6e" dot={false} />
            </ComposedChart></ResponsiveContainer></div>
          <details><summary className="muted" style={{ cursor: 'pointer' }}>Method</summary><List items={r.method} /></details>
        </Card>
      )}
    </div>
  );
}

/* ---------------- Reports ---------------- */

function Reports({ canGenerate }: { canGenerate: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState<string | null>(null);
  const list = useQuery({ queryKey: ['bi', 'reports'], queryFn: () => api.get<any>('/intelligence/reports') });
  const detail = useQuery({ queryKey: ['bi', 'report', open], queryFn: () => api.get<any>(`/intelligence/reports/${open}`), enabled: !!open });
  const gen = useMutation({
    mutationFn: () => api.post<any>('/intelligence/reports/executive'),
    onSuccess: (r) => { toast('Executive report generated'); qc.invalidateQueries({ queryKey: ['bi', 'reports'] }); setOpen(r.id); },
    onError: (e: Error) => toast(e.message, 'error'),
  });
  return (
    <div className="stack">
      {canGenerate && <div><button className="btn btn-primary" onClick={() => gen.mutate()} disabled={gen.isPending}>Generate executive report</button></div>}
      <Query q={list}>
        {(d) => d.items.length ? (
          <div className="card"><div className="table-wrap"><table className="table"><thead><tr><th>Title</th><th>Kind</th><th>Data as of</th><th>Engine</th><th>Created</th><th /></tr></thead>
            <tbody>{d.items.map((r: any) => <tr key={r.id}><td>{r.title}</td><td>{humanize(r.kind)}</td><td>{date(r.data_as_of)}</td><td>{r.engine_version}</td><td>{dateTime(r.created_at)}</td>
              <td><button className="btn btn-sm" onClick={() => setOpen(r.id)}>Open</button></td></tr>)}</tbody></table></div></div>
        ) : <Empty title="No saved reports yet" />}
      </Query>
      {open && detail.data && <ReportView r={detail.data} />}
    </div>
  );
}

function ReportView({ r }: { r: any }) {
  const p = r.payload;
  if (r.kind !== 'executive') return <Card title={r.title}><pre style={{ whiteSpace: 'pre-wrap', fontSize: 12 }}>{JSON.stringify(p, null, 2)}</pre></Card>;
  const d = p.dashboard;
  return (
    <div className="card" data-testid="report-view" id="executive-report">
      <div className="card-header"><h2>{r.title}</h2><button className="btn btn-sm" onClick={() => window.print()}>Print / save PDF</button></div>
      <div className="card-body stack">
        <div><strong>Summary.</strong> {d.summary.headline}</div>
        <div className="grid grid-2"><div><strong>Needs attention</strong><List items={d.summary.needs_attention} /></div><div><strong>Priorities</strong><List items={d.summary.priorities} /></div></div>
        <div><strong>Last 12 months:</strong> revenue {money(d.last_12_months.revenue)}, expenses {money(d.last_12_months.expenses)}, net profit {money(d.last_12_months.net_profit)} ({pct(d.last_12_months.net_margin_pct)}).</div>
        <div><strong>Health score:</strong> {d.health.score == null ? `insufficient data – ${d.health.reason}` : `${d.health.score}/100 (${d.health.band})`}</div>
        <div><strong>Forecast (12 months):</strong> {Object.values(p.forecast_12m.metrics).map((f: any) => `${f.label}: ${f.status === 'ok' ? `${f.method_label}` : 'insufficient data'}`).join('; ')}</div>
        <div><strong>Alerts:</strong> {d.alerts.map((a: any) => `[${a.severity}] ${a.title}`).join('; ') || 'none'}</div>
        <div><strong>90-day plan:</strong><List items={p.plan_90d.initiatives.map((i: any) => i.title)} /></div>
        <div><strong>Market sources:</strong><List items={p.research.map((s: any) => `${s.title} – ${s.publisher}, ${s.published_on ?? 'n.d.'}`)} /></div>
        <p className="muted" style={{ fontSize: 12 }}>Engine {r.engine_version} · data as of {date(r.data_as_of)} · stored snapshot, reproducible from the saved inputs.</p>
      </div>
    </div>
  );
}
