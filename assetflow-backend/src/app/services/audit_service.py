import logging
import uuid

from sqlalchemy.orm import Session

from app.core.audit_context import actor_var, client_ip_var, request_id_var
from app.models.support import AuditLog

log = logging.getLogger("assetflow.audit")

# entity_type -> module shown in the Audit Trail (used when a caller gives none)
MODULES = {
    "user": "users", "role": "users",
    "business_type": "business_ventures", "business_venture": "business_ventures", "venture_asset": "business_ventures",
    "revenue_transaction": "finance", "expense_transaction": "finance", "account": "finance", "account_transfer": "finance",
    "product": "shop", "purchase": "shop", "sale": "shop", "customer": "shop", "supplier": "shop", "product_category": "shop",
    "vehicle": "assets", "property": "assets", "tenant": "assets", "business_unit": "assets", "maintenance": "assets",
    "project": "business_ventures", "project_transaction": "business_ventures",
    "import_batch": "imports",
    "session": "auth",
}


def _actor_fields(db: Session, user_id):
    actor = actor_var.get()
    if actor is not None and user_id is not None and str(actor.id) == str(user_id):
        return actor.name, actor.role
    if user_id is None:
        return None, None
    from app.models.identity import Role, User
    u = db.get(User, user_id)
    if u is None:
        return None, None
    role = db.get(Role, u.role_id)
    return u.full_name, role.name if role else None


def log_action(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    previous_value: dict | None = None,
    new_value: dict | None = None,
    module: str | None = None,
    entity_name: str | None = None,
    result: str = "success",
) -> AuditLog:
    """
    Adds an AuditLog row to the current session WITHOUT committing.
    Callers must commit as part of the same transaction as the actual
    mutation, so a change can never exist without its audit trail.
    Actor name/role, request id and IP are captured at write time so the
    record keeps its meaning even if the acting account is deleted later.
    """
    name, role = _actor_fields(db, user_id)
    entry = AuditLog(
        user_id=user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        previous_value=previous_value,
        new_value=new_value,
        actor_name=name,
        actor_role=role,
        module=module or MODULES.get(entity_type),
        entity_name=(entity_name or None) and str(entity_name)[:200],
        request_id=request_id_var.get(),
        ip_address=client_ip_var.get(),
        result=result,
    )
    db.add(entry)
    return entry


def log_failure(*, user_id, entity_type: str, entity_id: uuid.UUID, action: str, reason: str,
                module: str | None = None, entity_name: str | None = None, result: str = "denied") -> None:
    """Records a refused/failed sensitive operation in its OWN transaction,
    so the record survives even though the request itself is rolled back."""
    from app.core.database import SessionLocal
    try:
        with SessionLocal() as s:
            log_action(s, user_id=user_id, entity_type=entity_type, entity_id=entity_id, action=action,
                       new_value={"reason": reason}, module=module, entity_name=entity_name, result=result)
            s.commit()
    except Exception:  # noqa: BLE001 - never let audit failure mask the original error
        log.exception("could not record failed operation %s on %s", action, entity_type)
