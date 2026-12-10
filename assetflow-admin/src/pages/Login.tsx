import { useState, type FormEvent } from 'react';
import { useAuth } from '../lib/auth';
import { ApiError, takeSignoutNotice } from '../lib/api';
import { Field } from '../components/ui';

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice] = useState(() => takeSignoutNotice());

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError('Enter your email and password.');
      return;
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) {
      setError('Enter a valid email address.');
      return;
    }
    setBusy(true);
    try {
      await login(email, password);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setError('Incorrect email or password.');
      else if (err instanceof ApiError && err.status === 429) setError('Too many failed attempts. Try again in a few minutes.');
      else setError(err instanceof Error ? err.message : 'Sign-in failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-hero">
        <div className="brand" style={{ padding: 0 }}>
          <img src="/logo.png" alt="" />
          <strong>BW Family Asset Manager</strong>
        </div>
        <div>
          <h1>Run every vehicle, house, shop and business venture from one console.</h1>
          <ul>
            <li>Live revenue, expenses and account balances</li>
            <li>Fleet, rental, inventory and business venture performance</li>
            <li>Role-based access with a full audit trail</li>
          </ul>
        </div>
        <small style={{ color: '#8ea3c6' }}>Same data as the BW Family Asset Manager mobile app.</small>
      </section>
      <section className="login-panel">
        <form className="login-card stack" onSubmit={submit} noValidate>
          <div>
            <h2>Sign in</h2>
            <p className="muted" style={{ margin: 0 }}>Use your BW Family Asset Manager account.</p>
          </div>
          {notice && !error && <div className="alert info" role="status">{notice}</div>}
          {error && <div className="alert error" role="alert">{error}</div>}
          <Field label="Email">
            {(id) => <input id={id} className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <Field label="Password">
            {(id) => <input id={id} className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <button className="btn btn-primary" type="submit" disabled={busy} style={{ height: 40 }}>
            {busy ? <span className="spinner" /> : 'Sign in'}
          </button>
          <p className="muted" style={{ margin: 0, fontSize: 12.5 }}>
            Forgot your password? Ask an administrator to reset it under Users &amp; Roles.
          </p>
        </form>
      </section>
    </div>
  );
}
