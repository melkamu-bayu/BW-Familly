import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.models.shop import (
    Product,
    Supplier,
    Customer,
    Purchase,
    Sale,
)
from app.schemas.shop import (
    ProductCreate,
    ProductUpdate,
    ProductOut,
    SupplierCreate,
    SupplierOut,
    CustomerCreate,
    CustomerOut,
    PurchaseCreate,
    PurchaseOut,
    SaleCreate,
    SaleOut,
    ShopDashboard,
)
from app.services.audit_service import log_action
from app.services.shop_service import get_shop_unit, record_purchase, record_sale
from app.services.financial_calculator import (
    INVENTORY_EXPENSE_CATEGORIES,
    stock_value,
    shop_gross_profit,
    total_expense,
)

router = APIRouter(prefix="/shop", tags=["shop"])


_get_shop_unit = get_shop_unit


def _product_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        business_unit_id=product.business_unit_id,
        name=product.name,
        sku=product.sku,
        barcode=product.barcode,
        unit=product.unit,
        purchase_price=float(product.purchase_price) if product.purchase_price is not None else None,
        selling_price=float(product.selling_price) if product.selling_price is not None else None,
        current_quantity=float(product.current_quantity),
        min_stock_level=float(product.min_stock_level),
        warehouse_location=product.warehouse_location,
        stock_value=stock_value(product),
    )


# ---------- Products ----------

@router.get("/products", response_model=list[ProductOut])
def list_products(
    low_stock_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "read")),
):
    stmt = select(Product).where(Product.deleted_at.is_(None))
    products = db.execute(stmt).scalars().all()
    if low_stock_only:
        products = [p for p in products if float(p.current_quantity) <= float(p.min_stock_level)]
    return [_product_out(p) for p in products]


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "create")),
):
    shop_unit = _get_shop_unit(db)
    product = Product(
        business_unit_id=shop_unit.id,
        name=payload.name,
        sku=payload.sku,
        barcode=payload.barcode,
        category_id=payload.category_id,
        unit=payload.unit,
        purchase_price=payload.purchase_price,
        selling_price=payload.selling_price,
        min_stock_level=payload.min_stock_level,
        warehouse_location=payload.warehouse_location,
    )
    db.add(product)
    db.flush()
    log_action(db, user_id=current_user.id, entity_type="product", entity_id=product.id, action="create",
               new_value={"name": payload.name})
    db.commit()
    db.refresh(product)
    return _product_out(product)


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "update")),
):
    product = db.get(Product, product_id)
    if product is None or product.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Product not found")
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(product, field, value)
    log_action(db, user_id=current_user.id, entity_type="product", entity_id=product.id, action="update",
               new_value={k: str(v) for k, v in updates.items()})
    db.commit()
    db.refresh(product)
    return _product_out(product)


# ---------- Suppliers & Customers ----------

@router.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "read")),
):
    return db.execute(select(Supplier)).scalars().all()


@router.post("/suppliers", response_model=SupplierOut, status_code=201)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "create")),
):
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.get("/customers", response_model=list[CustomerOut])
def list_customers(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "read")),
):
    return db.execute(select(Customer)).scalars().all()


@router.post("/customers", response_model=CustomerOut, status_code=201)
def create_customer(
    payload: CustomerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "create")),
):
    customer = Customer(**payload.model_dump())
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


# ---------- Purchases (increase stock) ----------

@router.post("/purchases", response_model=PurchaseOut, status_code=201)
def create_purchase(
    payload: PurchaseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "create")),
):
    existing = db.execute(
        select(Purchase).where(Purchase.invoice_number == payload.invoice_number)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    purchase = record_purchase(db, payload, current_user.id)
    db.commit()
    db.refresh(purchase)
    return purchase


# ---------- Sales (decrease stock) ----------

@router.post("/sales", response_model=SaleOut, status_code=201)
def create_sale(
    payload: SaleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "create")),
):
    existing = db.execute(
        select(Sale).where(Sale.invoice_number == payload.invoice_number)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    sale = record_sale(db, payload, current_user.id)
    db.commit()
    db.refresh(sale)
    return sale


# ---------- Purchase / sale history ----------

@router.get("/purchases", response_model=list[PurchaseOut])
def list_purchases(
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "read")),
):
    stmt = select(Purchase)
    if date_from:
        stmt = stmt.where(Purchase.purchase_date >= date_from)
    if date_to:
        stmt = stmt.where(Purchase.purchase_date <= date_to)
    stmt = stmt.order_by(Purchase.purchase_date.desc(), Purchase.created_at.desc())
    return db.execute(stmt.offset((page - 1) * per_page).limit(per_page)).scalars().all()


@router.get("/sales", response_model=list[SaleOut])
def list_sales(
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "read")),
):
    stmt = select(Sale)
    if date_from:
        stmt = stmt.where(Sale.sale_date >= date_from)
    if date_to:
        stmt = stmt.where(Sale.sale_date <= date_to)
    stmt = stmt.order_by(Sale.sale_date.desc(), Sale.created_at.desc())
    return db.execute(stmt.offset((page - 1) * per_page).limit(per_page)).scalars().all()


# ---------- Dashboard ----------

@router.get("/dashboard", response_model=ShopDashboard)
def shop_dashboard(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("shop", "read")),
):
    shop_unit = _get_shop_unit(db)
    gross = shop_gross_profit(db, shop_unit.id, date_from, date_to)
    opex = total_expense(db, business_unit_id=shop_unit.id, date_from=date_from, date_to=date_to,
                         exclude_categories=INVENTORY_EXPENSE_CATEGORIES)
    net = gross - opex

    # revenue and COGS individually, for display
    revenue_stmt = select(func.coalesce(func.sum(Sale.total_amount), 0)).where(Sale.business_unit_id == shop_unit.id)
    if date_from:
        revenue_stmt = revenue_stmt.where(Sale.sale_date >= date_from)
    if date_to:
        revenue_stmt = revenue_stmt.where(Sale.sale_date <= date_to)
    revenue = float(db.execute(revenue_stmt).scalar_one())
    cogs = revenue - gross

    low_stock_count = len([
        p for p in db.execute(select(Product).where(Product.deleted_at.is_(None))).scalars().all()
        if float(p.current_quantity) <= float(p.min_stock_level)
    ])

    return ShopDashboard(
        revenue=revenue,
        cost_of_goods_sold=cogs,
        gross_profit=gross,
        operating_expenses=opex,
        net_profit=net,
        low_stock_count=low_stock_count,
    )
