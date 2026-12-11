import { useCallback, useEffect, useRef, useState } from 'react';
import { api, IDLE_SIGNOUT_MESSAGE, onIdleLimit, setSignoutNotice } from '../lib/api';
import { useAuth } from '../lib/auth';
import { Modal } from './ui';

const HEARTBEAT_MS = 60_000;      // tell the server about activity at most once a minute
const ACTIVITY_EVENTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'scroll', 'touchstart'] as const;

/** Warning shown before sign-out: one minute, or half the limit when the limit is shorter than two minutes. */
export function warningMs(limitMs: number): number {
  return Math.min(60_000, Math.floor(limitMs / 2));
}

/**
 * Signs the user out after their chosen inactivity limit (1-15 minutes, default
 * 15) without keyboard, mouse, touch or scroll activity, with a warning first.
 * The limit follows changes made on any device (returned by each activity
 * heartbeat). The server enforces the same limit, so closing the tab, a
 * sleeping laptop or a page refresh cannot keep an idle session alive.
 */
export function IdleTimer() {
  const { user, logout } = useAuth();
  const [minutes, setMinutes] = useState(user?.idle_timeout_minutes ?? 15);
  const limitMs = minutes * 60_000;
  const lastActivity = useRef(Date.now());
  const lastHeartbeat = useRef(Date.now());
  const signingOut = useRef(false);
  const [remaining, setRemaining] = useState<number | null>(null);   // seconds left while warning

  useEffect(() => { if (user?.idle_timeout_minutes) setMinutes(user.idle_timeout_minutes); }, [user?.idle_timeout_minutes]);
  useEffect(() => onIdleLimit(setMinutes), []);

  const signOut = useCallback(async () => {
    if (signingOut.current) return;
    signingOut.current = true;
    setSignoutNotice(IDLE_SIGNOUT_MESSAGE);
    await logout('idle');
  }, [logout]);

  const heartbeat = useCallback(() => {
    lastHeartbeat.current = Date.now();
    api.post<{ idle_timeout_minutes: number }>('/auth/activity')
      .then((r) => { if (r?.idle_timeout_minutes) setMinutes(r.idle_timeout_minutes); })
      .catch(() => { /* offline: the local timer still applies; an ended session is handled by the API client */ });
  }, []);

  const continueSession = useCallback(() => {
    lastActivity.current = Date.now();
    setRemaining(null);
    heartbeat();
  }, [heartbeat]);

  useEffect(() => {
    if (!limitMs) return;
    const warnMs = warningMs(limitMs);
    const warningShown = { current: false };
    const onActivity = () => {
      if (warningShown.current) return;   // once warned, only "Continue Session" keeps the session
      lastActivity.current = Date.now();
      if (Date.now() - lastHeartbeat.current >= HEARTBEAT_MS) heartbeat();
    };
    for (const e of ACTIVITY_EVENTS) window.addEventListener(e, onActivity, { passive: true, capture: true });
    // Measured with Date.now(), so a background tab or a sleeping computer is
    // checked correctly as soon as the page runs again.
    const tick = () => {
      const idle = Date.now() - lastActivity.current;
      if (idle >= limitMs) {
        void signOut();
      } else if (idle >= limitMs - warnMs) {
        warningShown.current = true;
        setRemaining(Math.ceil((limitMs - idle) / 1000));
      } else {
        warningShown.current = false;
        setRemaining(null);
      }
    };
    tick();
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
    <Modal title="Your session is about to expire due to inactivity." onClose={continueSession}
      footer={<>
        <button className="btn" onClick={() => void signOut()}>Sign out now</button>
        <button className="btn btn-primary" autoFocus onClick={continueSession}>Continue Session</button>
      </>}>
      <p style={{ marginTop: 0 }} role="timer" aria-live="polite">
        You will be signed out in <strong>{remaining} second{remaining === 1 ? '' : 's'}</strong>. Your account is set to log out after {minutes} minute{minutes === 1 ? '' : 's'} of inactivity.
      </p>
    </Modal>
  );
}
