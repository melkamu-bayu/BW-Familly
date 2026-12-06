import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class RevenueCreate(BaseModel):
    business_unit_id: uuid.UUID
    account_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    category: str = Field(min_length=1, max_length=60)
    description: str | None = None
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    currency: str = Field(default="ETB", max_length=10)
    payment_method: str | None = Field(default=None, max_length=30)
    payment_status: str = Field(default="received", max_length=20)
    reference_number: str | None = Field(default=None, max_length=60)
    txn_date: date
    idempotency_key: uuid.UUID


class RevenueOut(BaseModel):
    id: uuid.UUID
    transaction_code: str
    business_unit_id: uuid.UUID
    account_id: uuid.UUID
    customer_id: uuid.UUID | None
    category: str = Field(min_length=1, max_length=60)
    description: str | None
    amount: Decimal
    currency: str
    payment_status: str
    txn_date: date
    created_at: datetime

    model_config = {"from_attributes": True}


class ExpenseCreate(BaseModel):
    business_unit_id: uuid.UUID
    account_id: uuid.UUID
    supplier_id: uuid.UUID | None = None
    category: str = Field(min_length=1, max_length=60)
    description: str | None = None
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    currency: str = Field(default="ETB", max_length=10)
    payment_method: str | None = Field(default=None, max_length=30)
    payment_status: str = Field(default="paid", max_length=20)
    invoice_number: str | None = Field(default=None, max_length=60)
    txn_date: date
    idempotency_key: uuid.UUID


class ExpenseOut(BaseModel):
    id: uuid.UUID
    transaction_code: str
    business_unit_id: uuid.UUID
    account_id: uuid.UUID
    supplier_id: uuid.UUID | None
    category: str = Field(min_length=1, max_length=60)
    description: str | None
    amount: Decimal
    currency: str
    payment_status: str
    txn_date: date
    created_at: datetime

    model_config = {"from_attributes": True}


class AccountTransferCreate(BaseModel):
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    transfer_date: date
    idempotency_key: uuid.UUID


class AccountOut(BaseModel):
    id: uuid.UUID
    name: str
    account_type: str
    account_number: str | None = None
    opening_balance: Decimal | None = None
    current_balance: Decimal
    currency: str
    status: str

    model_config = {"from_attributes": True}


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    account_type: str = Field(pattern="^(cash|bank|mobile_money|other)$")
    account_number: str | None = Field(default=None, max_length=60)
    opening_balance: Decimal = Field(default=Decimal("0"), max_digits=16, decimal_places=2)
    currency: str = Field(default="ETB", min_length=3, max_length=10)


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    account_number: str | None = Field(default=None, max_length=60)
    opening_balance: Decimal | None = Field(default=None, max_digits=16, decimal_places=2)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class AccountTransferOut(BaseModel):
    id: uuid.UUID
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount: Decimal
    transfer_date: date
    created_at: datetime

    model_config = {"from_attributes": True}
