import { lazy, Suspense, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './lib/auth';
import { ApiError } from './lib/api';
import { Loading, ToastProvider } from './components/ui';
import { Layout } from './components/Layout';
import Login from './pages/Login';

const Dashboard = lazy(() => import('./pages/Dashboard'));
const Transactions = lazy(() => import('./pages/Transactions'));
const Accounts = lazy(() => import('./pages/Accounts'));
const Vehicles = lazy(() => import('./pages/Vehicles'));
const Properties = lazy(() => import('./pages/Properties'));
const Shop = lazy(() => import('./pages/Shop'));
const Ventures = lazy(() => import('./pages/Ventures'));
const Reports = lazy(() => import('./pages/Reports'));
const Intelligence = lazy(() => import('./pages/Intelligence'));
const Imports = lazy(() => import('./pages/Imports'));
const Notifications = lazy(() => import('./pages/Admin').then((m) => ({ default: m.Notifications })));
const Users = lazy(() => import('./pages/Admin').then((m) => ({ default: m.Users })));
const Audit = lazy(() => import('./pages/Admin').then((m) => ({ default: m.Audit })));
const Backup = lazy(() => import('./pages/Admin').then((m) => ({ default: m.Backup })));
const Profile = lazy(() => import('./pages/Admin').then((m) => ({ default: m.Profile })));

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
    },
  },
});

function Guard({ perm, children }: { perm?: [string, string]; children: ReactNode }) {
  const { can } = useAuth();
  if (perm && !can(perm[0], perm[1])) {
    return <div className="card card-body"><div className="alert warn">Your role does not have access to this page.</div></div>;
  }
  return <Suspense fallback={<div className="card"><Loading /></div>}>{children}</Suspense>;
}

function Shell() {
  const { status, can } = useAuth();
  if (status === 'loading') return <div style={{ display: 'grid', placeItems: 'center', height: '100vh' }}><span className="spinner" aria-label="Loading" /></div>;
  if (status === 'anonymous') return <Login />;
  const home = can('reports', 'read') ? <Guard><Dashboard /></Guard> : <Navigate to={can('revenue', 'read') ? '/transactions' : '/profile'} replace />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={home} />
        <Route path="transactions" element={<Guard perm={['revenue', 'read']}><Transactions /></Guard>} />
        <Route path="accounts" element={<Guard perm={['accounts', 'read']}><Accounts /></Guard>} />
        <Route path="vehicles" element={<Guard perm={['vehicles', 'read']}><Vehicles /></Guard>} />
        <Route path="properties" element={<Guard perm={['properties', 'read']}><Properties /></Guard>} />
        <Route path="shop" element={<Guard perm={['shop', 'read']}><Shop /></Guard>} />
        <Route path="ventures" element={<Guard perm={['ventures', 'read']}><Ventures /></Guard>} />
        {/* the gold-mining project ledger is retired; old links land on Business Ventures */}
        <Route path="project" element={<Navigate to="/ventures" replace />} />
        <Route path="reports" element={<Guard perm={['reports', 'read']}><Reports /></Guard>} />
        <Route path="intelligence" element={<Guard perm={['intelligence', 'read']}><Intelligence /></Guard>} />
        <Route path="imports" element={<Guard perm={['imports', 'create']}><Imports /></Guard>} />
        <Route path="notifications" element={<Guard><Notifications /></Guard>} />
        <Route path="users" element={<Guard perm={['users', 'read']}><Users /></Guard>} />
        <Route path="audit" element={<Guard perm={['audit', 'read']}><Audit /></Guard>} />
        <Route path="backup" element={<Guard perm={['backup', 'read']}><Backup /></Guard>} />
        <Route path="profile" element={<Guard><Profile /></Guard>} />
        <Route path="*" element={<div className="card card-body"><h2>Page not found</h2></div>} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Shell />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
