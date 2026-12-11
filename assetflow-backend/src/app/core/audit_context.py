"""Per-request context for audit records (request id, client IP, acting user).
Set by the HTTP middleware and by get_current_user; read by log_action."""
from __future__ import annotations

import ipaddress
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


def _internal(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True   # not an address: never treat it as the client
    return a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a in _CGNAT


_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def client_ip(request) -> str | None:
    """The address of the person's device as seen by our edge.

    Requests pass through several proxies on the hosting platform, each adding
    the address it received from to X-Forwarded-For. Walking the chain from the
    right (the hops we trust) and skipping internal proxy addresses gives the
    first public address, i.e. the client. Anything further left was supplied
    by the client itself and is ignored, so it cannot be forged.
    """
    chain = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",") if p.strip()]
    peer = request.client.host if request.client else None
    hops = chain + ([peer] if peer else [])
    for ip in reversed(hops):
        if not _internal(ip):
            return ip[:64]
    real = (request.headers.get("x-real-ip") or "").strip()
    if real and not _internal(real):
        return real[:64]
    # every hop is internal (a private network): the left-most one is the device
    if hops:
        return hops[0][:64]
    return real[:64] if real else None
