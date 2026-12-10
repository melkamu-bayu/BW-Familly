"""
Seeds the database with:
  - Roles + permission matrix (Section 19)
  - A super_admin user
  - Default financial accounts (Cash, Bank)
  - The exact business structure from Section 31: six vehicles, two houses,
    one Construction Materials Shop, one Gold-Mining Project -- as DATA rows,
    never hard-coded application logic.

Run with:  python -m app.seed
"""
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.identity import Role, Permission, User
from app.models.business import BusinessCategory, BusinessUnit, Vehicle, Property, Project
from app.models.financial import Account

# Machines are heavy equipment (excavators etc.) -- structurally identical to
# Vehicles (same `vehicles` table/model: plate/asset number, mileage, status,
# financials), but tracked as a distinct business category so they show up
# separately everywhere (API filtering via ?category=, dashboard tiles,
# asset lists) instead of being lumped in with road vehicles.
MACHINE_NAMES = [
    "EX-3952",
    "EX-4541",
]
VEHICLE_NAMES = [
    "A28405/01001",
    "A26401/15598",
    "A19876/35760",
    "Land-Cruiser",
    "Apache-Motor",
]

HOUSE_NAMES = ["Kush-House", "Kosober-House"]

DOMAIN_RESOURCES = ["vehicles", "properties", "shop", "projects"]

# Development-only default; production requires SEED_ADMIN_PASSWORD.
DEV_ADMIN_PASSWORD = "ChangeMe123!"

ROLE_PERMISSIONS = {
    "super_admin": None,  # bypassed entirely in dependencies.require_permission
    "manager": [
        ("revenue", "create"), ("revenue", "read"), ("revenue", "update"), ("revenue", "delete"),
        ("expense", "create"), ("expense", "read"), ("expense", "update"), ("expense", "delete"),
        ("accounts", "read"), ("accounts", "update"),
        ("reports", "read"),
        ("audit", "read"),
        ("notifications", "generate"),
        ("intelligence", "read"), ("intelligence", "generate"),
        ("imports", "create"), ("ventures", "read"),
        *[(r, a) for r in DOMAIN_RESOURCES for a in ("create", "read", "update")],
    ],
    "accountant": [
        ("revenue", "create"), ("revenue", "read"), ("revenue", "update"),
        ("expense", "create"), ("expense", "read"), ("expense", "update"),
        ("accounts", "read"),
        ("reports", "read"),
        ("audit", "read"),
        ("intelligence", "read"),
        ("imports", "create"), ("ventures", "read"),
        *[(r, "read") for r in DOMAIN_RESOURCES],
    ],
    "staff": [
        ("revenue", "create"), ("revenue", "read"),
        ("expense", "create"), ("expense", "read"),
        *[(r, "create") for r in DOMAIN_RESOURCES],
        *[(r, "read") for r in DOMAIN_RESOURCES],
        ("ventures", "read"),
    ],
    "viewer": [
        ("revenue", "read"),
        ("expense", "read"),
        ("reports", "read"),
        *[(r, "read") for r in DOMAIN_RESOURCES],
        ("ventures", "read"),
    ],
}


def seed(db: Session) -> None:
    # --- Roles & permissions ---
    roles: dict[str, Role] = {}
    for role_name in ROLE_PERMISSIONS:
        role = db.query(Role).filter(Role.name == role_name).one_or_none()
        if role is None:
            role = Role(name=role_name)
            db.add(role)
            db.flush()
        roles[role_name] = role

    for role_name, perms in ROLE_PERMISSIONS.items():
        if not perms:
            continue
        for resource, action in perms:
            exists = (
                db.query(Permission)
                .filter(Permission.role_id == roles[role_name].id, Permission.resource == resource, Permission.action == action)
                .one_or_none()
            )
            if exists is None:
                db.add(Permission(role_id=roles[role_name].id, resource=resource, action=action))

    # --- Initial super_admin (only if no super_admin exists at all) ---
    has_super_admin = (
        db.query(User).filter(User.role_id == roles["super_admin"].id, User.deleted_at.is_(None)).count() > 0
    )
    if not has_super_admin:
        password = settings.SEED_ADMIN_PASSWORD
        if not password:
            if settings.is_production:
                raise SystemExit(
                    "Refusing to create the initial super_admin with a default password in production. "
                    "Set SEED_ADMIN_PASSWORD (and optionally SEED_ADMIN_EMAIL) and re-run the seed."
                )
            password = DEV_ADMIN_PASSWORD
        db.add(User(
            full_name="Admin User",
            email=settings.SEED_ADMIN_EMAIL.strip().lower(),
            password_hash=hash_password(password),
            role_id=roles["super_admin"].id,
        ))
        created_admin_email = settings.SEED_ADMIN_EMAIL
    else:
        created_admin_email = None
        admin = db.query(User).filter(User.email == "admin@assetflow.app").one_or_none()
        if admin is not None and admin.full_name == "System Administrator":
            # One-time cosmetic correction of an earlier placeholder name.
            admin.full_name = "Admin User"

    # --- Default accounts ---
    if db.query(Account).count() == 0:
        db.add(Account(name="Main Cash", account_type="cash", currency="ETB"))
        db.add(Account(name="Main Bank Account", account_type="bank", currency="ETB"))

    # --- Business categories ---
    categories = {}
    for code, name in [
        ("VEHICLES", "Vehicles"),
        ("MACHINES", "Machines"),
        ("RENTAL_HOUSES", "Houses"),
        ("SHOP", "Shops"),
        ("PROJECT", "Business Ventures"),
        ("EQUIPMENT", "Equipment"),
        ("ELECTRONICS", "Electronics"),
        ("FURNITURE", "Furniture"),
        ("OTHER_ASSETS", "Other assets"),
    ]:
        cat = db.query(BusinessCategory).filter(BusinessCategory.code == code).one_or_none()
        if cat is None:
            cat = BusinessCategory(code=code, name=name)
            db.add(cat)
            db.flush()
        categories[code] = cat

    # NOTE: an earlier version hard-deleted revenue/expense/maintenance rows
    # for a list of "incorrect" unit names on every boot, without recomputing
    # account balances. Seeding must never destroy financial data, so that
    # cleanup was removed; see scripts/legacy_unit_cleanup.md for the safe,
    # manual procedure if any of those legacy units still exist.

    # --- Vehicles (Section 31) ---
    for name in VEHICLE_NAMES:
        unit = db.query(BusinessUnit).filter(BusinessUnit.name == name, BusinessUnit.unit_type == "vehicle").one_or_none()
        if unit is None:
            unit = BusinessUnit(category_id=categories["VEHICLES"].id, unit_type="vehicle", name=name)
            db.add(unit)
            db.flush()
            db.add(Vehicle(business_unit_id=unit.id, status="active"))

    # --- Machines (heavy equipment, separate category from Vehicles) ---
    for name in MACHINE_NAMES:
        unit = db.query(BusinessUnit).filter(BusinessUnit.name == name, BusinessUnit.unit_type == "vehicle").one_or_none()
        if unit is None:
            unit = BusinessUnit(category_id=categories["MACHINES"].id, unit_type="vehicle", name=name)
            db.add(unit)
            db.flush()
            db.add(Vehicle(business_unit_id=unit.id, status="active"))

    # --- Rental houses (Section 31) ---
    for name in HOUSE_NAMES:
        unit = db.query(BusinessUnit).filter(BusinessUnit.name == name, BusinessUnit.unit_type == "property").one_or_none()
        if unit is None:
            unit = BusinessUnit(category_id=categories["RENTAL_HOUSES"].id, unit_type="property", name=name)
            db.add(unit)
            db.flush()
            # monthly_rent left at a placeholder; must be set via the Property Management screen (Section 5).
            db.add(Property(business_unit_id=unit.id, monthly_rent=0, status="vacant"))

    # --- Construction Materials Shop (single unit, Section 6/31) ---
    shop_unit = db.query(BusinessUnit).filter(BusinessUnit.unit_type == "shop").one_or_none()
    if shop_unit is None:
        shop_unit = BusinessUnit(category_id=categories["SHOP"].id, unit_type="shop", name="Shops")
        db.add(shop_unit)
        db.flush()

    # --- Business Ventures ---
    from app.models.ventures import BusinessType, BusinessVenture

    def gold_type() -> BusinessType:
        gold = db.query(BusinessType).filter(func.lower(BusinessType.name) == "gold mining").one_or_none()
        if gold is None:
            gold = BusinessType(name="Gold Mining", description="Artisanal and small-scale gold mining and processing.", sort_order=10)
            db.add(gold)
            db.flush()
        return gold

    # Existing installations: a gold-mining project from the retired project
    # ledger is linked to a Gold Mining business (once; admin edits are never undone).
    for project in db.query(Project).all():
        exists = db.query(BusinessVenture).filter(
            (BusinessVenture.project_id == project.id) | (BusinessVenture.business_unit_id == project.business_unit_id)).first()
        if exists is None:
            unit = db.get(BusinessUnit, project.business_unit_id)
            db.add(BusinessVenture(
                business_unit_id=project.business_unit_id, project_id=project.id, business_type_id=gold_type().id,
                name="Gold Mining Project" if unit.name in ("Projects", "Project") else unit.name,
                description="Gold-mining business. Record its revenue and expenses under Revenue & Expenses.",
                status="active"))
            db.flush()

    # New installations start with one Gold Mining business (no project ledger).
    if db.query(BusinessVenture).count() == 0:
        unit = BusinessUnit(category_id=categories["PROJECT"].id, unit_type="venture", name="Gold Mining Project", status="active")
        db.add(unit)
        db.flush()
        db.add(BusinessVenture(business_unit_id=unit.id, business_type_id=gold_type().id, name="Gold Mining Project",
                               description="Gold-mining business. Record its revenue and expenses under Revenue & Expenses.",
                               status="planning"))
        db.flush()

    db.commit()
    print("Seed complete.")
    if created_admin_email:
        print(f"Created initial super_admin {created_admin_email}. Change its password after first sign-in.")


if __name__ == "__main__":
    # Schema is managed exclusively by Alembic (`alembic upgrade head`).
    with SessionLocal() as session:
        seed(session)
