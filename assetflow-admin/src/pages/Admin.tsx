import { useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, download, request, publishIdleLimit } from '../lib/api';
import { useAuth } from '../lib/auth';
import { errorText, useAction } from '../lib/hooks';
import { dateTime, humanize, validatePassword } from '../lib/format';
import type { AdminUser, AdminUserDetail, AuditEntry, NotificationItem, Page, Role } from '../lib/types';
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
  const [f, setF] = useState({ search: '', role: '', status: '' });
  const users = useQuery({ queryKey: ['users', f], queryFn: () => api.get<AdminUser[]>('/users', { search: f.search || undefined, role: f.role || undefined, status: f.status || undefined }) });
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => api.get<Role[]>('/roles') });
  const [editing, setEditing] = useState<AdminUser | 'new' | null>(null);
  const [resetting, setResetting] = useState<AdminUser | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [showRoles, setShowRoles] = useState(false);
  return (
    <>
      <PageHeader title="Users & Roles" subtitle="Who can sign in and what they may do. Permissions are enforced by the API."
        actions={<><button className="btn" onClick={() => setShowRoles(true)}>View role permissions</button>{can('users', 'create') && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ Add user</button>}</>} />
      <div className="card">
        <div className="filters">
          <Field label="Search">{(id) => <input id={id} className="input" placeholder="Name, email or phone" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />}</Field>
          <Field label="Role">{(id) => <select id={id} className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="">All roles</option>{roles.data?.map((r) => <option key={r.id} value={r.name}>{humanize(r.name)}</option>)}</select>}</Field>
          <Field label="Status">{(id) => <select id={id} className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}><option value="">Current accounts</option><option value="active">Active</option><option value="inactive">Deactivated</option><option value="suspended">Suspended</option><option value="deleted">Deleted</option><option value="all">All, including deleted</option></select>}</Field>
        </div>
        {users.isLoading ? <Loading /> : users.isError ? <ErrorState error={users.error} /> : (
          <DataTable rows={users.data ?? []} rowKey={(u) => u.id} onRowClick={(u) => setOpenId(u.id)} columns={[
            { key: 'n', header: 'Name', render: (u) => <><strong>{u.full_name}</strong>{u.id === me?.id && <span className="badge blue" style={{ marginLeft: 6 }}>You</span>}</>, sortValue: (u) => u.full_name },
            { key: 'e', header: 'Email', render: (u) => u.email, sortValue: (u) => u.email },
            { key: 'r', header: 'Role', render: (u) => humanize(u.role), sortValue: (u) => u.role },
            { key: 's', header: 'Status', render: (u) => <>{<Badge value={u.status} />} {u.locked && <Badge value="locked" />}</>, sortValue: (u) => u.status },
            { key: 'l', header: 'Last sign-in', render: (u) => dateTime(u.last_login_at), sortValue: (u) => u.last_login_at },
            { key: 'a', header: '', render: (u) => can('users', 'update') && u.status !== 'deleted' && (
              <div className="row-actions" onClick={(e) => e.stopPropagation()}>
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
      {openId && <UserDetailModal id={openId} onClose={() => setOpenId(null)} onEdit={(u) => { setOpenId(null); setEditing(u); }} onReset={(u) => { setOpenId(null); setResetting(u); }} />}
      {showRoles && (
        <Modal wide title="Role permissions" onClose={() => setShowRoles(false)}>
          <div className="table-wrap"><table className="table"><thead><tr><th>Role</th><th>Permissions</th></tr></thead><tbody>
            {roles.data?.map((r) => <tr key={r.id}><td><strong>{humanize(r.name)}</strong></td><td className="muted">{r.permissions.includes('*') ? 'Everything (super administrator)' : r.permissions.join(', ') || '—'}</td></tr>)}
          </tbody></table></div>
        </Modal>
      )}
    </>
  );
}

function UserDetailModal({ id, onClose, onEdit, onReset }: { id: string; onClose: () => void; onEdit: (u: AdminUser) => void; onReset: (u: AdminUser) => void }) {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ['users', 'detail', id], queryFn: () => api.get<AdminUserDetail>(`/users/${id}`) });
  const [dialog, setDialog] = useState<'suspend' | 'revoke' | 'delete' | null>(null);
  const unsuspend = useAction(() => api.post(`/users/${id}/unsuspend`), { success: 'Suspension lifted', invalidate: [['users']] });
  const u = q.data;
  const canUpdate = can('users', 'update');
  const canDelete = can('users', 'delete');
  return (
    <Modal wide title={u ? u.full_name : 'User'} onClose={onClose}>
      {q.isLoading ? <Loading /> : q.isError || !u ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
            <Badge value={u.status} /> <Badge value={u.role} tone="blue" /> {u.locked && <Badge value="locked" />}
            {u.is_self && <span className="badge blue">You</span>}
          </div>
          <FormError error={errorText(unsuspend.error)} />
          {u.status === 'suspended' && <div className="alert warn" style={{ marginBottom: 12 }}>Suspended {dateTime(u.suspended_at)}: {u.suspension_reason}</div>}
          {u.status === 'deleted' && <div className="alert info" style={{ marginBottom: 12 }}>Deleted {dateTime(u.deleted_at)}{u.deleted_by ? ` by ${u.deleted_by}` : ''}. The account cannot sign in; its history is kept.</div>}
          <dl className="kv">
            <dt>Email</dt><dd>{u.email}</dd>
            <dt>Phone</dt><dd>{u.phone ?? '—'}</dd>
            <dt>Created</dt><dd>{dateTime(u.created_at)}</dd>
            <dt>Last sign-in</dt><dd>{dateTime(u.last_login_at)}</dd>
            <dt>Password changed</dt><dd>{dateTime(u.password_changed_at)}</dd>
            <dt>Active sessions</dt><dd>{u.active_sessions}</dd>
            <dt>Failed sign-ins</dt><dd>{u.failed_login_attempts}</dd>
          </dl>
          {u.status !== 'deleted' && canUpdate && (
            <div className="row-actions" style={{ margin: '14px 0', flexWrap: 'wrap' }}>
              <button className="btn btn-sm" onClick={() => onEdit(u)}>Edit / change role</button>
              <button className="btn btn-sm" onClick={() => onReset(u)}>Reset password</button>
              <button className="btn btn-sm" disabled={!u.active_sessions} onClick={() => setDialog('revoke')}>Sign out everywhere</button>
              {!u.is_self && (u.status === 'suspended'
                ? <button className="btn btn-sm" disabled={unsuspend.isPending} onClick={() => unsuspend.mutate(undefined)}>Lift suspension</button>
                : <button className="btn btn-sm" onClick={() => setDialog('suspend')}>Suspend</button>)}
              {!u.is_self && canDelete && <button className="btn btn-sm btn-danger" onClick={() => setDialog('delete')}>Delete user…</button>}
            </div>
          )}
          <h3 style={{ margin: '14px 0 6px' }}>Recent activity</h3>
          {!u.recent_activity.length ? <Empty title="No activity recorded" /> : (
            <div className="table-wrap"><table className="table"><thead><tr><th>When</th><th>Action</th><th>Record</th><th>By</th><th>Result</th></tr></thead><tbody>
              {u.recent_activity.map((a) => <tr key={a.id}><td>{dateTime(a.created_at)}</td><td>{humanize(a.action)}</td><td>{a.entity_name ?? humanize(a.entity_type)}</td><td>{a.actor_name ?? 'System'}</td><td><Badge value={a.result ?? 'success'} tone={a.result && a.result !== 'success' ? 'red' : 'green'} /></td></tr>)}
            </tbody></table></div>
          )}
        </>
      )}
      {dialog === 'suspend' && u && <SuspendDialog user={u} onClose={() => setDialog(null)} />}
      {dialog === 'revoke' && u && <RevokeDialog user={u} onClose={() => setDialog(null)} />}
      {dialog === 'delete' && u && <DeleteUserDialog user={u} onClose={() => setDialog(null)} onDeleted={onClose} />}
    </Modal>
  );
}

function SuspendDialog({ user, onClose }: { user: AdminUser; onClose: () => void }) {
  const [reason, setReason] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const save = useAction(() => api.post(`/users/${user.id}/suspend`, { reason: reason.trim() }), { success: 'User suspended and signed out everywhere', invalidate: [['users']] });
  return (
    <ConfirmDialog title={`Suspend ${user.full_name}?`} confirmLabel="Suspend" danger busy={save.isPending} onCancel={onClose}
      onConfirm={() => { if (reason.trim().length < 3) return setErr('Give a reason (at least 3 characters)'); setErr(null); save.mutate(undefined, { onSuccess: onClose }); }}
      message={<>
        <p style={{ marginTop: 0 }}>The user is signed out everywhere and cannot sign in until the suspension is lifted. Their data and history are not changed.</p>
        <FormError error={err ?? errorText(save.error)} />
        <Field label="Reason">{(id) => <input id={id} className="input" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
      </>} />
  );
}

function RevokeDialog({ user, onClose }: { user: AdminUser; onClose: () => void }) {
  const toast = useToast();
  const save = useAction(() => api.post<{ sessions_revoked: number }>(`/users/${user.id}/revoke-sessions`), { invalidate: [['users']] });
  return (
    <ConfirmDialog title={`Sign ${user.full_name} out everywhere?`} confirmLabel="Sign out everywhere" busy={save.isPending} onCancel={onClose}
      onConfirm={() => save.mutate(undefined, { onSuccess: (r) => { toast(`${r.sessions_revoked} session(s) ended`, 'success'); onClose(); } })}
      message={<><p style={{ marginTop: 0 }}>All of this user's sessions on phones and browsers end within a few minutes. They can sign in again with their password.</p><FormError error={errorText(save.error)} /></>} />
  );
}

function DeleteUserDialog({ user, onClose, onDeleted }: { user: AdminUserDetail; onClose: () => void; onDeleted: () => void }) {
  const [confirmEmail, setConfirmEmail] = useState('');
  const [reason, setReason] = useState('');
  const save = useAction(() => api.del(`/users/${user.id}`, { confirm_email: confirmEmail.trim(), reason: reason.trim() }), { success: 'User deleted; their history is kept', invalidate: [['users'], ['audit']] });
  const ready = confirmEmail.trim().toLowerCase() === user.email.toLowerCase() && reason.trim().length >= 3;
  return (
    <Modal title="Delete user" onClose={onClose}
      footer={<><button className="btn" onClick={onClose} disabled={save.isPending}>Cancel</button><button className="btn btn-danger" disabled={!ready || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => { onClose(); onDeleted(); } })}>{save.isPending ? <span className="spinner" /> : 'Delete user'}</button></>}>
      <div className="alert error" style={{ marginBottom: 12 }}>This account will be closed for good: the user cannot sign in again and every session ends. Their transactions, asset records and audit history are kept with their name.</div>
      <dl className="kv">
        <dt>Name</dt><dd>{user.full_name}</dd><dt>Email</dt><dd>{user.email}</dd><dt>Role</dt><dd>{humanize(user.role)}</dd>
        <dt>Status</dt><dd>{humanize(user.status)}</dd><dt>Last sign-in</dt><dd>{dateTime(user.last_login_at)}</dd><dt>Active sessions</dt><dd>{user.active_sessions}</dd>
      </dl>
      <FormError error={errorText(save.error)} />
      <div className="form-grid" style={{ marginTop: 12 }}>
        <Field label={`Type ${user.email} to confirm`} full>{(id) => <input id={id} className="input" autoComplete="off" value={confirmEmail} onChange={(e) => setConfirmEmail(e.target.value)} />}</Field>
        <Field label="Reason" full>{(id) => <input id={id} className="input" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
      </div>
    </Modal>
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

const AUDIT_MODULES = ['users', 'business_ventures', 'finance', 'assets', 'shop', 'imports', 'auth', 'audit', 'backup'];
const AUDIT_ACTIONS = ['create', 'update', 'delete', 'activate', 'deactivate', 'suspend', 'unsuspend', 'role_change', 'revoke_sessions', 'password_reset',
  'password_change', 'assign', 'unassign', 'transfer', 'type_change', 'close', 'document_add', 'document_remove', 'lockout', 'unlock', 'token_replay',
  'logout', 'session_revoke', 'logout_others', 'logout_everywhere'];

export function Audit() {
  const [f, setF] = useState({ q: '', module: '', entity_type: '', action: '', result: '', date_from: '', date_to: '' });
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<AuditEntry | null>(null);
  const perPage = 50;
  const q = useQuery({ queryKey: ['audit', f, page], queryFn: () => api.get<Page<AuditEntry>>('/audit-logs', { ...f, date_from: f.date_from ? `${f.date_from}T00:00:00` : '', date_to: f.date_to ? `${f.date_to}T23:59:59` : '', page, per_page: perPage }) });
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPage(1); };
  return (
    <>
      <PageHeader title="Audit Trail" subtitle="Every financial and administrative change, written in the same transaction as the change. The trail is append-only: nobody, including super admins, can edit or erase it." />
      <div className="card">
        <div className="filters">
          <Field label="Search">{(id) => <input id={id} className="input" placeholder="Record, person, action or request id" value={f.q} onChange={(e) => set('q', e.target.value)} />}</Field>
          <Field label="Module">{(id) => <select id={id} className="input" value={f.module} onChange={(e) => set('module', e.target.value)}><option value="">All</option>{AUDIT_MODULES.map((x) => <option key={x} value={x}>{humanize(x)}</option>)}</select>}</Field>
          <Field label="Entity">{(id) => <select id={id} className="input" value={f.entity_type} onChange={(e) => set('entity_type', e.target.value)}><option value="">All</option>{['revenue_transaction', 'expense_transaction', 'account', 'account_transfer', 'vehicle', 'property', 'rental_transaction', 'purchase', 'sale', 'project', 'project_transaction', 'maintenance_record', 'user', 'session', 'business_venture', 'business_type', 'venture_asset'].map((x) => <option key={x} value={x}>{humanize(x)}</option>)}</select>}</Field>
          <Field label="Action">{(id) => <select id={id} className="input" value={f.action} onChange={(e) => set('action', e.target.value)}><option value="">All</option>{AUDIT_ACTIONS.map((x) => <option key={x} value={x}>{humanize(x)}</option>)}</select>}</Field>
          <Field label="Result">{(id) => <select id={id} className="input" value={f.result} onChange={(e) => set('result', e.target.value)}><option value="">All</option><option value="success">Success</option><option value="denied">Denied</option><option value="failed">Failed</option></select>}</Field>
          <Field label="From">{(id) => <input id={id} type="date" className="input" value={f.date_from} onChange={(e) => set('date_from', e.target.value)} />}</Field>
          <Field label="To">{(id) => <input id={id} type="date" className="input" value={f.date_to} onChange={(e) => set('date_to', e.target.value)} />}</Field>
        </div>
        {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} /> : !q.data?.items.length ? <Empty title="No audit entries match" /> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>When</th><th>Who</th><th>Module</th><th>Record</th><th>Action</th><th>Result</th></tr></thead>
            <tbody>{q.data.items.map((a) => (
              <tr key={a.id} className="clickable" onClick={() => setOpen(a)}>
                <td>{dateTime(a.created_at)}</td>
                <td>{a.actor_name ?? a.user_email ?? 'System'}{a.actor_role && <div className="muted" style={{ fontSize: 12 }}>{humanize(a.actor_role)}</div>}</td>
                <td>{humanize(a.module) || '—'}</td>
                <td>{a.entity_name ?? humanize(a.entity_type)}<div className="muted" style={{ fontSize: 12 }}>{humanize(a.entity_type)}</div></td>
                <td><Badge value={a.action} tone="blue" /></td>
                <td><Badge value={a.result ?? 'success'} tone={a.result && a.result !== 'success' ? 'red' : 'green'} /></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {q.data && <Pager page={page} perPage={perPage} total={q.data.total} hasNext={page * perPage < q.data.total} onPage={setPage} />}
      </div>
      {open && (
        <Modal wide title={`${humanize(open.entity_type)} · ${humanize(open.action)}`} onClose={() => setOpen(null)}>
          <dl className="kv">
            <dt>When</dt><dd>{dateTime(open.created_at)}</dd>
            <dt>Who</dt><dd>{open.actor_name ?? 'System'}{open.user_email ? ` <${open.user_email}>` : ''}{open.actor_role ? ` · ${humanize(open.actor_role)}` : ''}</dd>
            <dt>Module</dt><dd>{humanize(open.module) || '—'}</dd>
            <dt>Record</dt><dd>{open.entity_name ?? '—'}</dd>
            <dt>Record id</dt><dd className="code">{open.entity_id}</dd>
            <dt>Result</dt><dd>{humanize(open.result ?? 'success')}</dd>
            <dt>Request id</dt><dd className="code">{open.request_id ?? '—'}</dd>
            <dt>IP address</dt><dd className="code">{open.ip_address ?? '—'}</dd>
            <dt>Audit id</dt><dd className="code">{open.id}</dd>
          </dl>
          <div className="grid grid-2" style={{ marginTop: 14 }}>
            <div><h3 style={{ margin: '0 0 6px' }}>Before</h3><pre className="code card card-body" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{open.previous_value ? JSON.stringify(open.previous_value, null, 2) : '—'}</pre></div>
            <div><h3 style={{ margin: '0 0 6px' }}>After</h3><pre className="code card card-body" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{open.new_value ? JSON.stringify(open.new_value, null, 2) : '—'}</pre></div>
          </div>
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
            <div className="table-wrap"><table className="table"><tbody>{Object.entries(manifest.data?.row_counts ?? {}).map(([t, n]) => <tr key={t}><td>{humanize(t)}</td><td className="num">{n}</td></tr>)}</tbody></table></div>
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
  const { user } = useAuth();
  const qc = useQueryClient();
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
      onSuccess: () => {
        setF({ current: '', next: '', confirm: '' });
        toast('Password changed. Your other devices were signed out.', 'success');
        qc.invalidateQueries({ queryKey: ['my-sessions'] });
      },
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
      <ActiveSessions />
    </>
  );
}

interface SecuritySettings {
  idle_timeout_minutes: number;
  is_default: boolean;
  default: number;
  min: number;
  max: number;
  options: number[];
}

/** Automatic Logout After Inactivity: saved to the account, shared with the mobile app. */
function IdleTimeoutSetting() {
  const q = useQuery({ queryKey: ['my-security'], queryFn: () => api.get<SecuritySettings>('/auth/me/security') });
  const [choice, setChoice] = useState<number | null>(null);
  const save = useAction((minutes: number) => api.put<SecuritySettings>('/auth/me/security', { idle_timeout_minutes: minutes }),
    { invalidate: [['my-security']] });
  const toast = useToast();
  const current = q.data?.idle_timeout_minutes;
  const selected = choice ?? current ?? 15;
  const label = (m: number) => `${m} minute${m === 1 ? '' : 's'}`;
  return (
    <div className="idle-setting" aria-labelledby="idle-title">
      <h3 id="idle-title" style={{ margin: '0 0 4px', fontSize: 15 }}>Automatic Logout After Inactivity</h3>
      <p className="muted" style={{ margin: '0 0 10px', fontSize: 13 }}>Automatically sign out when your account has been inactive for the selected period. Applies to all your devices, web and mobile.</p>
      {q.isLoading ? <Loading rows={1} /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : q.data && (
        <>
          <div className="idle-row">
            <Field label="Log out after inactivity">{(id) => (
              <select id={id} className="input" value={selected} disabled={save.isPending} onChange={(e) => setChoice(Number(e.target.value))}>
                {[...new Set([...q.data.options, q.data.idle_timeout_minutes])].sort((a, b) => a - b).map((m) => (
                  <option key={m} value={m}>{label(m)}{m === q.data.default ? ' (default)' : ''}</option>
                ))}
              </select>
            )}</Field>
            <button className="btn btn-primary" disabled={save.isPending || selected === current}
              onClick={() => save.mutate(selected, {
                onSuccess: (r) => { setChoice(null); publishIdleLimit(r.idle_timeout_minutes); toast(`Saved: you will be logged out after ${label(r.idle_timeout_minutes)} of inactivity`, 'success'); },
              })}>
              {save.isPending ? <span className="spinner" /> : 'Save'}
            </button>
          </div>
          <FormError error={errorText(save.error)} />
          <p className="muted" style={{ margin: '6px 0 0', fontSize: 13 }} data-testid="idle-current">
            Current setting: <strong>{label(q.data.idle_timeout_minutes)}</strong>{q.data.is_default ? ' (default)' : ''}. Maximum {q.data.max} minutes.
          </p>
        </>
      )}
    </div>
  );
}

interface MySession {
  id: string;
  current: boolean;
  status: string;
  client: string | null;
  browser: string | null;
  os: string | null;
  device_type: string | null;
  ip_address: string | null;
  signed_in_at: string | null;
  last_active_at: string | null;
  expires_at: string | null;
}

/** Security & Active Sessions: the signed-in user's own sign-ins (enforced by the API). */
function ActiveSessions() {
  const { logout } = useAuth();
  const toast = useToast();
  const q = useQuery({ queryKey: ['my-sessions'], queryFn: () => api.get<{ items: MySession[]; current_session_id: string | null }>('/auth/sessions', undefined, { background: true }), refetchInterval: 60_000 });
  const [revoking, setRevoking] = useState<MySession | null>(null);
  const [dialog, setDialog] = useState<'others' | 'everywhere' | null>(null);
  const revokeOne = useAction((id: string) => api.del(`/auth/sessions/${id}`), { success: 'Session signed out', invalidate: [['my-sessions']] });
  const revokeOthers = useAction(() => api.post<{ sessions_ended: number }>('/auth/sessions/revoke-others'), { invalidate: [['my-sessions']] });
  const revokeAll = useAction(() => api.post<{ sessions_ended: number }>('/auth/sessions/revoke-all'));
  const items = q.data?.items ?? [];
  const others = items.filter((s) => !s.current);
  const describe = (s: MySession) => s.client ?? 'Unknown device';
  return (
    <section className="card" style={{ marginTop: 16 }} aria-labelledby="sessions-title">
      <div className="card-header">
        <div>
          <h2 id="sessions-title">Security &amp; Active Sessions</h2>
          <div className="muted" style={{ fontSize: 13 }}>Where your account is signed in. Signing a session out ends its access immediately.</div>
        </div>
        <div className="actions">
          <button className="btn btn-sm" onClick={() => q.refetch()} disabled={q.isFetching}>{q.isFetching ? <span className="spinner" /> : 'Refresh'}</button>
          <button className="btn btn-sm" disabled={!others.length || revokeOthers.isPending} onClick={() => setDialog('others')}>Log Out All Other Devices</button>
          <button className="btn btn-sm btn-danger" disabled={revokeAll.isPending} onClick={() => setDialog('everywhere')}>Log Out Everywhere</button>
        </div>
      </div>
      <div className="card-body">
        <IdleTimeoutSetting />
        <h3 style={{ margin: '18px 0 10px', fontSize: 15 }}>Signed-in sessions</h3>
        {q.isLoading ? <Loading rows={3} /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !items.length ? (
          <Empty title="No active sessions found">Sign out and sign in again to start a tracked session.</Empty>
        ) : (
          <ul className="session-list">
            {items.map((s) => (
              <li key={s.id} className={`session${s.current ? ' current' : ''}`} data-testid={s.current ? 'current-session' : 'session'}>
                <div className="session-main">
                  <div className="session-title">
                    <strong>{describe(s)}</strong>
                    {s.current && <span className="badge green">This device</span>}
                    <Badge value={s.status} />
                  </div>
                  <dl className="session-meta">
                    {s.device_type && <><dt>Device</dt><dd>{s.device_type}</dd></>}
                    {s.ip_address && <><dt>IP address</dt><dd className="code">{s.ip_address}</dd></>}
                    <dt>Signed in</dt><dd>{dateTime(s.signed_in_at)}</dd>
                    <dt>Last active</dt><dd>{dateTime(s.last_active_at)}</dd>
                  </dl>
                </div>
                {!s.current && (
                  <button className="btn btn-sm" aria-label={`Sign out ${describe(s)} (signed in ${dateTime(s.signed_in_at)})`}
                    disabled={revokeOne.isPending} onClick={() => setRevoking(s)}>Sign out</button>
                )}
              </li>
            ))}
          </ul>
        )}
        {!q.isLoading && q.data && q.data.current_session_id === null && (
          <p className="muted" style={{ fontSize: 13 }}>This browser signed in before session tracking was added. Sign out and in again to identify it here.</p>
        )}
      </div>
      {revoking && (
        <ConfirmDialog title="Sign out this session?" confirmLabel="Sign out session" danger busy={revokeOne.isPending}
          onCancel={() => setRevoking(null)} onConfirm={() => revokeOne.mutate(revoking.id, { onSuccess: () => setRevoking(null), onError: (e) => { toast(errorText(e) ?? 'Could not sign out that session', 'error'); setRevoking(null); q.refetch(); } })}
          message={<>
            <p style={{ marginTop: 0 }}><strong>{describe(revoking)}</strong>{revoking.ip_address ? ` (${revoking.ip_address})` : ''}, signed in {dateTime(revoking.signed_in_at)}, last active {dateTime(revoking.last_active_at)}.</p>
            <p style={{ marginBottom: 0 }}>That device loses access at once and must sign in again. This device stays signed in.</p>
          </>} />
      )}
      {dialog === 'others' && (
        <ConfirmDialog title="Log out all other devices?" confirmLabel="Log Out All Other Devices" danger busy={revokeOthers.isPending}
          onCancel={() => setDialog(null)}
          onConfirm={() => revokeOthers.mutate(undefined, {
            onSuccess: (r) => { toast(`${r.sessions_ended} other session(s) signed out`, 'success'); setDialog(null); },
            onError: (e) => { toast(errorText(e) ?? 'Could not sign out other devices', 'error'); setDialog(null); },
          })}
          message={`${others.length} other session(s) will be signed out immediately. You stay signed in on this device.`} />
      )}
      {dialog === 'everywhere' && (
        <ConfirmDialog title="Log out everywhere?" confirmLabel="Log Out Everywhere" danger busy={revokeAll.isPending}
          onCancel={() => setDialog(null)}
          onConfirm={() => revokeAll.mutate(undefined, {
            onSuccess: async () => { setDialog(null); toast('Signed out on every device', 'success'); await logout(); },
            onError: (e) => { toast(errorText(e) ?? 'Could not sign out everywhere', 'error'); setDialog(null); },
          })}
          message="Every session, including this one, is signed out immediately. You will need to sign in again." />
      )}
    </section>
  );
}
