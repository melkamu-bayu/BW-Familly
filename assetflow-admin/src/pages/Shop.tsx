import { useMemo, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api, newIdempotencyKey } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAccounts, useAction } from '../lib/hooks';
import { date, money, num, today, validateAmount } from '../lib/format';
import type { Party, Product, Purchase, Sale, ShopDashboard } from '../lib/types';
import { Badge, DataTable, ErrorState, Field, FormError, Loading, Modal, PageHeader, Stat, Tabs } from '../components/ui';

type Tab = 'products' | 'sales' | 'purchases' | 'suppliers' | 'customers';
const UNITS = ['piece', 'bag', 'ton', 'kg', 'meter', 'cubic_meter', 'liter', 'box'];

export default function Shop() {
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>('products');
  const [modal, setModal] = useState<null | 'product' | 'sale' | 'purchase' | 'supplier' | 'customer' | Product>(null);
  const [lowOnly, setLowOnly] = useState(false);
  const dash = useQuery({ queryKey: ['shop', 'dash'], queryFn: () => api.get<ShopDashboard>('/shop/dashboard') });
  const products = useQuery({ queryKey: ['shop', 'products', lowOnly], queryFn: () => api.get<Product[]>('/shop/products', { low_stock_only: lowOnly }) });
  const suppliers = useQuery({ queryKey: ['shop', 'suppliers'], queryFn: () => api.get<Party[]>('/shop/suppliers') });
  const customers = useQuery({ queryKey: ['shop', 'customers'], queryFn: () => api.get<Party[]>('/shop/customers') });
  const sales = useQuery({ queryKey: ['shop', 'sales'], queryFn: () => api.get<Sale[]>('/shop/sales', { per_page: 200 }), enabled: tab === 'sales' });
  const purchases = useQuery({ queryKey: ['shop', 'purchases'], queryFn: () => api.get<Purchase[]>('/shop/purchases', { per_page: 200 }), enabled: tab === 'purchases' });
  const supplierName = useMemo(() => new Map(suppliers.data?.map((s) => [s.id, s.name])), [suppliers.data]);
  const customerName = useMemo(() => new Map(customers.data?.map((s) => [s.id, s.name])), [customers.data]);
  const stockValue = (products.data ?? []).reduce((s, p) => s + p.stock_value, 0);
  const canCreate = can('shop', 'create');
  const d = dash.data;

  return (
    <>
      <PageHeader
        title="Shop & Inventory"
        subtitle="Construction materials: stock, purchases, sales and margins."
        actions={canCreate && (
          <>
            {can('imports', 'create') && <Link className="btn" to="/imports">Import from Excel</Link>}
            <button className="btn" onClick={() => setModal('purchase')}>Record purchase</button>
            <button className="btn btn-primary" onClick={() => setModal('sale')}>Record sale</button>
          </>
        )}
      />
      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <Stat label="Sales revenue" value={d ? money(d.revenue) : '—'} sub={d ? `COGS ${money(d.cost_of_goods_sold)}` : undefined} />
        <Stat label="Gross profit" value={d ? money(d.gross_profit) : '—'} tone={d && d.gross_profit < 0 ? 'neg' : 'pos'} />
        <Stat label="Net profit" value={d ? money(d.net_profit) : '—'} sub={d ? `Operating expenses ${money(d.operating_expenses)}` : undefined} />
        <Stat label="Stock value" value={money(stockValue)} sub={d ? `${d.low_stock_count} product(s) low on stock` : undefined} tone={d && d.low_stock_count ? 'neg' : undefined} />
      </div>
      <Tabs
        tabs={[{ id: 'products', label: 'Products' }, { id: 'sales', label: 'Sales' }, { id: 'purchases', label: 'Purchases' }, { id: 'suppliers', label: 'Suppliers' }, { id: 'customers', label: 'Customers' }]}
        value={tab}
        onChange={setTab}
      />
      <div className="card">
        {tab === 'products' && (
          <>
            <div className="filters">
              <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={lowOnly} onChange={(e) => setLowOnly(e.target.checked)} /> Low stock only</label>
              <div style={{ flex: 1 }} />
              {canCreate && <button className="btn btn-sm btn-primary" onClick={() => setModal('product')}>+ Product</button>}
            </div>
            {products.isLoading ? <Loading /> : products.isError ? <ErrorState error={products.error} /> : (
              <DataTable rows={products.data ?? []} onRowClick={can('shop', 'update') ? (p) => setModal(p) : undefined} columns={[
                { key: 'n', header: 'Product', render: (p) => <strong>{p.name}</strong>, sortValue: (p) => p.name },
                { key: 'sku', header: 'SKU', render: (p) => p.sku ?? '—' },
                { key: 'q', header: 'On hand', numeric: true, render: (p) => <span className={p.current_quantity <= p.min_stock_level ? 'neg' : undefined}>{num(p.current_quantity)} {p.unit}</span>, sortValue: (p) => p.current_quantity },
                { key: 'min', header: 'Min', numeric: true, render: (p) => num(p.min_stock_level) },
                { key: 'cost', header: 'Cost', numeric: true, render: (p) => money(p.purchase_price) },
                { key: 'price', header: 'Price', numeric: true, render: (p) => money(p.selling_price) },
                { key: 'v', header: 'Stock value', numeric: true, render: (p) => money(p.stock_value), sortValue: (p) => p.stock_value },
              ]} />
            )}
          </>
        )}
        {tab === 'sales' && (sales.isLoading ? <Loading /> : (
          <DataTable rows={sales.data ?? []} empty="No sales yet" columns={[
            { key: 'i', header: 'Invoice', render: (s) => <span className="code">{s.invoice_number}</span> },
            { key: 'd', header: 'Date', render: (s) => date(s.sale_date), sortValue: (s) => s.sale_date },
            { key: 'c', header: 'Customer', render: (s) => (s.customer_id ? customerName.get(s.customer_id) : 'Walk-in') ?? '—' },
            { key: 's', header: 'Payment', render: (s) => <Badge value={s.payment_status} /> },
            { key: 'disc', header: 'Discount', numeric: true, render: (s) => money(s.discount) },
            { key: 't', header: 'Total', numeric: true, render: (s) => money(s.total_amount), sortValue: (s) => Number(s.total_amount) },
          ]} />
        ))}
        {tab === 'purchases' && (purchases.isLoading ? <Loading /> : (
          <DataTable rows={purchases.data ?? []} empty="No purchases yet" columns={[
            { key: 'i', header: 'Invoice', render: (p) => <span className="code">{p.invoice_number}</span> },
            { key: 'd', header: 'Date', render: (p) => date(p.purchase_date), sortValue: (p) => p.purchase_date },
            { key: 's', header: 'Supplier', render: (p) => (p.supplier_id ? supplierName.get(p.supplier_id) : '—') ?? '—' },
            { key: 'p', header: 'Payment', render: (p) => <Badge value={p.payment_status} /> },
            { key: 't', header: 'Total', numeric: true, render: (p) => money(p.total_cost), sortValue: (p) => Number(p.total_cost) },
          ]} />
        ))}
        {(tab === 'suppliers' || tab === 'customers') && (
          <>
            <div className="filters">
              <div style={{ flex: 1 }} />
              {canCreate && <button className="btn btn-sm btn-primary" onClick={() => setModal(tab === 'suppliers' ? 'supplier' : 'customer')}>+ {tab === 'suppliers' ? 'Supplier' : 'Customer'}</button>}
            </div>
            <DataTable rows={(tab === 'suppliers' ? suppliers.data : customers.data) ?? []} columns={[
              { key: 'n', header: 'Name', render: (p) => <strong>{p.name}</strong>, sortValue: (p) => p.name },
              { key: 'ph', header: 'Phone', render: (p) => p.phone ?? '—' },
              { key: 'e', header: 'Email', render: (p) => p.email ?? '—' },
              { key: 'o', header: tab === 'suppliers' ? 'We owe' : 'They owe', numeric: true, render: (p) => money(tab === 'suppliers' ? p.outstanding_payable : p.outstanding_balance) },
            ]} />
          </>
        )}
      </div>

      {(modal === 'product' || (modal && typeof modal === 'object')) && <ProductForm product={typeof modal === 'object' ? modal : undefined} onClose={() => setModal(null)} />}
      {(modal === 'supplier' || modal === 'customer') && <PartyForm kind={modal} onClose={() => setModal(null)} />}
      {(modal === 'sale' || modal === 'purchase') && (
        <OrderForm kind={modal} products={products.data ?? []} parties={(modal === 'sale' ? customers.data : suppliers.data) ?? []} onClose={() => setModal(null)} />
      )}
    </>
  );
}

function ProductForm({ product, onClose }: { product?: Product; onClose: () => void }) {
  const [f, setF] = useState({
    name: product?.name ?? '', sku: product?.sku ?? '', unit: product?.unit ?? 'piece',
    purchase_price: product?.purchase_price != null ? String(product.purchase_price) : '', selling_price: product?.selling_price != null ? String(product.selling_price) : '',
    min_stock_level: String(product?.min_stock_level ?? 0), warehouse_location: product?.warehouse_location ?? '',
  });
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => (product ? api.patch(`/shop/products/${product.id}`, body) : api.post('/shop/products', body)), {
    success: product ? 'Product updated' : 'Product added', invalidate: [['shop']],
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.name.trim()) return setErr('Name is required');
    for (const [k, label] of [['purchase_price', 'Cost price'], ['selling_price', 'Selling price']] as const) {
      const m = validateAmount(f[k] || '', { allowZero: true });
      if (m) return setErr(`${label}: ${m}`);
    }
    if (Number(f.selling_price) < Number(f.purchase_price)) {
      if (!window.confirm('Selling price is below cost price. Save anyway?')) return;
    }
    setErr(null);
    const body: Record<string, unknown> = {
      name: f.name.trim(), purchase_price: Number(f.purchase_price), selling_price: Number(f.selling_price),
      min_stock_level: Number(f.min_stock_level || 0), warehouse_location: f.warehouse_location.trim() || null,
    };
    if (!product) Object.assign(body, { sku: f.sku.trim() || null, unit: f.unit });
    save.mutate(body, { onSuccess: onClose });
  }
  return (
    <Modal title={product ? `Edit ${product.name}` : 'New product'} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="prod-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="prod-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Name" full>{(id) => <input id={id} className="input" maxLength={150} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        {!product && <Field label="SKU">{(id) => <input id={id} className="input" value={f.sku} onChange={(e) => setF({ ...f, sku: e.target.value })} />}</Field>}
        {!product && <Field label="Unit">{(id) => <select id={id} className="input" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })}>{UNITS.map((u) => <option key={u}>{u}</option>)}</select>}</Field>}
        <Field label="Cost price">{(id) => <input id={id} className="input" inputMode="decimal" value={f.purchase_price} onChange={(e) => setF({ ...f, purchase_price: e.target.value })} />}</Field>
        <Field label="Selling price">{(id) => <input id={id} className="input" inputMode="decimal" value={f.selling_price} onChange={(e) => setF({ ...f, selling_price: e.target.value })} />}</Field>
        <Field label="Minimum stock level">{(id) => <input id={id} className="input" inputMode="decimal" value={f.min_stock_level} onChange={(e) => setF({ ...f, min_stock_level: e.target.value })} />}</Field>
        <Field label="Warehouse location">{(id) => <input id={id} className="input" value={f.warehouse_location} onChange={(e) => setF({ ...f, warehouse_location: e.target.value })} />}</Field>
      </form>
    </Modal>
  );
}

function PartyForm({ kind, onClose }: { kind: 'supplier' | 'customer'; onClose: () => void }) {
  const [f, setF] = useState({ name: '', phone: '', email: '', address: '' });
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => api.post(`/shop/${kind}s`, body), { success: `${kind === 'supplier' ? 'Supplier' : 'Customer'} added`, invalidate: [['shop']] });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.name.trim()) return setErr('Name is required');
    if (f.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email)) return setErr('Enter a valid email');
    setErr(null);
    save.mutate({ name: f.name.trim(), phone: f.phone || null, email: f.email || null, address: f.address || null }, { onSuccess: onClose });
  }
  return (
    <Modal title={`New ${kind}`} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="party-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="party-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Name" full>{(id) => <input id={id} className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        <Field label="Phone">{(id) => <input id={id} className="input" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />}</Field>
        <Field label="Email">{(id) => <input id={id} className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}</Field>
        <Field label="Address" full>{(id) => <input id={id} className="input" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />}</Field>
      </form>
    </Modal>
  );
}

interface Line { product_id: string; quantity: string; unit_price: string }

function OrderForm({ kind, products, parties, onClose }: { kind: 'sale' | 'purchase'; products: Product[]; parties: Party[]; onClose: () => void }) {
  const accounts = useAccounts();
  const isSale = kind === 'sale';
  const [head, setHead] = useState({ invoice_number: '', party_id: '', account_id: '', payment_status: isSale ? 'paid' : 'pending', on_date: today(), discount: '0' });
  const [lines, setLines] = useState<Line[]>([{ product_id: '', quantity: '', unit_price: '' }]);
  const [err, setErr] = useState<string | null>(null);
  const [key] = useState(newIdempotencyKey);
  const save = useAction((body: Record<string, unknown>) => api.post(isSale ? '/shop/sales' : '/shop/purchases', body), {
    success: isSale ? 'Sale recorded' : 'Purchase recorded', invalidate: [['shop'], ['txns']],
  });
  const byId = new Map(products.map((p) => [p.id, p]));
  const subtotal = lines.reduce((s, l) => s + (Number(l.quantity) || 0) * (Number(l.unit_price) || 0), 0);
  const total = isSale ? subtotal - (Number(head.discount) || 0) : subtotal;

  const setLine = (i: number, patch: Partial<Line>) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  const pick = (i: number, productId: string) => {
    const p = byId.get(productId);
    setLine(i, { product_id: productId, unit_price: p ? String((isSale ? p.selling_price : p.purchase_price) ?? '') : '' });
  };

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!head.invoice_number.trim()) return setErr('Invoice number is required');
    if (head.payment_status === 'paid' && !head.account_id) return setErr('Choose the account for this payment');
    if (!isSale && head.payment_status !== 'paid' && !head.party_id) return setErr('Choose the supplier you owe for an unpaid purchase');
    const needed = new Map<string, number>();
    for (const [i, l] of lines.entries()) {
      if (!l.product_id) return setErr(`Line ${i + 1}: choose a product`);
      if (!(Number(l.quantity) > 0)) return setErr(`Line ${i + 1}: quantity must be greater than zero`);
      if (validateAmount(l.unit_price, { allowZero: true })) return setErr(`Line ${i + 1}: enter a valid unit price`);
      needed.set(l.product_id, (needed.get(l.product_id) ?? 0) + Number(l.quantity));
    }
    if (isSale) {
      for (const [pid, qty] of needed) {
        const p = byId.get(pid);
        if (p && qty > p.current_quantity) return setErr(`Only ${num(p.current_quantity)} ${p.unit} of ${p.name} in stock`);
      }
      if ((Number(head.discount) || 0) > subtotal) return setErr('Discount cannot exceed the subtotal');
    }
    setErr(null);
    const body: Record<string, unknown> = {
      invoice_number: head.invoice_number.trim(),
      account_id: head.account_id || accounts.data?.[0]?.id,
      items: lines.map((l) => ({ product_id: l.product_id, quantity: Number(l.quantity), unit_price: Number(l.unit_price) })),
      payment_status: head.payment_status,
      idempotency_key: key,
    };
    if (isSale) Object.assign(body, { customer_id: head.party_id || null, discount: Number(head.discount) || 0, sale_date: head.on_date });
    else Object.assign(body, { supplier_id: head.party_id || null, purchase_date: head.on_date });
    save.mutate(body, { onSuccess: onClose });
  }

  return (
    <Modal wide title={isSale ? 'Record sale' : 'Record purchase'} onClose={onClose}
      footer={<><span className="muted" style={{ marginRight: 'auto' }}>Total: <strong>{money(total)}</strong></span><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="order-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="order-form" className="stack" onSubmit={submit} noValidate>
        <div className="form-grid">
          <Field label="Invoice number">{(id) => <input id={id} className="input" maxLength={60} value={head.invoice_number} onChange={(e) => setHead({ ...head, invoice_number: e.target.value })} />}</Field>
          <Field label={isSale ? 'Customer' : 'Supplier'}>{(id) => <select id={id} className="input" value={head.party_id} onChange={(e) => setHead({ ...head, party_id: e.target.value })}><option value="">{isSale ? 'Walk-in customer' : '—'}</option>{parties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>}</Field>
          <Field label="Payment">{(id) => <select id={id} className="input" value={head.payment_status} onChange={(e) => setHead({ ...head, payment_status: e.target.value })}><option value="paid">Paid now</option><option value="pending">On credit (unpaid)</option></select>}</Field>
          <Field label={isSale ? 'Received into' : 'Paid from'} hint={head.payment_status === 'paid' ? undefined : 'Not used for unpaid orders'}>
            {(id) => <select id={id} className="input" value={head.account_id} onChange={(e) => setHead({ ...head, account_id: e.target.value })} disabled={head.payment_status !== 'paid'}><option value="">Select…</option>{accounts.data?.filter((a) => a.status === 'active').map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}
          </Field>
          <Field label="Date">{(id) => <input id={id} type="date" className="input" max={today()} value={head.on_date} onChange={(e) => setHead({ ...head, on_date: e.target.value })} />}</Field>
          {isSale && <Field label="Discount">{(id) => <input id={id} className="input" inputMode="decimal" value={head.discount} onChange={(e) => setHead({ ...head, discount: e.target.value })} />}</Field>}
        </div>
        <div className="line-items">
          {lines.map((l, i) => (
            <div className="li" key={i}>
              <Field label={`Product ${i + 1}`}>{(id) => <select id={id} className="input" value={l.product_id} onChange={(e) => pick(i, e.target.value)}><option value="">Select…</option>{products.map((p) => <option key={p.id} value={p.id}>{p.name} ({num(p.current_quantity)} {p.unit})</option>)}</select>}</Field>
              <Field label="Quantity">{(id) => <input id={id} className="input" inputMode="decimal" value={l.quantity} onChange={(e) => setLine(i, { quantity: e.target.value })} />}</Field>
              <Field label="Unit price">{(id) => <input id={id} className="input" inputMode="decimal" value={l.unit_price} onChange={(e) => setLine(i, { unit_price: e.target.value })} />}</Field>
              <button type="button" className="btn btn-ghost" aria-label={`Remove line ${i + 1}`} disabled={lines.length === 1} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>Remove</button>
            </div>
          ))}
          <div><button type="button" className="btn btn-sm" onClick={() => setLines((ls) => [...ls, { product_id: '', quantity: '', unit_price: '' }])}>+ Add line</button></div>
        </div>
      </form>
    </Modal>
  );
}
