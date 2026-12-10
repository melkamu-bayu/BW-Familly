import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, download, upload } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAction } from '../lib/hooks';
import { date, dateTime, humanize, money } from '../lib/format';
import type { BusinessType, VentureAsset, VentureDetail, VentureSummary } from '../lib/types';
import { Badge, ConfirmDialog, DataTable, Empty, ErrorState, Field, FormError, Loading, Modal, PageHeader, Stat, Tabs, useToast } from '../components/ui';

const STATUSES = ['planning', 'active', 'suspended', 'closed'] as const;
const DOC_ACCEPT = '.pdf,.png,.jpg,.jpeg,.docx,.xlsx';

/** Only super admins change ventures; the API enforces the same rule. */
function useCanManage() {
  const { can } = useAuth();
  return can('ventures', 'manage');
}

export default function Ventures() {
  const canManage = useCanManage();
  const [f, setF] = useState({ search: '', type_id: '', status: '' });
  const types = useQuery({ queryKey: ['ventures', 'types'], queryFn: () => api.get<BusinessType[]>('/ventures/types') });
  const list = useQuery({ queryKey: ['ventures', 'list', f], queryFn: () => api.get<VentureSummary[]>('/ventures', { search: f.search || undefined, type_id: f.type_id || undefined, status: f.status || undefined }) });
  const [editing, setEditing] = useState<VentureSummary | 'new' | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [showTypes, setShowTypes] = useState(false);
  const rows = list.data ?? [];
  const totals = useMemo(() => ({
    count: rows.length,
    active: rows.filter((r) => r.status === 'active').length,
    capital: rows.reduce((a, r) => a + (r.initial_capital ?? 0), 0),
    valuation: rows.reduce((a, r) => a + (r.current_valuation ?? 0), 0),
  }), [rows]);

  return (
    <>
      <PageHeader title="Business Ventures" subtitle="All family businesses in one place: gold mining, farming, manufacturing and any new type you add."
        actions={<>
          <button className="btn" onClick={() => setShowTypes(true)}>Business types</button>
          {canManage && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ Add business</button>}
        </>} />
      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <Stat label="Businesses" value={totals.count} sub={`${totals.active} active`} />
        <Stat label="Initial capital" value={money(totals.capital)} />
        <Stat label="Current valuation" value={money(totals.valuation)} />
        <Stat label="Business types" value={types.data?.filter((t) => t.active).length ?? '—'} sub="active" />
      </div>
      <div className="card">
        <div className="filters">
          <Field label="Search">{(id) => <input id={id} className="input" placeholder="Name, location or person" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />}</Field>
          <Field label="Type">{(id) => <select id={id} className="input" value={f.type_id} onChange={(e) => setF({ ...f, type_id: e.target.value })}><option value="">All types</option>{types.data?.map((t) => <option key={t.id} value={t.id}>{t.name}{t.active ? '' : ' (inactive)'}</option>)}</select>}</Field>
          <Field label="Status">{(id) => <select id={id} className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}><option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>}</Field>
        </div>
        {list.isLoading ? <Loading /> : list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : !rows.length ? <Empty title="No businesses match">{canManage && 'Use “Add business” to register one.'}</Empty> : (
          <DataTable rows={rows} rowKey={(r) => r.id} onRowClick={(r) => setOpenId(r.id)} columns={[
            { key: 'n', header: 'Business', render: (v) => <strong>{v.name}</strong>, sortValue: (v) => v.name },
            { key: 't', header: 'Type', render: (v) => v.business_type ?? '—', sortValue: (v) => v.business_type ?? '' },
            { key: 'l', header: 'Location', render: (v) => v.location ?? '—', sortValue: (v) => v.location ?? '' },
            { key: 'p', header: 'Responsible', render: (v) => v.responsible_person ?? '—' },
            { key: 'a', header: 'Assets', render: (v) => v.asset_count, sortValue: (v) => v.asset_count },
            { key: 'c', header: 'Valuation', render: (v) => (v.current_valuation == null ? '—' : money(v.current_valuation)), sortValue: (v) => v.current_valuation ?? 0 },
            { key: 's', header: 'Status', render: (v) => <Badge value={v.status} />, sortValue: (v) => v.status },
          ]} />
        )}
      </div>
      {editing && <VentureForm venture={editing === 'new' ? undefined : editing} types={types.data ?? []} onClose={() => setEditing(null)} onSaved={(id) => { setEditing(null); setOpenId(id); }} />}
      {openId && <VentureDetailModal id={openId} types={types.data ?? []} onClose={() => setOpenId(null)} />}
      {showTypes && <TypesModal types={types.data ?? []} onClose={() => setShowTypes(false)} />}
    </>
  );
}

/* ---------------- business types ---------------- */

function TypesModal({ types, onClose }: { types: BusinessType[]; onClose: () => void }) {
  const canManage = useCanManage();
  const [editing, setEditing] = useState<BusinessType | 'new' | null>(null);
  const toggle = useAction((t: BusinessType) => api.patch(`/ventures/types/${t.id}`, { active: !t.active }), { success: 'Business type updated', invalidate: [['ventures']] });
  return (
    <Modal wide title="Business types" onClose={onClose}>
      <p className="muted" style={{ marginTop: 0 }}>Types are data, not code: add or rename them here at any time. Deactivated types stay on existing businesses but cannot be chosen for new ones.</p>
      {canManage && <div style={{ marginBottom: 10 }}><button className="btn btn-primary btn-sm" onClick={() => setEditing('new')}>+ Add type</button></div>}
      <FormError error={errorText(toggle.error)} />
      <DataTable rows={types} rowKey={(t) => t.id} columns={[
        { key: 'n', header: 'Name', render: (t) => <strong>{t.name}</strong>, sortValue: (t) => t.name },
        { key: 'd', header: 'Description', render: (t) => <span className="muted">{t.description ?? '—'}</span> },
        { key: 'c', header: 'Businesses', render: (t) => t.venture_count, sortValue: (t) => t.venture_count },
        { key: 's', header: 'Status', render: (t) => <Badge value={t.active ? 'active' : 'inactive'} /> },
        { key: 'a', header: '', render: (t) => canManage && (
          <div className="row-actions">
            <button className="btn btn-sm" onClick={() => setEditing(t)}>Edit</button>
            <button className="btn btn-sm" disabled={toggle.isPending} onClick={() => toggle.mutate(t)}>{t.active ? 'Deactivate' : 'Activate'}</button>
          </div>
        ) },
      ]} />
      {editing && <TypeForm type={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
    </Modal>
  );
}

function TypeForm({ type, onClose }: { type?: BusinessType; onClose: () => void }) {
  const [f, setF] = useState({ name: type?.name ?? '', description: type?.description ?? '', sort_order: String(type?.sort_order ?? 100) });
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => (type ? api.patch(`/ventures/types/${type.id}`, body) : api.post('/ventures/types', body)), { success: type ? 'Business type updated' : 'Business type added', invalidate: [['ventures']] });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (f.name.trim().length < 2) return setErr('Name must have at least 2 characters');
    setErr(null);
    save.mutate({ name: f.name.trim(), description: f.description.trim() || null, sort_order: Number(f.sort_order) || 100 }, { onSuccess: onClose });
  }
  return (
    <Modal title={type ? `Edit ${type.name}` : 'Add business type'} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="type-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="type-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Name" full>{(id) => <input id={id} className="input" maxLength={100} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        <Field label="Description" full>{(id) => <textarea id={id} className="input" rows={3} maxLength={2000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />}</Field>
        <Field label="Sort order" hint="Lower numbers are listed first">{(id) => <input id={id} className="input" type="number" min={0} max={10000} value={f.sort_order} onChange={(e) => setF({ ...f, sort_order: e.target.value })} />}</Field>
      </form>
    </Modal>
  );
}

/* ---------------- venture form ---------------- */

function VentureForm({ venture, types, onClose, onSaved }: { venture?: VentureSummary | VentureDetail; types: BusinessType[]; onClose: () => void; onSaved: (id: string) => void }) {
  const detail = venture as VentureDetail | undefined;
  const [f, setF] = useState({
    name: venture?.name ?? '', business_type_id: venture?.business_type_id ?? (types.find((t) => t.active)?.id ?? ''),
    description: detail?.description ?? '', location: venture?.location ?? '', responsible_person: venture?.responsible_person ?? '',
    start_date: venture?.start_date ?? '', initial_capital: venture?.initial_capital?.toString() ?? '', current_valuation: venture?.current_valuation?.toString() ?? '',
    status: venture?.status ?? 'active', notes: detail?.notes ?? '',
  });
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => (venture ? api.patch<VentureDetail>(`/ventures/${venture.id}`, body) : api.post<VentureDetail>('/ventures', body)),
    { success: venture ? 'Business updated' : 'Business added', invalidate: [['ventures']] });
  const set = (k: keyof typeof f, v: string) => setF({ ...f, [k]: v });
  const amount = (v: string) => (v.trim() === '' ? null : v.trim());
  function submit(e: FormEvent) {
    e.preventDefault();
    if (f.name.trim().length < 2) return setErr('Business name is required');
    if (!f.business_type_id) return setErr('Choose a business type');
    for (const k of ['initial_capital', 'current_valuation'] as const) {
      if (f[k].trim() && !/^\d+(\.\d{1,2})?$/.test(f[k].trim())) return setErr(`${humanize(k)} must be a positive amount with at most two decimals`);
    }
    setErr(null);
    save.mutate({
      name: f.name.trim(), business_type_id: f.business_type_id, description: f.description.trim() || null, location: f.location.trim() || null,
      responsible_person: f.responsible_person.trim() || null, start_date: f.start_date || null, initial_capital: amount(f.initial_capital),
      current_valuation: amount(f.current_valuation), status: f.status, notes: f.notes.trim() || null,
    }, { onSuccess: (r) => onSaved(r.id) });
  }
  const choosable = types.filter((t) => t.active || t.id === venture?.business_type_id);
  return (
    <Modal wide title={venture ? `Edit ${venture.name}` : 'Add business'} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="venture-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="venture-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Business name">{(id) => <input id={id} className="input" maxLength={150} value={f.name} onChange={(e) => set('name', e.target.value)} />}</Field>
        <Field label="Business type">{(id) => <select id={id} className="input" value={f.business_type_id} onChange={(e) => set('business_type_id', e.target.value)}><option value="">Choose…</option>{choosable.map((t) => <option key={t.id} value={t.id}>{t.name}{t.active ? '' : ' (inactive)'}</option>)}</select>}</Field>
        <Field label="Location">{(id) => <input id={id} className="input" maxLength={200} value={f.location} onChange={(e) => set('location', e.target.value)} />}</Field>
        <Field label="Responsible person">{(id) => <input id={id} className="input" maxLength={150} value={f.responsible_person} onChange={(e) => set('responsible_person', e.target.value)} />}</Field>
        <Field label="Start date">{(id) => <input id={id} className="input" type="date" value={f.start_date} onChange={(e) => set('start_date', e.target.value)} />}</Field>
        <Field label="Status">{(id) => <select id={id} className="input" value={f.status} onChange={(e) => set('status', e.target.value)}>{STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>}</Field>
        <Field label="Initial capital (ETB)">{(id) => <input id={id} className="input" inputMode="decimal" value={f.initial_capital} onChange={(e) => set('initial_capital', e.target.value)} />}</Field>
        <Field label="Current valuation (ETB)">{(id) => <input id={id} className="input" inputMode="decimal" value={f.current_valuation} onChange={(e) => set('current_valuation', e.target.value)} />}</Field>
        <Field label="Description" full>{(id) => <textarea id={id} className="input" rows={3} maxLength={5000} value={f.description} onChange={(e) => set('description', e.target.value)} />}</Field>
        <Field label="Notes" full>{(id) => <textarea id={id} className="input" rows={2} maxLength={5000} value={f.notes} onChange={(e) => set('notes', e.target.value)} />}</Field>
      </form>
    </Modal>
  );
}

/* ---------------- venture detail ---------------- */

type DetailTab = 'overview' | 'assets' | 'history' | 'documents';

function VentureDetailModal({ id, types, onClose }: { id: string; types: BusinessType[]; onClose: () => void }) {
  const canManage = useCanManage();
  const q = useQuery({ queryKey: ['ventures', 'detail', id], queryFn: () => api.get<VentureDetail>(`/ventures/${id}`) });
  const [tab, setTab] = useState<DetailTab>('overview');
  const [editing, setEditing] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const [removing, setRemoving] = useState<VentureAsset | null>(null);
  const v = q.data;
  return (
    <Modal wide title={v ? v.name : 'Business'} onClose={onClose}>
      {q.isLoading ? <Loading /> : q.isError || !v ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
            <Badge value={v.business_type} tone="blue" /> <Badge value={v.status} />
            <span style={{ flex: 1 }} />
            {canManage && <button className="btn btn-sm" onClick={() => setEditing(true)}>Edit business</button>}
          </div>
          <Tabs<DetailTab> value={tab} onChange={setTab} tabs={[
            { id: 'overview', label: 'Overview' }, { id: 'assets', label: `Assets (${v.assets.length})` },
            { id: 'history', label: 'Assignment history' }, { id: 'documents', label: `Documents (${v.documents.length})` },
          ]} />
          <div style={{ marginTop: 12 }}>
            {tab === 'overview' && (
              <>
                <div className="grid grid-3" style={{ marginBottom: 12 }}>
                  <Stat label="Revenue" value={money(v.finance.revenue)} />
                  <Stat label="Expenses" value={money(v.finance.expenses)} />
                  <Stat label="Net" value={money(v.finance.net)} tone={v.finance.net >= 0 ? 'pos' : 'neg'} />
                </div>
                <dl className="kv">
                  <dt>Location</dt><dd>{v.location ?? '—'}</dd>
                  <dt>Responsible person</dt><dd>{v.responsible_person ?? '—'}</dd>
                  <dt>Start date</dt><dd>{date(v.start_date)}</dd>
                  <dt>Initial capital</dt><dd>{v.initial_capital == null ? '—' : money(v.initial_capital)}</dd>
                  <dt>Current valuation</dt><dd>{v.current_valuation == null ? '—' : money(v.current_valuation)}</dd>
                  <dt>Description</dt><dd style={{ whiteSpace: 'pre-wrap' }}>{v.description ?? '—'}</dd>
                  <dt>Notes</dt><dd style={{ whiteSpace: 'pre-wrap' }}>{v.notes ?? '—'}</dd>
                  <dt>Created</dt><dd>{dateTime(v.created_at)}{v.created_by ? ` by ${v.created_by}` : ''}</dd>
                </dl>
                <p className="muted" style={{ fontSize: 12 }}>{v.finance.basis}. Record revenue and expenses for this business under Revenue &amp; Expenses.</p>
                {v.legacy_ledger && (
                  <div style={{ marginTop: 12 }}>
                    <h3 style={{ margin: '0 0 6px' }}>Historical project ledger (read-only)</h3>
                    <p className="muted" style={{ fontSize: 12, marginTop: 0 }}>{v.legacy_ledger.note}</p>
                    <DataTable rows={v.legacy_ledger.entries} rowKey={(e) => e.id} columns={[
                      { key: 'd', header: 'Date', render: (e) => date(e.txn_date), sortValue: (e) => e.txn_date },
                      { key: 't', header: 'Type', render: (e) => humanize(e.txn_type), sortValue: (e) => e.txn_type },
                      { key: 'c', header: 'Category', render: (e) => humanize(e.category) || '—' },
                      { key: 'a', header: 'Amount', render: (e) => money(e.amount), sortValue: (e) => e.amount },
                    ]} />
                  </div>
                )}
              </>
            )}
            {tab === 'assets' && (
              <>
                {canManage && v.status !== 'closed' && <div style={{ marginBottom: 10 }}><button className="btn btn-primary btn-sm" onClick={() => setAssigning(true)}>+ Assign existing assets</button> <Link className="btn btn-sm" to="/vehicles" onClick={onClose}>Register a new asset</Link></div>}
                {!v.assets.length ? <Empty title="No assets assigned yet" /> : (
                  <DataTable rows={v.assets} rowKey={(a) => a.assignment_id ?? a.asset_id} columns={[
                    { key: 'n', header: 'Asset', render: (a) => <strong>{a.name}</strong>, sortValue: (a) => a.name },
                    { key: 'c', header: 'Category', render: (a) => a.category ?? '—', sortValue: (a) => a.category ?? '' },
                    { key: 'i', header: 'Plate / address', render: (a) => a.identifier ?? '—' },
                    { key: 's', header: 'Status', render: (a) => <Badge value={a.status} /> },
                    { key: 'd', header: 'Assigned', render: (a) => `${date(a.assigned_at)}${a.assigned_by ? ` · ${a.assigned_by}` : ''}` },
                    { key: 'x', header: '', render: (a) => canManage && <button className="btn btn-sm" onClick={() => setRemoving(a)}>Remove</button> },
                  ]} />
                )}
              </>
            )}
            {tab === 'history' && (!v.asset_history.length ? <Empty title="No earlier assignments" /> : (
              <DataTable rows={v.asset_history} rowKey={(a) => a.assignment_id ?? a.asset_id} columns={[
                { key: 'n', header: 'Asset', render: (a) => a.name },
                { key: 'f', header: 'Assigned', render: (a) => `${date(a.assigned_at)}${a.assigned_by ? ` · ${a.assigned_by}` : ''}` },
                { key: 't', header: 'Ended', render: (a) => `${date(a.unassigned_at)}${a.unassigned_by ? ` · ${a.unassigned_by}` : ''}` },
                { key: 'r', header: 'Reason', render: (a) => <Badge value={a.end_reason} tone={a.end_reason === 'transferred' ? 'blue' : ''} /> },
                { key: 'o', header: 'Note', render: (a) => <span className="muted">{a.note ?? ''}</span> },
              ]} />
            ))}
            {tab === 'documents' && <Documents venture={v} />}
          </div>
        </>
      )}
      {editing && v && <VentureForm venture={v} types={types} onClose={() => setEditing(false)} onSaved={() => setEditing(false)} />}
      {assigning && v && <AssignAssets venture={v} onClose={() => setAssigning(false)} />}
      {removing && v && <RemoveAsset venture={v} asset={removing} onClose={() => setRemoving(null)} />}
    </Modal>
  );
}

function RemoveAsset({ venture, asset, onClose }: { venture: VentureDetail; asset: VentureAsset; onClose: () => void }) {
  const [note, setNote] = useState('');
  const remove = useAction(() => api.del(`/ventures/${venture.id}/assets/${asset.asset_id}`, undefined, { note: note.trim() || undefined }),
    { success: 'Asset removed from this business (the asset record is kept)', invalidate: [['ventures']] });
  return (
    <ConfirmDialog title={`Remove ${asset.name}?`} confirmLabel="Remove from business" danger busy={remove.isPending} onCancel={onClose}
      onConfirm={() => remove.mutate(undefined, { onSuccess: onClose })}
      message={<>
        <p style={{ marginTop: 0 }}><strong>{asset.name}</strong> will no longer belong to <strong>{venture.name}</strong>. The asset itself, its transactions and this assignment's history are kept.</p>
        <FormError error={errorText(remove.error)} />
        <Field label="Reason (optional)">{(id) => <input id={id} className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </>} />
  );
}

function AssignAssets({ venture, onClose }: { venture: VentureDetail; onClose: () => void }) {
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [note, setNote] = useState('');
  const [confirmTransfer, setConfirmTransfer] = useState(false);
  const avail = useQuery({ queryKey: ['ventures', 'available', search, category], queryFn: () => api.get<{ items: VentureAsset[]; categories: { code: string; name: string }[] }>('/ventures/assets/available', { search: search || undefined, category: category || undefined }) });
  const items = (avail.data?.items ?? []).filter((a) => a.current_venture?.venture_id !== venture.id);
  const pickedItems = items.filter((a) => picked.has(a.asset_id));
  const moving = pickedItems.filter((a) => a.current_venture);
  const toast = useToast();
  const assign = useAction((transfer: boolean) => api.post<{ assigned: string[]; transferred: string[] }>(`/ventures/${venture.id}/assets`, { asset_ids: [...picked], note: note.trim() || null, transfer }),
    { invalidate: [['ventures']] });
  function go(transfer: boolean) {
    assign.mutate(transfer, {
      onSuccess: (r) => { toast(`${r.assigned.length} assigned${r.transferred.length ? `, ${r.transferred.length} transferred` : ''}`, 'success'); onClose(); },
    });
  }
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return (
    <Modal wide title={`Assign assets to ${venture.name}`} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={!picked.size || assign.isPending} onClick={() => (moving.length ? setConfirmTransfer(true) : go(false))}>Assign {picked.size || ''}</button></>}>
      <p className="muted" style={{ marginTop: 0 }}>Choose assets that are already registered. Nothing is copied: each asset keeps its own record and history.</p>
      <FormError error={errorText(assign.error)} />
      <div className="filters">
        <Field label="Search">{(id) => <input id={id} className="input" placeholder="Asset name" value={search} onChange={(e) => setSearch(e.target.value)} />}</Field>
        <Field label="Category">{(id) => <select id={id} className="input" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All</option>{avail.data?.categories.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>}</Field>
        <Field label="Note (optional)">{(id) => <input id={id} className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </div>
      {avail.isLoading ? <Loading /> : avail.isError ? <ErrorState error={avail.error} /> : !items.length ? <Empty title="No other assets found" /> : (
        <DataTable rows={items} rowKey={(a) => a.asset_id} onRowClick={(a) => toggle(a.asset_id)} columns={[
          { key: 'p', header: '', render: (a) => <input type="checkbox" aria-label={`Select ${a.name}`} checked={picked.has(a.asset_id)} onChange={() => toggle(a.asset_id)} onClick={(e) => e.stopPropagation()} /> },
          { key: 'n', header: 'Asset', render: (a) => <strong>{a.name}</strong>, sortValue: (a) => a.name },
          { key: 'c', header: 'Category', render: (a) => a.category ?? '—', sortValue: (a) => a.category ?? '' },
          { key: 'i', header: 'Plate / address', render: (a) => a.identifier ?? '—' },
          { key: 'b', header: 'Current business', render: (a) => a.current_venture ? <Badge value={a.current_venture.venture_name} tone="amber" /> : <span className="muted">Unassigned</span> },
        ]} />
      )}
      {confirmTransfer && (
        <ConfirmDialog title="Transfer assets between businesses?" confirmLabel="Transfer" busy={assign.isPending} onCancel={() => setConfirmTransfer(false)} onConfirm={() => go(true)}
          message={<><p style={{ marginTop: 0 }}>These assets currently belong to another business and will be moved to <strong>{venture.name}</strong>. The earlier assignment stays in the history.</p>
            <ul>{moving.map((a) => <li key={a.asset_id}>{a.name} — from {a.current_venture?.venture_name}</li>)}</ul></>} />
      )}
    </Modal>
  );
}

function Documents({ venture }: { venture: VentureDetail }) {
  const canManage = useCanManage();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<VentureDetail['documents'][number] | null>(null);
  const remove = useAction((docId: string) => api.del(`/ventures/${venture.id}/documents/${docId}`), { success: 'Document removed', invalidate: [['ventures']] });
  const [file, setFile] = useState<File | null>(null);
  const refresh = useAction(async () => undefined, { invalidate: [['ventures']] });
  async function send() {
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) return toast('Documents can be at most 10 MB', 'error');
    setBusy(true);
    try {
      await upload(`/ventures/${venture.id}/documents`, file);
      toast('Document uploaded', 'success');
      setFile(null);
      refresh.mutate(undefined);
    } catch (e) {
      toast(errorText(e) ?? 'Upload failed', 'error');
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {canManage && (
        <div className="filters" style={{ alignItems: 'flex-end' }}>
          <Field label="Upload a document" hint="PDF, PNG, JPG, DOCX or XLSX, up to 10 MB">{(id) => <input id={id} type="file" accept={DOC_ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />}</Field>
          <button className="btn btn-primary btn-sm" disabled={!file || busy} onClick={send}>{busy ? <span className="spinner" /> : 'Upload'}</button>
        </div>
      )}
      {!venture.documents.length ? <Empty title="No documents yet" /> : (
        <DataTable rows={venture.documents} rowKey={(d) => d.id} columns={[
          { key: 'n', header: 'File', render: (d) => <strong>{d.filename}</strong>, sortValue: (d) => d.filename },
          { key: 's', header: 'Size', render: (d) => `${Math.max(1, Math.round(d.size_bytes / 1024))} KB` },
          { key: 'u', header: 'Uploaded', render: (d) => `${dateTime(d.uploaded_at)}${d.uploaded_by ? ` · ${d.uploaded_by}` : ''}` },
          { key: 'a', header: '', render: (d) => (
            <div className="row-actions">
              <button className="btn btn-sm" onClick={() => download(`/ventures/${venture.id}/documents/${d.id}`, {}, d.filename).catch((e) => toast(errorText(e) ?? 'Download failed', 'error'))}>Download</button>
              {canManage && <button className="btn btn-sm" onClick={() => setRemoving(d)}>Remove</button>}
            </div>
          ) },
        ]} />
      )}
      {removing && <ConfirmDialog title={`Remove ${removing.filename}?`} message="The document is hidden from this business. The removal is recorded in the audit trail." confirmLabel="Remove" danger busy={remove.isPending}
        onCancel={() => setRemoving(null)} onConfirm={() => remove.mutate(removing.id, { onSuccess: () => setRemoving(null) })} />}
    </>
  );
}
