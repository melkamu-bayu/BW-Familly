"""Sign-in sessions built on the rotating refresh tokens.

A session is one sign-in: every refresh-token row it produces shares one
session_id. The active row of a session is its newest non-revoked, unexpired
token. Access tokens carry the session id (`sid`), so a revoked session also
loses API access immediately, not only when its access token expires.
"""
from __future__ import annotations

import re
import threading
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit_context import client_ip
from app.models.identity import RefreshToken

TOUCH_INTERVAL = timedelta(seconds=60)   # how often last activity is written
BACKGROUND_HEADER = "x-background-request"   # automatic polling: not user activity


IDLE_MIN, IDLE_MAX = 1, 15                 # minutes; 15 is also the default
IDLE_OPTIONS = (1, 2, 3, 5, 10, 15)        # offered in the apps (the API accepts any whole minute 1-15)


def default_idle_minutes() -> int:
    from app.core.config import settings
    return min(max(int(settings.SESSION_IDLE_TIMEOUT_MINUTES or IDLE_MAX), IDLE_MIN), IDLE_MAX)


def effective_idle_minutes(user_pref: int | None) -> int:
    """The user's choice, or the default; never above 15 even if the database says otherwise."""
    if user_pref is None:
        return default_idle_minutes()
    return min(max(int(user_pref), IDLE_MIN), IDLE_MAX)


def user_idle_minutes(db: Session, user_id: uuid.UUID) -> int:
    from app.models.identity import User
    return effective_idle_minutes(db.execute(select(User.idle_timeout_minutes).where(User.id == user_id)).scalar())


def last_activity(row: RefreshToken) -> datetime:
    t = row.last_used_at or row.created_at or now()
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def is_idle(row: RefreshToken, minutes: int) -> bool:
    return now() - last_activity(row) > timedelta(minutes=minutes)


def now() -> datetime:
    return datetime.now(timezone.utc)


def request_meta(request: Request | None) -> dict:
    if request is None:
        return {"user_agent": None, "ip_address": None}
    ua = (request.headers.get("user-agent") or "")[:300] or None
    return {"user_agent": ua, "ip_address": (client_ip(request) or "")[:64] or None}


def active_session_rows(db: Session, user_id: uuid.UUID, session_id: uuid.UUID | None = None):
    stmt = select(RefreshToken).where(
        RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False), RefreshToken.expires_at > now(),
        RefreshToken.session_id.is_not(None),
    )
    if session_id is not None:
        stmt = stmt.where(RefreshToken.session_id == session_id)
    rows = db.execute(stmt.order_by(RefreshToken.created_at.desc())).scalars().all()
    if not rows:
        return rows
    # Idle sessions are over even before anything revokes them: the newest token
    # of a session carries its last activity. The user's own limit applies to
    # every one of their sessions, each measured on its own activity.
    minutes = user_idle_minutes(db, user_id)
    newest: dict = {}
    for r in rows:
        newest.setdefault(r.session_id, r)
    idle = {sid for sid, r in newest.items() if is_idle(r, minutes)}
    return [r for r in rows if r.session_id not in idle]


def session_is_active(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> RefreshToken | None:
    rows = active_session_rows(db, user_id, session_id)
    return rows[0] if rows else None


def revoke_sessions(db: Session, user_id: uuid.UUID, *, only: uuid.UUID | None = None, keep: uuid.UUID | None = None) -> int:
    """Revokes every token of the user's sessions (optionally one session, or all but one). Returns sessions ended."""
    q = db.query(RefreshToken).filter(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
    if only is not None:
        q = q.filter(RefreshToken.session_id == only)
    if keep is not None:
        q = q.filter((RefreshToken.session_id != keep) | RefreshToken.session_id.is_(None))
    ended = {r.session_id or r.id for r in q.filter(RefreshToken.expires_at > now()).all()}
    q.update({"revoked": True}, synchronize_session=False)
    return len(ended)


# --------------------------------------------------------------- device description

_BROWSERS = [("Edg/", "Microsoft Edge"), ("OPR/", "Opera"), ("SamsungBrowser/", "Samsung Internet"), ("Firefox/", "Firefox"),
             ("CriOS/", "Chrome"), ("FxiOS/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")]


def describe_device(ua: str | None) -> dict:
    """Best-effort, from the User-Agent only. Unknown parts are None, never guessed."""
    if not ua:
        return {"browser": None, "os": None, "device_type": None, "client": None}
    if ua.startswith("Dart/") or "BWFamilyAssetManager" in ua:
        client = "BW Family mobile app"
        os_ = "Android" if "android" in ua.lower() else ("iOS" if "ios" in ua.lower() else None)
        return {"browser": None, "os": os_, "device_type": "Mobile app", "client": client}
    browser = next((name for token, name in _BROWSERS if token in ua), None)
    os_ = None
    if "Windows NT" in ua:
        os_ = "Windows"
    elif "Android" in ua:
        m = re.search(r"Android (\d+)", ua)
        os_ = f"Android {m.group(1)}" if m else "Android"
    elif "iPhone" in ua or "iPad" in ua:
        m = re.search(r"OS (\d+)_", ua)
        os_ = f"iOS {m.group(1)}" if m else "iOS"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        os_ = "macOS"
    elif "CrOS" in ua:
        os_ = "ChromeOS"
    elif "Linux" in ua:
        os_ = "Linux"
    if "iPad" in ua or ("Android" in ua and "Mobile" not in ua):
        dtype = "Tablet"
    elif "Mobi" in ua or "iPhone" in ua:
        dtype = "Phone"
    elif os_ in ("Windows", "macOS", "Linux", "ChromeOS"):
        dtype = "Computer"
    else:
        dtype = None
    client = " on ".join(x for x in (browser, os_) if x) or None
    return {"browser": browser, "os": os_, "device_type": dtype, "client": client}


# --------------------------------------------------------------- rate limiting

class _Window:
    """In-process fixed-window limiter for sensitive account actions.

    The deployment has no shared limiter (Redis/Cloudflare) configured, so this
    gives per-process protection; it complements, not replaces, a shared one.
    """

    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, seconds: int) -> bool:
        t = time.monotonic()
        with self._lock:
            hits = [x for x in self._hits[key] if t - x < seconds]
            allowed = len(hits) < limit
            if allowed:
                hits.append(t)
            self._hits[key] = hits
            if len(self._hits) > 10000:   # bound memory
                for k in list(self._hits)[:5000]:
                    self._hits.pop(k, None)
            return allowed


_limiter = _Window()


def rate_limit(key: str, limit: int = 20, seconds: int = 60) -> None:
    if not _limiter.hit(key, limit, seconds):
        raise HTTPException(status_code=429, detail="Too many requests. Wait a minute and try again.")
