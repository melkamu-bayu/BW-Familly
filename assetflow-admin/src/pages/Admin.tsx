import { useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, download, request } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAction } from '../lib/hooks';
import { dateTime, humanize, validatePassword } from '../lib/format';
import type { AdminUser, AuditEntry, NotificationItem, Page, Role } from '../lib/types';
import { Badge, ConfirmDialog, DataTable, Empty, ErrorState, Field, FormError, Loading, Modal, PageHeader, Pager, useToast } from '../components/ui';

/* ---------------- Notifications ---------------- */

export function Notifications() {
  const { can } = useAuth();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const list = useQuery({ queryKey: ['notifications', 'all', unreadOnly], queryFn: () => api.get<NotificationItem[]>('/notifications', { unread_only: unreadOnly, limit: 200 }) });
  const markRead = useAction((id: string) => api.patch(`/notifications/${id}/read`), { invalidate: [['notifications']] });
  const generate = useAction(() => api.post<{ created_count: number }>('/notifications/generate'), { invalidate: [['notifications']] });
  const toast = useToast();
  return (
    <>
      <PageHeader title="Notifications" subtitle="Rent due, maintenance and document expiry, low stock, unusual expenses and daily summaries."
        actions={can('notifications', 'generate') && (
          <button className="btn btn-primary" disabled={generate.isPending} onClick={() => generate.mutate(undefined, { onSuccess: (r) => toast(`${r.created_count} new notification(s)`, 'success'), onError: (e) => toast(errorText(e) ?? 'Failed', 'error') })}>Run checks now</button>
        )} />
      <div className="card">
        <div className="filters"><label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} /> Unread only</label></div>
        {list.isLoading ? <Loading /> : list.isError ? <ErrorState error={list.error} /> : !list.data?.length ? <Empty title="You're all caught up" /> : (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {list.data.map((n) => (
              <li key={n.id} style={{ display: 'flex', gap: 12, padding: '12px 16px', borderBottom: '1px solid var(--border)', background: n.is_read ? undefined : '#f7fbff' }}>
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: n.is_read ? 500 : 700 }}>{n.title ?? humanize(n.type)}</div>
                  {n.body && <div className="muted">{n.body}</div>}
                  <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>{dateTime(n.created_at)} · {humanize(n.type)}</div>
                </div>
                {!n.is_read && <button className="btn btn-sm" onClick={() => markRead.mutate(n.id)}>Mark read</button>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

/* ---------------- Users & roles ---------------- */

export function Users() {
  const { can, user: me } = useAuth();
  const [search, setSearch] = useState('');
  const users = useQuery({ queryKey: ['users', search], queryFn: () => api.get<AdminUser[]>('/users', { search }) });
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => api.get<Role[]>('/roles') });
  const [editing, setEditing] = useState<AdminUser | 'new' | null>(null);
  const [resetting, setResetting] = useState<AdminUser | null>(null);
  const [showRoles, setShowRoles] = useState(false);
  return (
    <>
      <PageHeader title="Users & Roles" subtitle="Who can sign in and what they may do. Permissions are enforced by the API."
        actions={<><button className="btn" onClick={() => setShowRoles(true)}>View role permissions</button>{can('users', 'create') && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ Add user</button>}</>} />
      <div className="card">
        <div className="filters"><Field label="Search">{(id) => <input id={id} className="input" placeholder="Name or email" value={search} onChange={(e) => setSearch(e.target.value)} />}</Field></div>
        {users.isLoading ? <Loading /> : users.isError ? <ErrorState error={users.error} /> : (
          <DataTable rows={users.data ?? []} columns={[
            { key: 'n', header: 'Name', render: (u) => <><strong>{u.full_name}</strong>{u.id === me?.id && <span className="badge blue" style={{ marginLeft: 6 }}>You</span>}</>, sortValue: (u) => u.full_name },
            { key: 'e', header: 'Email', render: (u) => u.email, sortValue: (u) => u.email },
            { key: 'r', header: 'Role', render: (u) => humanize(u.role), sortValue: (u) => u.role },
            { key: 's', header: 'Status', render: (u) => <>{<Badge value={u.active ? 'active' : 'inactive'} />} {u.locked && <Badge value="locked" />}</> },
            { key: 'l', header: 'Last sign-in', render: (u) => dateTime(u.last_login_at), sortValue: (u) => u.last_login_at },
            { key: 'a', header: '', render: (u) => can('users', 'update') && (
              <div className="row-actions">
                <button className="btn btn-sm" onClick={() => setEditing(u)}>Edit</button>
                <button className="btn btn-sm" onClick={() => setResetting(u)}>Reset password</button>
                {u.locked && <UnlockButton id={u.id} />}
              </div>
            ) },
          ]} />
        )}
      </div>
      {editing && <UserForm user={editing === 'new' ? undefined : editing} roles={roles.data ?? []} isSelf={editing !== 'new' && editing.id === me?.id} onClose={() => setEditing(null)} />}
      {resetting && <ResetPassword user={resetting} onClose={() => setResetting(null)} />}
      {showRoles && (
        <Modal wide title="Role permissions" onClose={() => setShowRoles(false)}>
          <table className="table"><thead><tr><th>Role</th><th>Permissions</th></tr></thead><tbody>
            {roles.data?.map((r) => <tr key={r.id}><td><strong>{humanize(r.name)}</strong></td><td className="muted">{r.permissions.includes('*') ? 'Everything (super administrator)' : r.permissions.join(', ') || '—'}</td></tr>)}
          </tbody></table>
        </Modal>
      )}
    </>
  );
}

function UnlockButton({ id }: { id: string }) {
  const unlock = useAction(() => api.post(`/users/${id}/unlock`), { success: 'Account unlocked', invalidate: [['users']] });
  return <button className="btn btn-sm" onClick={() => unlock.mutate()} disabled={unlock.isPending}>Unlock</button>;
}

function UserForm({ user, roles, isSelf, onClose }: { user?: AdminUser; roles: Role[]; isSelf: boolean; onClose: () => void }) {
  const [f, setF] = useState({ full_name: user?.full_name ?? '', email: user?.email ?? '', phone: user?.phone ?? '', role: user?.role ?? 'staff', active: user?.active ?? true, password: '' });
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((body: Record<string, unknown>) => (user ? api.patch(`/users/${user.id}`, body) : api.post('/users', body)), { success: user ? 'User updated' : 'User created', invalidate: [['users']] });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.full_name.trim()) return setErr('Full name is required');
    if (!user && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim())) return setErr('Enter a valid email');
    if (!user) { const p = validatePassword(f.password); if (p) return setErr(`Password: ${p}`); }
    setErr(null);
    const body: Record<string, unknown> = user
      ? { full_name: f.full_name.trim(), phone: f.phone.trim() || null, ...(isSelf ? {} : { role: f.role, active: f.active }) }
      : { full_name: f.full_name.trim(), email: f.email.trim(), phone: f.phone.trim() || null, role: f.role, password: f.password };
    save.mutate(body, { onSuccess: onClose });
  }
  return (
    <Modal title={user ? `Edit ${user.full_name}` : 'Add user'} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" form="user-form" disabled={save.isPending}>Save</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <form id="user-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Full name">{(id) => <input id={id} className="input" maxLength={150} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />}</Field>
        <Field label="Email" hint={user ? 'Email cannot be changed' : undefined}>{(id) => <input id={id} className="input" type="email" disabled={!!user} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}</Field>
        <Field label="Phone">{(id) => <input id={id} className="input" maxLength={30} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />}</Field>
        <Field label="Role" hint={isSelf ? 'You cannot change your own role' : undefined}>{(id) => <select id={id} className="input" disabled={isSelf} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{roles.map((r) => <option key={r.id} value={r.name}>{humanize(r.name)}</option>)}</select>}</Field>
        {user && !isSelf && <Field label="Status">{(id) => <select id={id} className="input" value={f.active ? 'active' : 'inactive'} onChange={(e) => setF({ ...f, active: e.target.value === 'active' })}><option value="active">Active</option><option value="inactive">Deactivated (cannot sign in)</option></select>}</Field>}
        {!user && <Field label="Initial password" full hint="At least 10 characters; share it securely and ask the user to change it.">{(id) => <input id={id} className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />}</Field>}
      </form>
    </Modal>
  );
}

function ResetPassword({ user, onClose }: { user: AdminUser; onClose: () => void }) {
  const [pw, setPw] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const save = useAction((p: string) => api.post(`/users/${user.id}/reset-password`, { new_password: p }), { success: 'Password reset; the user was signed out everywhere', invalidate: [['users']] });
  return (
    <Modal title={`Reset password for ${user.full_name}`} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-danger" disabled={save.isPending} onClick={() => { const p = validatePassword(pw); if (p) return setErr(p); save.mutate(pw, { onSuccess: onClose }); }}>Reset password</button></>}>
      <FormError error={err ?? errorText(save.error)} />
      <Field label="New password" hint="At least 10 characters. All of this user's sessions will be revoked.">{(id) => <input id={id} className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />}</Field>
    </Modal>
  );
}

/* ---------------- Audit trail ---------------- */

export function Audit() {
  const [f, setF] = useState({ entity_type: '', action: '', date_from: '', date_to: '' });
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<AuditEntry | null>(null);
  const perPage = 50;
  const q = useQuery({ queryKey: ['audit', f, page], queryFn: () => api.get<Page<AuditEntry>>('/audit-logs', { ...f, date_from: f.date_from ? `${f.date_from}T00:00:00` : '', date_to: f.date_to ? `${f.date_to}T23:59:59` : '', page, per_page: perPage }) });
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPage(1); };
  return (
    <>
      <PageHeader title="Audit Trail" subtitle="Every financial and administrative change, written in the same database transaction as the change itself." />
      <div className="card">
        <div className="filters">
          <Field label="Entity">{(id) => <select id={id} className="input" value={f.entity_type} onChange={(e) => set('entity_type', e.target.value)}><option value="">All</option>{['revenue_transaction', 'expense_transaction', 'account', 'account_transfer', 'vehicle', 'property', 'rental_transaction', 'purchase', 'sale', 'project', 'project_transaction', 'maintenance_record', 'user'].map((x) => <option key={x} value={x}>{humanize(x)}</option>)}</select>}</Field>
          <Field label="Action">{(id) => <select id={id} className="input" value={f.action} onChange={(e) => set('action', e.target.value)}><option value="">All</option>{['create', 'update', 'delete', 'password_change', 'password_reset', 'lockout', 'unlock', 'token_replay'].map((x) => <option key={x} value={x}>{humanize(x)}</option>)}</select>}</Field>
          <Field label="From">{(id) => <input id={id} type="date" className="input" value={f.date_from} onChange={(e) => set('date_from', e.target.value)} />}</Field>
          <Field label="To">{(id) => <input id={id} type="date" className="input" value={f.date_to} onChange={(e) => set('date_to', e.target.value)} />}</Field>
        </div>
        {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} /> : !q.data?.items.length ? <Empty title="No audit entries match" /> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>When</th><th>User</th><th>Entity</th><th>Action</th><th>Change</th></tr></thead>
            <tbody>{q.data.items.map((a) => (
              <tr key={a.id} className="clickable" onClick={() => setOpen(a)}>
                <td>{dateTime(a.created_at)}</td><td>{a.user_email ?? 'System'}</td><td>{humanize(a.entity_type)}</td><td><Badge value={a.action} tone="blue" /></td>
                <td className="muted code" style={{ maxWidth: 360, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{a.new_value ? JSON.stringify(a.new_value) : '—'}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {q.data && <Pager page={page} perPage={perPage} total={q.data.total} hasNext={page * perPage < q.data.total} onPage={setPage} />}
      </div>
      {open && (
        <Modal title={`${humanize(open.entity_type)} · ${humanize(open.action)}`} onClose={() => setOpen(null)}>
          <dl className="kv"><dt>When</dt><dd>{dateTime(open.created_at)}</dd><dt>User</dt><dd>{open.user_email ?? 'System'}</dd><dt>Record id</dt><dd className="code">{open.entity_id}</dd></dl>
          <h3 style={{ margin: '14px 0 6px' }}>Before</h3><pre className="code card card-body" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{JSON.stringify(open.previous_value, null, 2) ?? '—'}</pre>
          <h3 style={{ margin: '14px 0 6px' }}>After</h3><pre className="code card card-body" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{JSON.stringify(open.new_value, null, 2) ?? '—'}</pre>
        </Modal>
      )}
    </>
  );
}

/* ---------------- Backup ---------------- */

export function Backup() {
  const toast = useToast();
  const qc = useQueryClient();
  const manifest = useQuery({ queryKey: ['backup'], queryFn: () => api.get<{ generated_at: string; row_counts: Record<string, number> }>('/backup/manifest') });
  const [file, setFile] = useState<File | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  async function restore() {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await request<{ row_counts: Record<string, number>; warnings: string[] }>('/backup/restore', { method: 'POST', body: fd });
      const added = Object.values(res.row_counts ?? {}).reduce((a, b) => a + b, 0);
      toast(`Restore finished: ${added} row(s) added${res.warnings?.length ? ` (${res.warnings.length} warning(s))` : ''}`, 'success');
      qc.invalidateQueries();
    } catch (e) {
      toast(errorText(e) ?? 'Restore failed', 'error');
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }

  return (
    <>
      <PageHeader title="Backup" subtitle="Download a full JSON export, or add back records from an export. Schedule database-level backups (Neon) for point-in-time recovery."
        actions={<button className="btn btn-primary" onClick={() => download('/backup/export', {}, 'assetflow-backup.json').catch((e) => toast(errorText(e) ?? 'Export failed', 'error'))}>Download backup</button>} />
      <div className="grid grid-2">
        <div className="card">
          <div className="card-header"><h2>Current data</h2><span className="muted">{manifest.data && dateTime(manifest.data.generated_at)}</span></div>
          {manifest.isLoading ? <Loading /> : manifest.isError ? <ErrorState error={manifest.error} /> : (
            <table className="table"><tbody>{Object.entries(manifest.data?.row_counts ?? {}).map(([t, n]) => <tr key={t}><td>{humanize(t)}</td><td className="num">{n}</td></tr>)}</tbody></table>
          )}
        </div>
        <div className="card">
          <div className="card-header"><h2>Restore from export</h2></div>
          <div className="card-body stack">
            <div className="alert info">Restore is additive: it only inserts records that are missing. It never overwrites or deletes existing data.</div>
            <input type="file" accept="application/json,.json" aria-label="Backup file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <div><button className="btn btn-danger" disabled={!file || busy} onClick={() => setConfirming(true)}>Restore…</button></div>
          </div>
        </div>
      </div>
      {confirming && <ConfirmDialog title="Restore records from this file?" message={<>Missing records from <strong>{file?.name}</strong> will be added. Existing records are left untouched. Account balances are not recomputed automatically.</>} confirmLabel="Restore" danger busy={busy} onCancel={() => setConfirming(false)} onConfirm={restore} />}
    </>
  );
}

/* ---------------- My account ---------------- */

export function Profile() {
  const { user, logout } = useAuth();
  const [f, setF] = useState({ current: '', next: '', confirm: '' });
  const [err, setErr] = useState<string | null>(null);
  const toast = useToast();
  const save = useAction((body: Record<string, unknown>) => api.post('/auth/change-password', body));
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.current) return setErr('Enter your current password');
    const p = validatePassword(f.next);
    if (p) return setErr(p);
    if (f.next !== f.confirm) return setErr('New passwords do not match');
    setErr(null);
    save.mutate({ current_password: f.current, new_password: f.next }, {
      onSuccess: () => { toast('Password changed. Please sign in again.', 'success'); logout(); },
    });
  }
  return (
    <>
      <PageHeader title="My Account" />
      <div className="grid grid-2">
        <div className="card"><div className="card-header"><h2>Profile</h2></div><div className="card-body">
          <dl className="kv"><dt>Name</dt><dd>{user?.full_name}</dd><dt>Email</dt><dd>{user?.email}</dd><dt>Role</dt><dd>{humanize(user?.role)}</dd></dl>
        </div></div>
        <div className="card"><div className="card-header"><h2>Change password</h2></div>
          <form className="card-body stack" onSubmit={submit} noValidate>
            <FormError error={err ?? errorText(save.error)} />
            <Field label="Current password">{(id) => <input id={id} className="input" type="password" autoComplete="current-password" value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} />}</Field>
            <Field label="New password" hint="At least 10 characters">{(id) => <input id={id} className="input" type="password" autoComplete="new-password" value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} />}</Field>
            <Field label="Confirm new password">{(id) => <input id={id} className="input" type="password" autoComplete="new-password" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} />}</Field>
            <div><button className="btn btn-primary" type="submit" disabled={save.isPending}>Change password</button></div>
          </form>
        </div>
      </div>
    </>
  );
}
