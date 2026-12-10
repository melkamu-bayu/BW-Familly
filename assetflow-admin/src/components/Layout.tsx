import { useEffect, useState, type ReactNode } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../lib/auth';
import { api } from '../lib/api';
import type { NotificationItem } from '../lib/types';

const icons: Record<string, ReactNode> = {
  dashboard: <path d="M3 13h8V3H3v10Zm0 8h8v-6H3v6Zm10 0h8V11h-8v10Zm0-18v6h8V3h-8Z" />,
  money: <path d="M3 6h18v12H3V6Zm9 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6 9v6M18 9v6" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  bank: <path d="M3 10h18L12 4 3 10Zm2 2v6m4-6v6m6-6v6m4-6v6M3 20h18" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  truck: <path d="M3 6h11v9H3V6Zm11 4h4l3 3v2h-7v-5ZM7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm10 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  home: <path d="M4 11 12 4l8 7v9h-5v-6H9v6H4v-9Z" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  shop: <path d="M4 9h16l-1-4H5L4 9Zm0 0v10h16V9M9 19v-5h6v5" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  pick: <path d="M14 4l6 6-2 2-6-6 2-2Zm-2 4L4 16v4h4l8-8" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  chart: <path d="M4 20V10m6 10V4m6 16v-7m4 7H2" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  bell: <path d="M6 16V11a6 6 0 1 1 12 0v5l2 2H4l2-2Zm4 4h4" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  upload: <path d="M12 15V4m0 0-4 4m4-4 4 4M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />,
  users: <path d="M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 10a7 7 0 0 1 14 0M17 11a3 3 0 1 0 0-6m5 16a6 6 0 0 0-4-5.6" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  log: <path d="M6 3h9l4 4v14H6V3Zm3 7h7M9 14h7M9 18h4" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  db: <path d="M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3Zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  spark: <path d="M12 3v4m0 10v4M3 12h4m10 0h4M6 6l2.5 2.5m7 7L18 18M6 18l2.5-2.5m7-7L18 6" fill="none" stroke="currentColor" strokeWidth="1.8" />,
  user: <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9a8 8 0 0 1 16 0" fill="none" stroke="currentColor" strokeWidth="1.8" />,
};

function Icon({ name }: { name: string }) {
  return <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden>{icons[name]}</svg>;
}

interface NavItem { to: string; label: string; icon: string; perm?: [string, string]; hideIf?: [string, string] }

const sections: { title: string; items: NavItem[] }[] = [
  {
    title: 'Overview',
    items: [
      { to: '/', label: 'Dashboard', icon: 'dashboard', perm: ['reports', 'read'] },
      { to: '/reports', label: 'Reports', icon: 'chart', perm: ['reports', 'read'] },
      { to: '/intelligence', label: 'BW AI Business Intelligence', icon: 'spark', perm: ['intelligence', 'read'] },
    ],
  },
  {
    title: 'Finance',
    items: [
      { to: '/transactions', label: 'Revenue & Expenses', icon: 'money', perm: ['revenue', 'read'] },
      { to: '/accounts', label: 'Accounts', icon: 'bank', perm: ['accounts', 'read'] },
    ],
  },
  {
    title: 'Assets & Business',
    items: [
      { to: '/vehicles', label: 'Vehicles, Machines & Equipment', icon: 'truck', perm: ['vehicles', 'read'] },
      { to: '/properties', label: 'Rental Houses', icon: 'home', perm: ['properties', 'read'] },
      { to: '/shop', label: 'Shop & Inventory', icon: 'shop', perm: ['shop', 'read'] },
      { to: '/ventures', label: 'Business Ventures', icon: 'pick', perm: ['ventures', 'read'] },
      // roles without Business Ventures access keep the direct link to the gold-mining project ledger
      { to: '/project', label: 'Gold-Mining Project', icon: 'pick', perm: ['projects', 'read'], hideIf: ['ventures', 'read'] },
    ],
  },
  {
    title: 'Administration',
    items: [
      { to: '/notifications', label: 'Notifications', icon: 'bell' },
      { to: '/imports', label: 'Import Center', icon: 'upload', perm: ['imports', 'create'] },
      { to: '/users', label: 'Users & Roles', icon: 'users', perm: ['users', 'read'] },
      { to: '/audit', label: 'Audit Trail', icon: 'log', perm: ['audit', 'read'] },
      { to: '/backup', label: 'Backup', icon: 'db', perm: ['backup', 'read'] },
      { to: '/profile', label: 'My Account', icon: 'user' },
    ],
  },
];

export function Layout() {
  const { user, logout, can } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  const unread = useQuery({
    queryKey: ['notifications', 'unread'],
    queryFn: () => api.get<NotificationItem[]>('/notifications', { unread_only: true, limit: 100 }),
    refetchInterval: 60_000,
  });

  return (
    <div className="app">
      <aside className={`sidebar${open ? ' open' : ''}`}>
        <div className="brand">
          <img src="/logo.png" alt="" />
          <div>
            <strong>BW Family Asset Manager</strong>
            <small>Admin console</small>
          </div>
        </div>
        <nav className="nav" aria-label="Main navigation">
          {sections.map((s) => {
            const items = s.items.filter((i) => (!i.perm || can(i.perm[0], i.perm[1])) && !(i.hideIf && can(i.hideIf[0], i.hideIf[1])));
            if (!items.length) return null;
            return (
              <div key={s.title}>
                <div className="nav-section">{s.title}</div>
                {items.map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.to === '/'}>
                    <Icon name={i.icon} />
                    <span style={{ flex: 1 }}>{i.label}</span>
                    {i.to === '/notifications' && (unread.data?.length ?? 0) > 0 && (
                      <span className="badge red" aria-label={`${unread.data?.length} unread`}>{unread.data?.length}</span>
                    )}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="sidebar-footer">
          <div className="who">{user?.full_name}</div>
          <div className="role">{user?.role.replace('_', ' ')}</div>
          <button className="btn btn-sm" style={{ marginTop: 10, width: '100%' }} onClick={logout}>Sign out</button>
        </div>
      </aside>
      {open && <button type="button" className="drawer-backdrop" aria-label="Close menu" onClick={() => setOpen(false)} />}
      <div className="main">
        <header className="topbar">
          <button className="btn btn-ghost icon-btn menu-btn" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>☰</button>
          <div className="spacer" />
          <span className="muted who-email">{user?.email}</span>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
