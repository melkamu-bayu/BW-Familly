"""Single place that writes revenue and expense ledger rows.

Used by the manual entry endpoints (revenue.py, expenses.py) and by the bulk
import executor, so both follow exactly the same rules: unique transaction
code, audit log entry and account balance recomputation in the caller's
transaction. Nothing here commits.
"""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.financial import ExpenseTransaction, RevenueTransaction
from app.services.audit_service import log_action
from app.services.financial_calculator import recompute_account_balance
from app.services.lookups import require_account, require_business_unit
from app.services.transaction_code import generate_transaction_code


def record_revenue(db: Session, *, user_id: uuid.UUID | None, recompute_balance: bool = True, **fields) -> RevenueTransaction:
    require_business_unit(db, fields["business_unit_id"])
    require_account(db, fields["account_id"])
    code = generate_transaction_code(db, prefix="REV", table_name="revenue_transactions", code_column=RevenueTransaction.transaction_code)
    txn = RevenueTransaction(transaction_code=code, created_by=user_id, **fields)
    db.add(txn)
    db.flush()
    log_action(db, user_id=user_id, entity_type="revenue_transaction", entity_id=txn.id, action="create",
               new_value={"amount": str(fields["amount"]), "category": fields["category"], "business_unit_id": str(fields["business_unit_id"])})
    if recompute_balance:
        recompute_account_balance(db, fields["account_id"])
    return txn


def record_expense(db: Session, *, user_id: uuid.UUID | None, recompute_balance: bool = True, **fields) -> ExpenseTransaction:
    require_business_unit(db, fields["business_unit_id"])
    require_account(db, fields["account_id"])
    code = generate_transaction_code(db, prefix="EXP", table_name="expense_transactions", code_column=ExpenseTransaction.transaction_code)
    txn = ExpenseTransaction(transaction_code=code, created_by=user_id, **fields)
    db.add(txn)
    db.flush()
    log_action(db, user_id=user_id, entity_type="expense_transaction", entity_id=txn.id, action="create",
               new_value={"amount": str(fields["amount"]), "category": fields["category"], "business_unit_id": str(fields["business_unit_id"])})
    if recompute_balance:
        recompute_account_balance(db, fields["account_id"])
    return txn
