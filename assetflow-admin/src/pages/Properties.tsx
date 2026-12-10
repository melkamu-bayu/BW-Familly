import { useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, newIdempotencyKey } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAccounts, useAction } from '../lib/hooks';
import { date, money, today, validateAmount } from '../lib/format';
import type { Property, PropertyDashboard, RentalTxn, Tenant } from '../lib/types';
import { Badge, DataTable, Empty, ErrorState, Field, FormError, Loading, Modal, PageHeader, Stat, Tabs } from '../components/ui';

export default function Properties() {
  const { can } = useAuth();
  const list = useQuery({ queryKey: ['properties'], queryFn: () => api.get<Property[]>('/properties') });
  const [editing, setEditing] = useState<Property | 'new' | null>(null);
  const [viewing, setViewing] = useState<Property | null>(null);
  const occupied = (list.data ?? []).filter((p) => p.status === 'occupied').length;
  const monthly = (list.data ?? []).reduce((s, p) => s + Number(p.monthly_rent), 0);

  return (
    <>
      <PageHeader
        title="Rental Houses"
        subtitle="Properties, tenants and rent collection."
        actions={can('properties', 'create') && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ Add property</button>}
      />
      <div className="grid grid-3" style={{ marginBottom: 16 }}>
        <Stat label="Properties" value={list.data?.length ?? '—'} />
        <Stat label="Occupied" value={`${occupied} / ${list.data?.length ?? 0}`} />
        <Stat label="Scheduled monthly rent" value={money(monthly)} />
      </div>
      <div className="card">
        {list.isLoading ? <Loading /> : list.isError ? <ErrorState error={list.error} /> : (
          <DataTable
            rows={list.data ?? []}
            onRowClick={setViewing}
            columns={[
              { key: 'name', header: 'Property', render: (p) => <strong>{p.name}</strong>, sortValue: (p) => p.name },
              { key: 'addr', header: 'Address', render: (p) => p.address ?? '—' },
              { key: 'type', header: 'Type', render: (p) => p.property_type ?? '—' },
              { key: 'status', header: 'Status', render: (p) => <Badge value={p.status} />, sortValue: (p) => p.status },
              { key: 'rent', header: 'Monthly rent', numeric: true, render: (p) => money(p.monthly_rent), sortValue: (p) => Number(p.monthly_rent) },
            ]}
          />
        )}
      </div>
      {editing && <PropertyForm property={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
      {viewing && <PropertyDetail property={viewing} onClose={() => setViewing(null)} onEdit={can('properties', 'update') ? () => { setEditing(viewing); setViewing(null); } : undefined} />}
    </>
  );
}

function PropertyForm({ property, onClose }: { property?: Property; onClose: () => void }) {
  const [f, setF] = useState({
    name: property?.name ?? '', address: property?.address ?? '', property_type: property?.property_type ?? '',
    rooms: property?.rooms != null ? String(property.rooms) : '', monthly_rent: property ? String(property.monthly_rent) : '',
    security_deposit: property?.security_deposit != null ? String(property.security_deposit) : '', status: property?.status ?? 'vacant',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useAction(
    (body: Record<string, unknown>) => (property ? api.patch(`/properties/${property.id}`, body) : api.post('/properties', body)),
    { success: property ? 'Property updated' : 'Property added', invalidate: [['properties'], ['business-units']] },
  );
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));

  function submit(e: FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!property && !f.name.trim()) errs.name = 'Name is required';
    const rentErr = validateAmount(f.monthly_rent);
    if (rentErr) errs.monthly_rent = rentErr;
    if (f.rooms && !/^\d+$/.test(f.rooms)) errs.rooms = 'Whole number';
    if (f.security_deposit && validateAmount(f.security_deposit, { allowZero: true })) errs.security_deposit = 'Enter a valid amount';
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body: Record<string, unknown> = {
      address: f.address.trim() || null, property_type: f.property_type.trim() || null, rooms: f.rooms ? Number(f.rooms) : null,
      monthly_rent: Number(f.monthly_rent), security_deposit: f.security_deposit ? Number(f.security_deposit) : null,
    };
    if (property) body.status = f.status;
    else body.name = f.name.trim();
    save.mutate(body, { onSuccess: onClose });
  }

  return (
    <Modal title={property ? `Edit ${property.name}` : 'Add rental property'} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="prop-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={errorText(save.error)} />
      <form id="prop-form" className="form-grid" onSubmit={submit} noValidate>
        {!property && <Field label="Name" error={errors.name}>{(id) => <input id={id} className="input" maxLength={150} value={f.name} onChange={(e) => set('name', e.target.value)} />}</Field>}
        <Field label="Monthly rent (ETB)" error={errors.monthly_rent}>{(id) => <input id={id} className="input" inputMode="decimal" value={f.monthly_rent} onChange={(e) => set('monthly_rent', e.target.value)} />}</Field>
        <Field label="Address" full>{(id) => <input id={id} className="input" value={f.address} onChange={(e) => set('address', e.target.value)} />}</Field>
        <Field label="Type" hint="e.g. villa, apartment">{(id) => <input id={id} className="input" maxLength={50} value={f.property_type} onChange={(e) => set('property_type', e.target.value)} />}</Field>
        <Field label="Rooms" error={errors.rooms}>{(id) => <input id={id} className="input" inputMode="numeric" value={f.rooms} onChange={(e) => set('rooms', e.target.value)} />}</Field>
        <Field label="Security deposit" error={errors.security_deposit}>{(id) => <input id={id} className="input" inputMode="decimal" value={f.security_deposit} onChange={(e) => set('security_deposit', e.target.value)} />}</Field>
        {property && <Field label="Occupancy">{(id) => <select id={id} className="input" value={f.status} onChange={(e) => set('status', e.target.value)}><option value="vacant">Vacant</option><option value="occupied">Occupied</option><option value="maintenance">Maintenance</option></select>}</Field>}
      </form>
    </Modal>
  );
}

function PropertyDetail({ property, onClose, onEdit }: { property: Property; onClose: () => void; onEdit?: () => void }) {
  const { can } = useAuth();
  const [tab, setTab] = useState<'rent' | 'tenants'>('rent');
  const dash = useQuery({ queryKey: ['properties', property.id, 'dash'], queryFn: () => api.get<PropertyDashboard>(`/properties/${property.id}/dashboard`) });
  const history = useQuery({ queryKey: ['properties', property.id, 'rent'], queryFn: () => api.get<RentalTxn[]>(`/properties/${property.id}/rent-history`) });
  const tenants = useQuery({ queryKey: ['properties', property.id, 'tenants'], queryFn: () => api.get<Tenant[]>(`/properties/${property.id}/tenants`) });
  const d = dash.data;

  return (
    <Modal wide title={property.name} onClose={onClose} footer={<>{onEdit && <button className="btn" onClick={onEdit}>Edit property</button>}<button className="btn btn-primary" onClick={onClose}>Done</button></>}>
      <div className="stack">
        {d ? (
          <div className="grid grid-4">
            <Stat label="Collected rent" value={money(d.collected_rent)} />
            <Stat label="Outstanding" value={money(d.outstanding_rent)} tone={d.outstanding_rent > 0 ? 'neg' : undefined} />
            <Stat label="Expenses" value={money(d.property_expenses)} />
            <Stat label="Net rental profit" value={money(d.net_rental_profit)} tone={d.net_rental_profit >= 0 ? 'pos' : 'neg'} />
          </div>
        ) : dash.isError ? <ErrorState error={dash.error} /> : <Loading rows={2} />}
        <Tabs tabs={[{ id: 'rent', label: 'Rent' }, { id: 'tenants', label: 'Tenants' }]} value={tab} onChange={setTab} />
        {tab === 'rent' ? (
          <>
            {can('properties', 'update') && <RentForm property={property} tenants={tenants.data ?? []} />}
            {history.data?.length ? (
              <div className="table-wrap"><table className="table">
                <thead><tr><th>Period</th><th>Status</th><th className="num">Due</th><th className="num">Paid</th><th className="num">Balance</th></tr></thead>
                <tbody>{history.data.map((r) => (
                  <tr key={r.id}><td>{r.period_month.slice(0, 7)}</td><td><Badge value={r.status} /></td><td className="num">{money(r.amount_due)}</td><td className="num">{money(r.amount_paid)}</td><td className="num">{money(Math.max(0, Number(r.amount_due) - Number(r.amount_paid)))}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <Empty title="No rent recorded yet" />}
          </>
        ) : (
          <>
            {can('properties', 'update') && <TenantForm propertyId={property.id} />}
            <DataTable rows={tenants.data ?? []} empty="No tenants" columns={[
              { key: 'n', header: 'Name', render: (t) => t.name },
              { key: 'p', header: 'Phone', render: (t) => t.phone ?? '—' },
              { key: 's', header: 'Contract', render: (t) => `${date(t.contract_start)} – ${date(t.contract_end)}` },
              { key: 'a', header: 'Status', render: (t) => <Badge value={t.active ? 'active' : 'inactive'} /> },
            ]} />
          </>
        )}
      </div>
    </Modal>
  );
}

function RentForm({ property, tenants }: { property: Property; tenants: Tenant[] }) {
  const accounts = useAccounts();
  const [f, setF] = useState({ period: today().slice(0, 7), due: String(property.monthly_rent || ''), paid: '', account_id: '', tenant_id: '' });
  const [key, setKey] = useState(newIdempotencyKey);
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => api.post(`/properties/${property.id}/rent`, body), {
    success: 'Rent payment recorded', invalidate: [['properties', property.id], ['txns']],
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.account_id) return setErr('Choose the account that received the money');
    const dueErr = validateAmount(f.due);
    if (dueErr) return setErr(`Amount due: ${dueErr}`);
    const paidErr = validateAmount(f.paid);
    if (paidErr) return setErr(`Amount paid: ${paidErr}`);
    setErr(null);
    save.mutate(
      { period_month: `${f.period}-01`, amount_due: Number(f.due), amount_paid: Number(f.paid), account_id: f.account_id, tenant_id: f.tenant_id || null, idempotency_key: key },
      { onSuccess: () => { setF((x) => ({ ...x, paid: '' })); setKey(newIdempotencyKey()); } },
    );
  }

  return (
    <form className="card card-body form-grid" onSubmit={submit} noValidate>
      {err && <div className="alert error full">{err}</div>}
      <FormError error={errorText(save.error)} />
      <Field label="Billing month">{(id) => <input id={id} type="month" className="input" value={f.period} onChange={(e) => setF({ ...f, period: e.target.value })} />}</Field>
      <Field label="Tenant">{(id) => <select id={id} className="input" value={f.tenant_id} onChange={(e) => setF({ ...f, tenant_id: e.target.value })}><option value="">—</option>{tenants.filter((t) => t.active).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>}</Field>
      <Field label="Amount due" hint="For the whole month">{(id) => <input id={id} className="input" inputMode="decimal" value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />}</Field>
      <Field label="Amount paid now" hint="Partial or advance payments are allowed">{(id) => <input id={id} className="input" inputMode="decimal" value={f.paid} onChange={(e) => setF({ ...f, paid: e.target.value })} />}</Field>
      <Field label="Received into">{(id) => <select id={id} className="input" value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}><option value="">Select…</option>{accounts.data?.filter((a) => a.status === 'active').map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}</Field>
      <div className="field" style={{ justifyContent: 'flex-end' }}><button className="btn btn-primary" type="submit" disabled={save.isPending}>Record payment</button></div>
    </form>
  );
}

function TenantForm({ propertyId }: { propertyId: string }) {
  const [f, setF] = useState({ name: '', phone: '', contract_start: today(), contract_end: '' });
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => api.post(`/properties/${propertyId}/tenants`, body), {
    success: 'Tenant added', invalidate: [['properties']],
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.name.trim()) return setErr('Tenant name is required');
    if (f.contract_end && f.contract_end < f.contract_start) return setErr('Contract end must be after the start');
    setErr(null);
    save.mutate({ name: f.name.trim(), phone: f.phone.trim() || null, contract_start: f.contract_start || null, contract_end: f.contract_end || null }, {
      onSuccess: () => setF({ name: '', phone: '', contract_start: today(), contract_end: '' }),
    });
  }
  return (
    <form className="card card-body form-grid" onSubmit={submit} noValidate>
      {err && <div className="alert error full">{err}</div>}
      <FormError error={errorText(save.error)} />
      <Field label="Tenant name">{(id) => <input id={id} className="input" maxLength={150} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
      <Field label="Phone">{(id) => <input id={id} className="input" maxLength={30} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />}</Field>
      <Field label="Contract start">{(id) => <input id={id} type="date" className="input" value={f.contract_start} onChange={(e) => setF({ ...f, contract_start: e.target.value })} />}</Field>
      <Field label="Contract end">{(id) => <input id={id} type="date" className="input" value={f.contract_end} onChange={(e) => setF({ ...f, contract_end: e.target.value })} />}</Field>
      <div className="field full" style={{ alignItems: 'flex-end' }}><button className="btn btn-primary" type="submit" disabled={save.isPending}>Add tenant</button></div>
    </form>
  );
}
