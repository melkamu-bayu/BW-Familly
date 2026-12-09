"""Shop purchase and sale recording (stock + ledger), shared by the manual
endpoints and the bulk import. Rules (unchanged from the original endpoints):

- every stock change writes an InventoryTransaction row and updates the
  cached Product.current_quantity (rows locked in a stable order);
- a sale may not take stock below zero;
- a *paid* purchase posts an `inventory_purchase` expense and a *paid* sale a
  `product_sales` revenue on the given account (balance recomputed);
- an unpaid (pending/partial) purchase adds to the supplier's payable and an
  unpaid sale to the customer's outstanding balance.

Nothing here commits; the caller owns the transaction.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.business import BusinessUnit
from app.models.financial import ExpenseTransaction, RevenueTransaction
from app.models.shop import Customer, InventoryTransaction, Product, Purchase, PurchaseItem, Sale, SaleItem, Supplier
from app.schemas.shop import PurchaseCreate, SaleCreate
from app.services.audit_service import log_action
from app.services.financial_calculator import recompute_account_balance
from app.services.lookups import require_account
from app.services.transaction_code import generate_transaction_code


def get_shop_unit(db: Session) -> BusinessUnit:
    unit = db.execute(select(BusinessUnit).where(BusinessUnit.unit_type == "shop")).scalar_one_or_none()
    if unit is None:
        raise HTTPException(status_code=404, detail="The shop has not been set up yet")
    return unit


def lock_product(db: Session, product_id: uuid.UUID) -> Product | None:
    return db.execute(select(Product).where(Product.id == product_id).with_for_update()).scalar_one_or_none()


_get_shop_unit = get_shop_unit
_lock_product = lock_product


def record_purchase(db: Session, payload: PurchaseCreate, user_id: uuid.UUID | None) -> Purchase:
    shop_unit = _get_shop_unit(db)
    if payload.payment_status == "paid":
        require_account(db, payload.account_id)
    total_cost = sum(item.quantity * item.unit_price for item in payload.items)

    purchase = Purchase(
        invoice_number=payload.invoice_number,
        supplier_id=payload.supplier_id,
        business_unit_id=shop_unit.id,
        total_cost=total_cost,
        payment_status=payload.payment_status,
        purchase_date=payload.purchase_date,
        created_by=user_id,
    )
    db.add(purchase)
    db.flush()

    for item in sorted(payload.items, key=lambda i: str(i.product_id)):
        product = _lock_product(db, item.product_id)
        if product is None or product.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")

        line_total = item.quantity * item.unit_price
        db.add(PurchaseItem(
            purchase_id=purchase.id, product_id=item.product_id,
            quantity=item.quantity, unit_price=item.unit_price, line_total=line_total,
        ))

        new_qty = float(product.current_quantity) + item.quantity
        product.current_quantity = new_qty
        db.add(InventoryTransaction(
            product_id=product.id, txn_type="purchase", reference_id=purchase.id,
            quantity_change=item.quantity, resulting_quantity=new_qty,
        ))

    # If paid now, record it as a shop expense so it flows through the shared financial pipeline.
    if payload.payment_status == "paid":
        code = generate_transaction_code(db, prefix="EXP", table_name="expense_transactions",
                                          code_column=ExpenseTransaction.transaction_code)
        db.add(ExpenseTransaction(
            transaction_code=code,
            business_unit_id=shop_unit.id,
            account_id=payload.account_id,
            supplier_id=payload.supplier_id,
            category="inventory_purchase",
            description=f"Purchase invoice {payload.invoice_number}",
            amount=total_cost,
            txn_date=payload.purchase_date,
            idempotency_key=payload.idempotency_key,
            created_by=user_id,
        ))
        db.flush()
        recompute_account_balance(db, payload.account_id)
    elif payload.supplier_id:
        supplier = db.get(Supplier, payload.supplier_id)
        if supplier:
            supplier.outstanding_payable = float(supplier.outstanding_payable) + total_cost

    log_action(db, user_id=user_id, entity_type="purchase", entity_id=purchase.id, action="create",
               new_value={"invoice_number": payload.invoice_number, "total_cost": str(total_cost)})
    return purchase


def record_sale(db: Session, payload: SaleCreate, user_id: uuid.UUID | None) -> Sale:
    shop_unit = _get_shop_unit(db)
    if payload.payment_status == "paid":
        require_account(db, payload.account_id)

    # Validate stock availability before committing any writes. Quantities are
    # totalled per product first: the same product on two lines must not each
    # be checked against the full stock on hand (that allows overselling).
    requested: dict[uuid.UUID, float] = {}
    for item in payload.items:
        requested[item.product_id] = requested.get(item.product_id, 0.0) + item.quantity

    products_by_id = {}
    # Lock the product rows (in a stable order, to avoid deadlocks) so two
    # concurrent sales cannot both pass the stock check and oversell.
    for product_id, needed in sorted(requested.items(), key=lambda kv: str(kv[0])):
        product = _lock_product(db, product_id)
        if product is None or product.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Product {product_id} not found")
        if float(product.current_quantity) < needed:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient stock for '{product.name}': have {product.current_quantity}, need {needed}",
            )
        products_by_id[product_id] = product

    subtotal = sum(item.quantity * item.unit_price for item in payload.items)
    if payload.discount > subtotal:
        raise HTTPException(status_code=400, detail="Discount cannot exceed the sale subtotal")
    total_amount = subtotal - payload.discount

    sale = Sale(
        invoice_number=payload.invoice_number,
        customer_id=payload.customer_id,
        business_unit_id=shop_unit.id,
        total_amount=total_amount,
        discount=payload.discount,
        payment_method=payload.payment_method,
        payment_status=payload.payment_status,
        sale_date=payload.sale_date,
        created_by=user_id,
    )
    db.add(sale)
    db.flush()

    for item in payload.items:
        product = products_by_id[item.product_id]
        line_total = item.quantity * item.unit_price
        db.add(SaleItem(
            sale_id=sale.id, product_id=item.product_id,
            quantity=item.quantity, unit_price=item.unit_price, line_total=line_total,
        ))
        new_qty = float(product.current_quantity) - item.quantity
        product.current_quantity = new_qty
        db.add(InventoryTransaction(
            product_id=product.id, txn_type="sale", reference_id=sale.id,
            quantity_change=-item.quantity, resulting_quantity=new_qty,
        ))

    if payload.payment_status == "paid":
        code = generate_transaction_code(db, prefix="REV", table_name="revenue_transactions",
                                          code_column=RevenueTransaction.transaction_code)
        db.add(RevenueTransaction(
            transaction_code=code,
            business_unit_id=shop_unit.id,
            account_id=payload.account_id,
            customer_id=payload.customer_id,
            category="product_sales",
            description=f"Sale invoice {payload.invoice_number}",
            amount=total_amount,
            payment_method=payload.payment_method,
            txn_date=payload.sale_date,
            idempotency_key=payload.idempotency_key,
            created_by=user_id,
        ))
        db.flush()
        recompute_account_balance(db, payload.account_id)
    elif payload.customer_id:
        customer = db.get(Customer, payload.customer_id)
        if customer:
            customer.outstanding_balance = float(customer.outstanding_balance) + total_amount

    log_action(db, user_id=user_id, entity_type="sale", entity_id=sale.id, action="create",
               new_value={"invoice_number": payload.invoice_number, "total_amount": str(total_amount)})
    return sale
