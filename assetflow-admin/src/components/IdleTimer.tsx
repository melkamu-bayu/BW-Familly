import { useCallback, useEffect, useRef, useState } from 'react';
import { api, setSignoutNotice } from '../lib/api';
import { useAuth } from '../lib/auth';
import { Modal } from './ui';

const WARN_SECONDS = 60;          // warning shown this long before sign-out
const HEARTBEAT_MS = 60_000;      // tell the server about activity at most once a minute
const ACTIVITY_EVENTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'scroll', 'touchstart'] as const;

/**
 * Signs the user out after the server's idle limit (default 15 minutes) without
 * keyboard, mouse, touch or scroll activity, with a one-minute warning. The
 * server enforces the same limit, so closing the tab or a sleeping laptop
 * cannot keep a session alive.
 */
export function IdleTimer() {
  const { user, logout } = useAuth();
  const limitMs = (user?.idle_timeout_minutes ?? 0) * 60_000;
  const lastActivity = useRef(Date.now());
  const lastHeartbeat = useRef(Date.now());
  const signingOut = useRef(false);
  const [remaining, setRemaining] = useState<number | null>(null);   // seconds left while warning

  const signOut = useCallback(async () => {
    if (signingOut.current) return;
    signingOut.current = true;
    setSignoutNotice(`You were signed out after ${limitMs / 60_000} minutes of inactivity.`);
    await logout('idle');
  }, [limitMs, logout]);

  const heartbeat = useCallback(() => {
    lastHeartbeat.current = Date.now();
    api.post('/auth/activity').catch(() => { /* an expired session is handled by the API client */ });
  }, []);

  const stay = useCallback(() => {
    lastActivity.current = Date.now();
    setRemaining(null);
    heartbeat();
  }, [heartbeat]);

  useEffect(() => {
    if (!limitMs) return;
    lastActivity.current = Date.now();
    const warningShown = { current: false };
    const onActivity = () => {
      if (warningShown.current) return;   // once warned, only "Stay signed in" keeps the session
      lastActivity.current = Date.now();
      if (Date.now() - lastHeartbeat.current >= HEARTBEAT_MS) heartbeat();
    };
    for (const e of ACTIVITY_EVENTS) window.addEventListener(e, onActivity, { passive: true, capture: true });
    // Time is measured with Date.now(), so a hidden tab or a sleeping computer is
    // checked correctly as soon as the page runs again.
    const tick = () => {
      const idle = Date.now() - lastActivity.current;
      if (idle >= limitMs) {
        void signOut();
      } else if (idle >= limitMs - WARN_SECONDS * 1000) {
        warningShown.current = true;
        setRemaining(Math.ceil((limitMs - idle) / 1000));
      } else {
        warningShown.current = false;
        setRemaining(null);
      }
    };
    const timer = window.setInterval(tick, 1000);
    document.addEventListener('visibilitychange', tick);
    return () => {
      for (const e of ACTIVITY_EVENTS) window.removeEventListener(e, onActivity, { capture: true });
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [limitMs, heartbeat, signOut]);

  if (remaining === null) return null;
  return (
    <Modal title="Are you still there?" onClose={stay}
      footer={<>
        <button className="btn" onClick={() => void signOut()}>Sign out now</button>
        <button className="btn btn-primary" autoFocus onClick={stay}>Stay signed in</button>
      </>}>
      <p style={{ marginTop: 0 }} role="timer" aria-live="polite">
        For your security you will be signed out in <strong>{remaining} second{remaining === 1 ? '' : 's'}</strong> because there has been no activity for {limitMs / 60_000 - 1} minutes.
      </p>
    </Modal>
  );
}
