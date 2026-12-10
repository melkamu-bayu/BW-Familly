import { useMemo, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAction } from '../lib/hooks';
import { date, money, num, today, validateAmount } from '../lib/format';
import type { MaintenanceRecord, Vehicle, VehicleProfitability } from '../lib/types';
import { Badge, DataTable, Empty, ErrorState, Field, FormError, Loading, Modal, PageHeader, Stat, Tabs } from '../components/ui';

type Cat = 'ALL' | 'VEHICLES' | 'MACHINES' | 'EQUIPMENT' | 'ELECTRONICS' | 'FURNITURE' | 'OTHER_ASSETS';
const STATUSES = ['active', 'maintenance', 'inactive', 'disposed'];

export default function Vehicles() {
  const { can } = useAuth();
  const [cat, setCat] = useState<Cat>('ALL');
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState<Vehicle | 'new' | null>(null);
  const [viewing, setViewing] = useState<Vehicle | null>(null);
  const list = useQuery({
    queryKey: ['vehicles', cat],
    queryFn: () => api.get<Vehicle[]>('/vehicles', { category: cat === 'ALL' ? undefined : cat }),
  });
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (list.data ?? []).filter((v) => !q || [v.name, v.plate_number, v.driver_name, v.model].some((x) => x?.toLowerCase().includes(q)));
  }, [list.data, search]);

  const expiringSoon = (d: string | null) => !!d && new Date(d).getTime() - Date.now() < 30 * 86400000;

  return (
    <>
      <PageHeader
        title="Vehicles, Machines & Equipment"
        subtitle="Vehicles, heavy machines, equipment, electronics, furniture and other assets: status, documents, profitability and maintenance."
        actions={can('vehicles', 'create') && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ Register asset</button>}
      />
      <Tabs tabs={[{ id: 'ALL', label: 'All' }, { id: 'VEHICLES', label: 'Vehicles' }, { id: 'MACHINES', label: 'Machines' }, { id: 'EQUIPMENT', label: 'Equipment' }, { id: 'ELECTRONICS', label: 'Electronics' }, { id: 'FURNITURE', label: 'Furniture' }, { id: 'OTHER_ASSETS', label: 'Other' }]} value={cat} onChange={setCat} />
      <div className="card">
        <div className="filters">
          <Field label="Search">{(id) => <input id={id} className="input" placeholder="Name, plate, driver…" value={search} onChange={(e) => setSearch(e.target.value)} />}</Field>
        </div>
        {list.isLoading ? <Loading /> : list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : (
          <DataTable
            rows={rows}
            onRowClick={setViewing}
            empty="No assets match"
            columns={[
              { key: 'name', header: 'Name', render: (v) => <strong>{v.name}</strong>, sortValue: (v) => v.name },
              { key: 'cat', header: 'Category', render: (v) => v.category_name, sortValue: (v) => v.category_name },
              { key: 'plate', header: 'Plate', render: (v) => v.plate_number ?? '—' },
              { key: 'driver', header: 'Driver/operator', render: (v) => v.driver_name ?? '—' },
              { key: 'status', header: 'Status', render: (v) => <Badge value={v.status} />, sortValue: (v) => v.status },
              { key: 'ins', header: 'Insurance expiry', render: (v) => <span className={expiringSoon(v.insurance_expiry) ? 'neg' : undefined}>{date(v.insurance_expiry)}</span>, sortValue: (v) => v.insurance_expiry },
              { key: 'mileage', header: 'Mileage (km)', numeric: true, render: (v) => num(v.mileage), sortValue: (v) => v.mileage },
            ]}
          />
        )}
      </div>
      {editing && <VehicleForm vehicle={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
      {viewing && (
        <VehicleDetail
          vehicle={viewing}
          onClose={() => setViewing(null)}
          onEdit={can('vehicles', 'update') ? () => { setEditing(viewing); setViewing(null); } : undefined}
        />
      )}
    </>
  );
}

function VehicleForm({ vehicle, onClose }: { vehicle?: Vehicle; onClose: () => void }) {
  const [f, setF] = useState({
    name: vehicle?.name ?? '', category: vehicle?.category_code ?? 'VEHICLES', plate_number: vehicle?.plate_number ?? '',
    vehicle_type: vehicle?.vehicle_type ?? '', manufacturer: vehicle?.manufacturer ?? '', model: vehicle?.model ?? '',
    year: vehicle?.year ? String(vehicle.year) : '', driver_name: vehicle?.driver_name ?? '', mileage: String(vehicle?.mileage ?? 0),
    status: vehicle?.status ?? 'active', insurance_expiry: vehicle?.insurance_expiry ?? '', registration_expiry: vehicle?.registration_expiry ?? '',
    current_value: vehicle?.current_value != null ? String(vehicle.current_value) : '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useAction(
    (body: Record<string, unknown>) => (vehicle ? api.patch(`/vehicles/${vehicle.id}`, body) : api.post('/vehicles', body)),
    { success: vehicle ? 'Asset updated' : 'Asset registered', invalidate: [['vehicles'], ['business-units']] },
  );
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const opt = (v: string) => (v.trim() ? v.trim() : null);

  function submit(e: FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!vehicle && !f.name.trim()) errs.name = 'Name is required';
    if (f.year && !/^\d{4}$/.test(f.year)) errs.year = 'Use a 4-digit year';
    if (!/^\d+(\.\d+)?$/.test(f.mileage || '0')) errs.mileage = 'Enter a number';
    if (f.current_value && validateAmount(f.current_value, { allowZero: true })) errs.current_value = 'Enter a valid amount';
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body: Record<string, unknown> = {
      plate_number: opt(f.plate_number), vehicle_type: opt(f.vehicle_type), manufacturer: opt(f.manufacturer), model: opt(f.model),
      year: f.year ? Number(f.year) : null, driver_name: opt(f.driver_name), mileage: Number(f.mileage || 0), status: f.status,
      insurance_expiry: f.insurance_expiry || null, registration_expiry: f.registration_expiry || null,
      current_value: f.current_value ? Number(f.current_value) : null,
    };
    if (!vehicle) Object.assign(body, { name: f.name.trim(), category: f.category });
    save.mutate(body, { onSuccess: onClose });
  }

  const text = (k: keyof typeof f, label: string, extra?: { hint?: string; type?: string; max?: number }) => (
    <Field label={label} error={errors[k]} hint={extra?.hint}>
      {(id) => <input id={id} className="input" type={extra?.type ?? 'text'} maxLength={extra?.max ?? 50} value={f[k]} onChange={(e) => set(k, e.target.value)} />}
    </Field>
  );

  return (
    <Modal wide title={vehicle ? `Edit ${vehicle.name}` : 'Register vehicle or machine'} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="veh-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={errorText(save.error)} />
      <form id="veh-form" className="form-grid" onSubmit={submit} noValidate>
        {!vehicle && text('name', 'Name / asset number', { max: 150 })}
        {!vehicle && (
          <Field label="Category">{(id) => <select id={id} className="input" value={f.category} onChange={(e) => set('category', e.target.value)}><option value="VEHICLES">Vehicle</option><option value="MACHINES">Machine (heavy equipment)</option><option value="EQUIPMENT">Equipment</option><option value="ELECTRONICS">Electronics</option><option value="FURNITURE">Furniture</option><option value="OTHER_ASSETS">Other asset</option></select>}</Field>
        )}
        {text('plate_number', 'Plate number')}
        {text('vehicle_type', 'Type', { hint: 'e.g. truck, excavator' })}
        {text('manufacturer', 'Manufacturer')}
        {text('model', 'Model')}
        {text('year', 'Year')}
        {text('driver_name', 'Driver / operator', { max: 150 })}
        {text('mileage', 'Mileage (km)')}
        <Field label="Status">{(id) => <select id={id} className="input" value={f.status} onChange={(e) => set('status', e.target.value)}>{STATUSES.map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</select>}</Field>
        {text('insurance_expiry', 'Insurance expiry', { type: 'date' })}
        {text('registration_expiry', 'Registration expiry', { type: 'date' })}
        {text('current_value', 'Current value (ETB)')}
      </form>
    </Modal>
  );
}

function VehicleDetail({ vehicle, onClose, onEdit }: { vehicle: Vehicle; onClose: () => void; onEdit?: () => void }) {
  const { can } = useAuth();
  const prof = useQuery({ queryKey: ['vehicles', vehicle.id, 'profit'], queryFn: () => api.get<VehicleProfitability>(`/vehicles/${vehicle.id}/profitability`) });
  const maint = useQuery({ queryKey: ['vehicles', vehicle.id, 'maintenance'], queryFn: () => api.get<MaintenanceRecord[]>(`/vehicles/${vehicle.id}/maintenance`) });
  const [m, setM] = useState({ description: '', cost: '', performed_at: today(), next_due: '' });
  const [mErr, setMErr] = useState<string | null>(null);
  const addMaint = useAction((body: Record<string, unknown>) => api.post(`/vehicles/${vehicle.id}/maintenance`, body), {
    success: 'Maintenance recorded', invalidate: [['vehicles', vehicle.id]],
  });

  function submitMaint(e: FormEvent) {
    e.preventDefault();
    if (!m.description.trim()) return setMErr('Describe the work done');
    const costErr = validateAmount(m.cost || '0', { allowZero: true });
    if (costErr) return setMErr(costErr);
    if (m.next_due && m.next_due < m.performed_at) return setMErr('Next due date must be after the service date');
    setMErr(null);
    addMaint.mutate(
      { description: m.description.trim(), cost: Number(m.cost || 0), performed_at: m.performed_at || null, next_due: m.next_due || null },
      { onSuccess: () => setM({ description: '', cost: '', performed_at: today(), next_due: '' }) },
    );
  }

  const p = prof.data;
  return (
    <Modal wide title={vehicle.name} onClose={onClose} footer={<>{onEdit && <button className="btn" onClick={onEdit}>Edit details</button>}<button className="btn btn-primary" onClick={onClose}>Done</button></>}>
      <div className="stack">
        <dl className="kv">
          <dt>Category</dt><dd>{vehicle.category_name}</dd>
          <dt>Status</dt><dd><Badge value={vehicle.status} /></dd>
          <dt>Plate</dt><dd>{vehicle.plate_number ?? '—'}</dd>
          <dt>Make / model</dt><dd>{[vehicle.manufacturer, vehicle.model, vehicle.year].filter(Boolean).join(' ') || '—'}</dd>
          <dt>Insurance / registration</dt><dd>{date(vehicle.insurance_expiry)} / {date(vehicle.registration_expiry)}</dd>
        </dl>
        {prof.isLoading ? <Loading rows={2} /> : prof.isError ? <ErrorState error={prof.error} /> : p ? (
          <div className="grid grid-4">
            <Stat label="Revenue" value={money(p.revenue)} />
            <Stat label="Expenses" value={money(p.expenses)} />
            <Stat label="Profit" value={money(p.profit)} tone={p.profit >= 0 ? 'pos' : 'neg'} />
            <Stat label="Cost per km" value={p.cost_per_km != null ? money(p.cost_per_km) : '—'} sub={`Mileage ${num(p.mileage)} km`} />
          </div>
        ) : null}
        <div className="card">
          <div className="card-header"><h3>Maintenance history</h3></div>
          {maint.isLoading ? <Loading rows={2} /> : maint.data?.length ? (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>Date</th><th>Work</th><th>Next due</th><th className="num">Cost</th></tr></thead>
              <tbody>{maint.data.map((r) => <tr key={r.id}><td>{date(r.performed_at)}</td><td>{r.description}</td><td>{date(r.next_due)}</td><td className="num">{money(r.cost)}</td></tr>)}</tbody>
            </table></div>
          ) : <Empty title="No maintenance recorded" />}
          {can('vehicles', 'update') && (
            <form className="card-body form-grid" onSubmit={submitMaint} noValidate style={{ borderTop: '1px solid var(--border)' }}>
              {mErr && <div className="alert error full">{mErr}</div>}
              <FormError error={errorText(addMaint.error)} />
              <Field label="Work done" full>{(id) => <input id={id} className="input" value={m.description} onChange={(e) => setM({ ...m, description: e.target.value })} />}</Field>
              <Field label="Cost (ETB)" hint="Record the payment itself as an expense">{(id) => <input id={id} className="input" inputMode="decimal" value={m.cost} onChange={(e) => setM({ ...m, cost: e.target.value })} />}</Field>
              <Field label="Service date">{(id) => <input id={id} type="date" className="input" max={today()} value={m.performed_at} onChange={(e) => setM({ ...m, performed_at: e.target.value })} />}</Field>
              <Field label="Next service due">{(id) => <input id={id} type="date" className="input" value={m.next_due} onChange={(e) => setM({ ...m, next_due: e.target.value })} />}</Field>
              <div className="field" style={{ justifyContent: 'flex-end' }}><button className="btn btn-primary" type="submit" disabled={addMaint.isPending}>Add maintenance</button></div>
            </form>
          )}
        </div>
      </div>
    </Modal>
  );
}
