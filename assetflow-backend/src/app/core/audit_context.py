"""Per-request context for audit records (request id, client IP, acting user).
Set by the HTTP middleware and by get_current_user; read by log_action."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    id: object
    name: str
    role: str | None


request_id_var: ContextVar[str | None] = ContextVar("audit_request_id", default=None)
client_ip_var: ContextVar[str | None] = ContextVar("audit_client_ip", default=None)
actor_var: ContextVar[Actor | None] = ContextVar("audit_actor", default=None)


def client_ip(request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        # The right-most entry is the one added by our reverse proxy; entries to
        # its left are supplied by the client and can be forged.
        return fwd.split(",")[-1].strip()[:64]
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()[:64]
    return request.client.host[:64] if request.client else None
