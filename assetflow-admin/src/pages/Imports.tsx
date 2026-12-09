/* eslint-disable @typescript-eslint/no-explicit-any */
/**
 * Bulk Import Center: template -> upload -> validation & preview -> confirm -> result, plus history.
 * Nothing is written until the user confirms; the server re-validates on confirm.
 */
import { useRef, useState, type DragEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, download, upload } from '../lib/api';
import { date, dateTime, humanize, money, num } from '../lib/format';
import { Badge, DataTable, Empty, ErrorState, FormError, Loading, Modal, PageHeader, Stat, Tabs, useToast, type Column } from '../components/ui';

type Category = 'revenue' | 'expense' | 'product' | 'sale' | 'purchase';
interface Cat { key: Category; title: string; description: string; notes: string[]; modes: { key: string; description: string }[];
  columns: { header: string; required: boolean; help: string }[]; allowed: boolean; can_update: boolean }
interface Cats { categories: Cat[]; limits: { max_file_mb: number; max_rows: number; formats: string[] } }

const ORDER: Category[] = ['product', 'purchase', 'sale', 'revenue', 'expense'];
const STATUS_TONE: Record<string, string> = { completed: 'green', partially_completed: 'amber', failed: 'red', rejected: 'red', validated: 'blue',
  new: 'green', existing: 'amber', invalid: 'red', created: 'green', updated: 'blue', skipped: 'amber' };
const MODE_LABEL: Record<string, string> = { create: 'Create new', skip_duplicates: 'Skip duplicates', update: 'Update existing', strict: 'Strict (all or nothing)' };

export default function Imports() {
  const [tab, setTab] = useState<'import' | 'history'>('import');
  const cats = useQuery({ queryKey: ['imports', 'categories'], queryFn: () => api.get<Cats>('/imports/categories') });
  return (
    <>
      <PageHeader title="Bulk Import Center" subtitle="Import revenue, expenses, products, sales and purchases from standard Excel or CSV templates. Manual entry stays available." />
      <Tabs tabs={[{ id: 'import', label: 'New import' }, { id: 'history', label: 'Import history' }]} value={tab} onChange={setTab} />
      {cats.isLoading ? <div className="card"><Loading /></div> : cats.isError ? <div className="card"><ErrorState error={cats.error} onRetry={() => cats.refetch()} /></div>
        : tab === 'import' ? <ImportFlow data={cats.data!} /> : <History cats={cats.data!.categories} />}
    </>
  );
}

/* ---------------- import flow ---------------- */

function ImportFlow({ data }: { data: Cats }) {
  const [selected, setSelected] = useState<Category | null>(null);
  const cat = data.categories.find((c) => c.key === selected) ?? null;
  const ordered = ORDER.map((k) => data.categories.find((c) => c.key === k)!).filter(Boolean);
  return (
    <div className="stack">
      <div className="alert info">Recommended order for historical data: <strong>Products → Purchases → Sales</strong>, then Revenue and Expenses. Sales cannot take stock below zero.</div>
      <div className="import-cards" role="list">
        {ordered.map((c) => (
          <button key={c.key} role="listitem" className={`card import-card${selected === c.key ? ' selected' : ''}`} disabled={!c.allowed}
            onClick={() => setSelected(c.key)} data-testid={`import-cat-${c.key}`} aria-pressed={selected === c.key}>
            <strong>{c.title}</strong>
            <span className="muted">{c.description}</span>
            {!c.allowed && <Badge value="no permission" tone="red" />}
          </button>
        ))}
      </div>
      {cat && <Wizard key={cat.key} cat={cat} limits={data.limits} onReset={() => setSelected(cat.key)} />}
    </div>
  );
}

function Wizard({ cat, limits }: { cat: Cat; limits: Cats['limits']; onReset: () => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [batch, setBatch] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<string>(cat.modes.find((m) => m.key === 'skip_duplicates') ? 'skip_duplicates' : cat.modes[0].key);
  const [drag, setDrag] = useState(false);

  const validate = useMutation({
    mutationFn: (file: File) => upload<any>(`/imports/${cat.key}/validate`, file, (f) => setProgress(f)),
    onMutate: () => { setError(null); setBatch(null); setProgress(0); },
    onSuccess: (b) => { setBatch(b); setProgress(null); },
    onError: (e: Error) => { setError(e.message); setProgress(null); },
  });
  const run = useMutation({
    mutationFn: () => api.post<any>(`/imports/batches/${batch.id}/execute`, { mode }),
    onSuccess: (b) => {
      setBatch(b);
      qc.invalidateQueries();
      const ok = b.status === 'completed' || b.status === 'partially_completed';
      toast(ok ? `Import ${humanize(b.status).toLowerCase()}: ${b.created_count} created, ${b.updated_count} updated, ${b.skipped_count} skipped` : `Nothing imported: ${b.result?.message ?? humanize(b.status)}`, ok ? 'success' : 'error');
    },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  const pick = (files: FileList | null) => {
    const f = files?.[0];
    if (!f) return;
    if (!/\.(xlsx|csv)$/i.test(f.name)) { setError('Choose an .xlsx or .csv file.'); return; }
    if (f.size > limits.max_file_mb * 1024 * 1024) { setError(`The file is larger than ${limits.max_file_mb} MB.`); return; }
    validate.mutate(f);
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files); };
  const done = batch && batch.status !== 'validated';
  const s = batch?.summary;

  return (
    <div className="stack" data-testid="import-wizard">
      <div className="card">
        <div className="card-header"><h2>1. Download the {cat.title.toLowerCase()} template</h2></div>
        <div className="card-body stack">
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button className="btn btn-primary" onClick={() => download(`/imports/templates/${cat.key}`, { format: 'xlsx' }, `${cat.key}-template.xlsx`).catch((e) => toast(e.message, 'error'))}>Download Excel template</button>
            <button className="btn" onClick={() => download(`/imports/templates/${cat.key}`, { format: 'csv' }, `${cat.key}-template.csv`).catch((e) => toast(e.message, 'error'))}>Download CSV template</button>
          </div>
          <details>
            <summary style={{ cursor: 'pointer' }}>Columns ({cat.columns.filter((c) => c.required).length} required)</summary>
            <div className="table-wrap"><table className="table"><thead><tr><th>Column</th><th>Required</th><th>Description</th></tr></thead>
              <tbody>{cat.columns.map((c) => <tr key={c.header}><td>{c.header}</td><td>{c.required ? 'Yes' : 'No'}</td><td>{c.help}</td></tr>)}</tbody></table></div>
          </details>
          {cat.notes.map((n) => <div key={n} className="muted" style={{ fontSize: 13 }}>• {n}</div>)}
        </div>
      </div>

      <div className="card">
        <div className="card-header"><h2>2. Upload the completed file</h2><span className="muted" style={{ fontSize: 12 }}>.xlsx or .csv (UTF-8) · max {limits.max_file_mb} MB · {num(limits.max_rows)} rows</span></div>
        <div className="card-body">
          <div className={`dropzone${drag ? ' over' : ''}`} onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
            onClick={() => input.current?.click()} role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && input.current?.click()}>
            <strong>Drop the file here or click to choose</strong>
            <span className="muted">Nothing is saved until you review the preview and confirm.</span>
            <input ref={input} type="file" accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv" hidden aria-label="Import file"
              data-testid="import-file" onChange={(e) => { pick(e.target.files); e.target.value = ''; }} />
          </div>
          {progress !== null && (
            <div style={{ marginTop: 12 }} aria-live="polite">
              <div className="progress"><div style={{ width: `${Math.round(progress * 100)}%` }} /></div>
              <div className="muted" style={{ fontSize: 12 }}>{progress < 1 ? `Uploading… ${Math.round(progress * 100)}%` : 'Checking every row…'}</div>
            </div>
          )}
          {error && <div style={{ marginTop: 12 }}><FormError error={error} /></div>}
        </div>
      </div>

      {batch && (
        <div className="card" data-testid="validation-result">
          <div className="card-header"><h2>3. {done ? 'Import result' : 'Validation and preview'}</h2><Badge value={humanize(batch.status)} tone={STATUS_TONE[batch.status]} /></div>
          <div className="card-body stack">
            <div className="muted" style={{ fontSize: 13 }}>{batch.filename} · {batch.file_format.toUpperCase()} · uploaded {dateTime(batch.created_at)}</div>
            {s.same_file_imported_before && !done && <div className="alert warn">This exact file was already imported on {dateTime(s.same_file_imported_before.at)}. Existing records are detected below; use “Skip duplicates” to avoid errors.</div>}
            <div className="grid grid-4">
              <Stat label="Rows in file" value={num(s.total_rows)} sub={cat.key === 'sale' || cat.key === 'purchase' ? `${s.records} invoice(s)` : undefined} />
              <Stat label="Valid rows" value={num(s.valid_rows)} sub={`${s.new_records} new · ${s.existing_records} already exist`} />
              <Stat label="Invalid rows" value={num(s.invalid_rows)} tone={s.invalid_rows ? 'neg' : undefined} sub={`${s.errors} error(s) · ${s.warnings} warning(s)`} />
              <Stat label="Already in the system" value={num(s.duplicate_rows)} sub="Skipped, updated or rejected depending on the mode" />
            </div>
            <Impact cat={cat.key} s={s} />
            <Issues batch={batch} />
            <Preview cat={cat.key} batch={batch} />
            {!done && (
              <div className="card" style={{ background: 'var(--surface-2)' }}>
                <div className="card-body stack">
                  <strong>4. Choose how to import</strong>
                  <div className="stack" role="radiogroup" aria-label="Import mode">
                    {cat.modes.map((m) => {
                      const disabled = m.key === 'update' && !cat.can_update;
                      return (
                        <label key={m.key} className="mode-option" style={{ opacity: disabled ? 0.5 : 1 }}>
                          <input type="radio" name="mode" value={m.key} checked={mode === m.key} disabled={disabled} onChange={() => setMode(m.key)} />
                          <span><strong>{MODE_LABEL[m.key]}</strong><br /><span className="muted" style={{ fontSize: 13 }}>{m.description.split(': ').slice(1).join(': ')}{disabled ? ' (you do not have update permission)' : ''}</span></span>
                        </label>
                      );
                    })}
                  </div>
                  <div className="muted" style={{ fontSize: 13 }} data-testid="mode-outcome">{outcomeText(mode, s)}</div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button className="btn btn-primary" disabled={run.isPending || (s.new_records + (mode === 'update' ? s.existing_records : 0) === 0 && mode !== 'strict')} onClick={() => run.mutate()}>
                      {run.isPending ? 'Importing…' : 'Confirm import'}
                    </button>
                    <button className="btn" onClick={() => { setBatch(null); input.current?.click(); }}>Upload a corrected file</button>
                  </div>
                </div>
              </div>
            )}
            {done && <ResultView batch={batch} />}
          </div>
        </div>
      )}
    </div>
  );
}

function outcomeText(mode: string, s: any): string {
  const inv = s.invalid_records ? ` ${s.invalid_records} invalid record(s) will not be imported (see errors).` : '';
  switch (mode) {
    case 'create': return `${s.new_records} new record(s) will be created; ${s.existing_records} existing record(s) will be reported as errors.${inv}`;
    case 'skip_duplicates': return `${s.new_records} new record(s) will be created; ${s.existing_records} existing record(s) will be skipped.${inv}`;
    case 'update': return `${s.new_records} new record(s) will be created and ${s.existing_records} existing record(s) updated (changes are audit-logged).${inv}`;
    default: return s.invalid_records || s.existing_records ? 'Strict mode: the file has invalid or existing records, so NOTHING will be imported.' : `All ${s.new_records} record(s) are valid and new; they will be imported together.`;
  }
}

function Impact({ cat, s }: { cat: Category; s: any }) {
  const f = s.financial;
  return (
    <div className="grid grid-2">
      {f && (
        <div className="card"><div className="card-body">
          <strong>Financial impact (new records)</strong>
          {cat === 'revenue' || cat === 'expense' ? (
            <>
              <div style={{ fontSize: 22, fontWeight: 700, margin: '6px 0' }} data-testid="impact-amount">{money(f.new_amount)}</div>
              {f.account_impact_new.map((a: any) => <div key={a.account} className="muted" style={{ fontSize: 13 }}>{a.account}: {Number(a.change) >= 0 ? '+' : ''}{money(a.change)}</div>)}
              {Number(f.existing_amount) > 0 && <div className="muted" style={{ fontSize: 13 }}>Existing records in file: {money(f.existing_amount)}</div>}
            </>
          ) : (
            <>
              <div style={{ fontSize: 22, fontWeight: 700, margin: '6px 0' }} data-testid="impact-amount">{money(f.new_total)}</div>
              <div className="muted" style={{ fontSize: 13 }}>Paid {money(f.paid_total)} → {f.posted_to_ledger_as}; unpaid {money(f.unpaid_total)} → {f.unpaid_goes_to}.{cat === 'sale' ? ` Discounts ${money(f.discount_total)}.` : ''}</div>
            </>
          )}
          {(s.new_customers?.length > 0 || s.new_suppliers?.length > 0) && <div className="muted" style={{ fontSize: 13, marginTop: 6 }}>New {s.new_customers ? 'customers' : 'suppliers'} to create: {(s.new_customers ?? s.new_suppliers).join(', ')}</div>}
        </div></div>
      )}
      {s.inventory && (
        <div className="card"><div className="card-body">
          <strong>Inventory impact</strong>
          {s.inventory.length === 0 ? <div className="muted">No stock changes.</div> : (
            <div className="table-wrap"><table className="table"><thead><tr><th>SKU</th><th>Product</th><th className="num">Now</th><th className="num">Change</th><th className="num">After</th></tr></thead>
              <tbody>{s.inventory.map((i: any) => <tr key={i.sku}><td>{i.sku}</td><td>{i.name}</td><td className="num">{i.current == null ? '—' : num(i.current)}</td>
                <td className="num">{Number(i.change) > 0 ? '+' : ''}{num(i.change)}</td><td className="num">{i.resulting == null ? num(i.change) : num(i.resulting)}</td></tr>)}</tbody></table></div>
          )}
          {s.stock_value_new && <div className="muted" style={{ fontSize: 13 }}>Opening stock value: {money(s.stock_value_new)}</div>}
          {s.new_categories?.length > 0 && <div className="muted" style={{ fontSize: 13 }}>New categories: {s.new_categories.join(', ')}</div>}
        </div></div>
      )}
    </div>
  );
}

function Issues({ batch }: { batch: any }) {
  const [only, setOnly] = useState<'all' | 'error' | 'warning'>('all');
  const toast = useToast();
  const issues: any[] = batch.issues ?? [];
  if (!issues.length) return <div className="alert success" data-testid="no-issues">No errors or warnings: every row passed validation.</div>;
  const shown = issues.filter((i) => only === 'all' || i.severity === only);
  const cols: Column<any>[] = [
    { key: 'row', header: 'Row', render: (i) => i.row ?? 'File', sortValue: (i) => i.row ?? 0 },
    { key: 'column', header: 'Column', render: (i) => i.column ?? '—' },
    { key: 'sev', header: 'Severity', render: (i) => <Badge value={i.severity} tone={i.severity === 'error' ? 'red' : 'amber'} /> },
    { key: 'msg', header: 'Message', render: (i) => i.message },
  ];
  return (
    <div className="card" data-testid="issues">
      <div className="card-header"><h2 style={{ fontSize: 15 }}>Row-level issues</h2>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <select className="input" aria-label="Filter issues" value={only} onChange={(e) => setOnly(e.target.value as any)}>
            <option value="all">All ({issues.length})</option><option value="error">Errors</option><option value="warning">Warnings</option>
          </select>
          <button className="btn btn-sm" onClick={() => download(`/imports/batches/${batch.id}/errors`, { format: 'xlsx' }, 'import-errors.xlsx').catch((e) => toast(e.message, 'error'))}>Download error report</button>
        </div>
      </div>
      <DataTable rows={shown} columns={cols} pageSize={20} rowKey={(_, i) => String(i)} />
    </div>
  );
}

function previewColumns(cat: Category): Column<any>[] {
  const status: Column<any> = { key: 'status', header: 'Status', render: (r) => <Badge value={r.status === 'existing' ? 'already exists' : r.status} tone={STATUS_TONE[r.status]} />, sortValue: (r) => r.status };
  const rows: Column<any> = { key: 'rows', header: 'Row(s)', render: (r) => r.rows.join(', '), sortValue: (r) => r.rows[0] };
  const f = (k: string, h: string, fmt?: (v: any) => any, numeric = false): Column<any> => ({ key: k, header: h, numeric, render: (r) => (r.fields ? (fmt ? fmt(r.fields[k]) : r.fields[k] ?? '—') : '—') });
  if (cat === 'revenue' || cat === 'expense')
    return [rows, { key: 'label', header: 'Reference', render: (r) => r.label }, f('txn_date', 'Date', date), f('category', 'Category', humanize), f('business_unit', 'Business unit'), f('account', 'Account'), f('party_name', cat === 'revenue' ? 'Customer' : 'Supplier'), f('amount', 'Amount', money, true), status];
  if (cat === 'product')
    return [rows, { key: 'label', header: 'SKU', render: (r) => r.label }, f('name', 'Name'), f('unit', 'Unit'), f('purchase_price', 'Purchase', money, true), f('selling_price', 'Selling', money, true), f('initial_stock', 'Opening stock', (v) => (v == null ? '—' : num(v)), true), status];
  return [rows, { key: 'label', header: cat === 'sale' ? 'Invoice' : 'Purchase order', render: (r) => r.label }, f('date', 'Date', date), f('party_name', cat === 'sale' ? 'Customer' : 'Supplier'),
    { key: 'lines', header: 'Lines', numeric: true, render: (r) => r.fields?.lines.length ?? r.rows.length }, f('payment_status', 'Payment', humanize), f('total', 'Total', money, true), status];
}

function Preview({ cat, batch }: { cat: Category; batch: any }) {
  return (
    <div className="card" data-testid="preview">
      <div className="card-header"><h2 style={{ fontSize: 15 }}>Data preview</h2>{batch.records_truncated && <span className="muted" style={{ fontSize: 12 }}>first 500 records shown</span>}</div>
      <DataTable rows={batch.records} columns={previewColumns(cat)} pageSize={15} rowKey={(r: any) => `${r.label}-${r.rows[0]}`} />
    </div>
  );
}

function ResultView({ batch }: { batch: any }) {
  const r = batch.result ?? {};
  const failed = (r.records ?? []).filter((x: any) => x.outcome === 'failed' || x.outcome === 'skipped');
  return (
    <div className="stack" data-testid="import-result">
      <div className={`alert ${batch.status === 'completed' ? 'success' : batch.status === 'partially_completed' ? 'warn' : 'error'}`}>
        {r.message ?? `${humanize(batch.status)} (${MODE_LABEL[batch.mode] ?? batch.mode}).`}
      </div>
      <div className="grid grid-4">
        <Stat label="Created" value={num(batch.created_count)} tone="pos" />
        <Stat label="Updated" value={num(batch.updated_count)} />
        <Stat label="Skipped (already existed)" value={num(batch.skipped_count)} />
        <Stat label="Not imported" value={num(batch.failed_count)} tone={batch.failed_count ? 'neg' : undefined} />
      </div>
      {r.created_parties && Object.values(r.created_parties).some((v: any) => v.length) && (
        <div className="muted" style={{ fontSize: 13 }}>Also created: {Object.entries(r.created_parties).filter(([, v]: any) => v.length).map(([k, v]: any) => `${humanize(k)}: ${v.join(', ')}`).join(' · ')}</div>
      )}
      {failed.length > 0 && (
        <details><summary style={{ cursor: 'pointer' }}>Records not imported or skipped ({failed.length})</summary>
          <ul>{failed.slice(0, 200).map((x: any) => <li key={`${x.label}-${x.rows[0]}`}>{x.label} (row {x.rows.join(', ')}): {humanize(x.outcome)} – {x.message}</li>)}</ul></details>
      )}
    </div>
  );
}

/* ---------------- history ---------------- */

function History({ cats }: { cats: Cat[] }) {
  const [category, setCategory] = useState('');
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({ queryKey: ['imports', 'batches', category], queryFn: () => api.get<{ items: any[] }>('/imports/batches', { category, per_page: 100 }) });
  const title = (k: string) => cats.find((c) => c.key === k)?.title ?? k;
  const cols: Column<any>[] = [
    { key: 'when', header: 'Uploaded', render: (b) => dateTime(b.created_at), sortValue: (b) => b.created_at },
    { key: 'cat', header: 'Type', render: (b) => title(b.category), sortValue: (b) => b.category },
    { key: 'file', header: 'File', render: (b) => b.filename },
    { key: 'user', header: 'By', render: (b) => b.uploaded_by_name ?? '—' },
    { key: 'status', header: 'Status', render: (b) => <Badge value={humanize(b.status)} tone={STATUS_TONE[b.status]} />, sortValue: (b) => b.status },
    { key: 'rows', header: 'Rows', numeric: true, render: (b) => num(b.total_rows) },
    { key: 'res', header: 'Created / updated / skipped / not imported', render: (b) => (b.status === 'validated' ? 'not confirmed' : `${b.created_count} / ${b.updated_count} / ${b.skipped_count} / ${b.failed_count}`) },
  ];
  return (
    <div className="card" data-testid="import-history">
      <div className="card-header"><h2>Import history</h2>
        <select className="input" aria-label="Filter by type" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All types</option>{cats.filter((c) => c.allowed).map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}
        </select>
      </div>
      {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : q.data!.items.length ? (
        <DataTable rows={q.data!.items} columns={cols} onRowClick={(b) => setOpen(b.id)} />
      ) : <Empty title="No imports yet" />}
      {open && <BatchModal id={open} title={title} onClose={() => setOpen(null)} />}
    </div>
  );
}

function BatchModal({ id, title, onClose }: { id: string; title: (k: string) => string; onClose: () => void }) {
  const q = useQuery({ queryKey: ['imports', 'batch', id], queryFn: () => api.get<any>(`/imports/batches/${id}`) });
  return (
    <Modal title={q.data ? `${title(q.data.category)} import – ${q.data.filename}` : 'Import batch'} onClose={onClose} wide>
      {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} /> : (
        <div className="stack">
          <div className="muted" style={{ fontSize: 13 }}>Batch {q.data.id} · {humanize(q.data.status)} · mode {MODE_LABEL[q.data.mode] ?? '—'} · uploaded {dateTime(q.data.created_at)}{q.data.executed_at ? ` · imported ${dateTime(q.data.executed_at)}` : ''}</div>
          <div className="grid grid-4">
            <Stat label="Rows" value={num(q.data.total_rows)} sub={`${q.data.valid_rows} valid · ${q.data.invalid_rows} invalid`} />
            <Stat label="Created" value={num(q.data.created_count)} />
            <Stat label="Updated / skipped" value={`${q.data.updated_count} / ${q.data.skipped_count}`} />
            <Stat label="Not imported" value={num(q.data.failed_count)} />
          </div>
          <Issues batch={q.data} />
          {q.data.result && <ResultView batch={q.data} />}
        </div>
      )}
    </Modal>
  );
}
