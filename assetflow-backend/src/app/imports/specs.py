"""Column specifications for the five import types.

Columns are mapped onto the EXISTING models. Fields the system does not have
(company/branch, tax, product description/supplier/status, purchase payment
method or discount) are deliberately not offered. See docs/BULK_IMPORT.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field

REVENUE_CATEGORIES = ["trip_income", "rental_income", "monthly_rent", "product_sales", "gold_sales", "service_income", "other"]
# inventory_purchase is excluded on purpose: stock purchases go through the Purchase import.
EXPENSE_CATEGORIES = ["fuel", "maintenance", "salary", "spare_parts", "insurance", "tax", "utilities", "rent", "transport", "other"]
PAYMENT_METHODS = ["cash", "bank_transfer", "mobile_money", "cheque", "card", "other"]
UNITS = ["piece", "bag", "ton", "kg", "meter", "cubic_meter", "liter", "box"]
CURRENCIES = ["ETB"]

MODES = {
    "create": "Create new: import new records; rows whose reference already exists are reported as errors.",
    "skip_duplicates": "Skip duplicates: import new records; rows that already exist are skipped and reported.",
    "update": "Update existing: update records that already exist (matched by reference/SKU) and create the new ones.",
    "strict": "Strict: import only if every row is valid and new; otherwise import nothing.",
}


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    kind: str                     # text, date, money, quantity, enum, lookup
    required: bool = False
    help: str = ""
    choices_from: str | None = None   # list name in the template's Lists sheet
    max_len: int | None = None
    example: object = None
    example2: object = None
    width: int = 18


@dataclass(frozen=True)
class Spec:
    key: str
    title: str
    description: str
    group_by: str | None          # header grouping key for multi-line documents
    modes: tuple[str, ...]
    permission: tuple[str, str]   # (resource, action) needed to create
    update_permission: tuple[str, str] | None
    columns: tuple[Column, ...] = field(default_factory=tuple)
    notes: tuple[str, ...] = ()

    def column(self, key: str) -> Column:
        return next(c for c in self.columns if c.key == key)


COMMON_NOTES = (
    "Dates use the Gregorian calendar, format YYYY-MM-DD (DD/MM/YYYY is also accepted). Future dates are rejected.",
    "Amounts are in Ethiopian birr (ETB), positive, with at most 2 decimals. Thousands separators are allowed.",
    "Account balances are recalculated as opening balance + all transactions. If an account's opening balance already "
    "includes the historical transactions you are importing, correct the opening balance first to avoid counting them twice.",
)

SPECS: dict[str, Spec] = {
    "revenue": Spec(
        key="revenue", title="Revenue",
        description="Income recorded in the revenue ledger (trip income, rent, service income and other income). "
                    "Each row is one revenue transaction.",
        group_by=None, modes=("create", "skip_duplicates", "update", "strict"),
        permission=("revenue", "create"), update_permission=("revenue", "update"),
        columns=(
            Column("txn_date", "Transaction Date", "date", True, "Date the income was earned or received.", example="2026-11-03", example2="2026-11-15", width=16),
            Column("reference", "Revenue Reference", "text", True, "Your unique reference for this income (e.g. receipt number). Used to detect duplicates; never reuse it.", max_len=60, example="RCPT-1001", example2="RCPT-1002"),
            Column("category", "Revenue Category", "enum", True, "One of the listed categories.", choices_from="revenue_categories", example="trip_income", example2="monthly_rent"),
            Column("description", "Description", "text", False, "Short description.", max_len=500, example="Gravel haulage, Bishoftu", example2="November rent", width=30),
            Column("customer", "Customer Name", "text", False, "Existing customer name; a new customer is created if it does not exist.", max_len=150, example="Abebe Construction", example2=""),
            Column("business_unit", "Business Unit", "lookup", True, "Exact name of the vehicle, machine, house, shop or project (see Lists).", choices_from="business_units", example="(a business unit)", example2="(a business unit)"),
            Column("account", "Account", "lookup", True, "Cash/bank account that received the money (see Lists).", choices_from="accounts", example="(an account)", example2="(an account)"),
            Column("amount", "Amount", "money", True, "Positive amount in ETB.", example=45000, example2=30000, width=14),
            Column("currency", "Currency", "enum", False, "ETB (default). Must match the account currency.", choices_from="currencies", example="ETB", example2="ETB", width=10),
            Column("payment_method", "Payment Method", "enum", False, "How it was paid.", choices_from="payment_methods", example="bank_transfer", example2="cash"),
            Column("payment_status", "Payment Status", "enum", False, "received (default) or pending.", choices_from="revenue_statuses", example="received", example2="received"),
            Column("notes", "Notes", "text", False, "Added to the description.", max_len=500, example="", example2="", width=24),
        ),
    ),
    "expense": Spec(
        key="expense", title="Expenses",
        description="Costs recorded in the expense ledger (fuel, maintenance, salaries, insurance, utilities and other costs). "
                    "Stock bought for the shop is imported with Purchases instead.",
        group_by=None, modes=("create", "skip_duplicates", "update", "strict"),
        permission=("expense", "create"), update_permission=("expense", "update"),
        columns=(
            Column("txn_date", "Transaction Date", "date", True, "Date the cost was incurred or paid.", example="2026-11-04", example2="2026-11-20", width=16),
            Column("reference", "Expense Reference", "text", True, "Your unique reference for this cost (e.g. voucher number). Used to detect duplicates.", max_len=60, example="PV-2001", example2="PV-2002"),
            Column("category", "Expense Category", "enum", True, "One of the listed categories.", choices_from="expense_categories", example="fuel", example2="maintenance"),
            Column("description", "Description", "text", False, "Short description.", max_len=500, example="Diesel 300 L", example2="Brake pads", width=30),
            Column("supplier", "Supplier Name", "text", False, "Existing supplier name; a new supplier is created if it does not exist.", max_len=150, example="NOC Bole station", example2=""),
            Column("business_unit", "Business Unit", "lookup", True, "Exact name of the vehicle, machine, house, shop or project (see Lists).", choices_from="business_units", example="(a business unit)", example2="(a business unit)"),
            Column("account", "Account", "lookup", True, "Cash/bank account the money was paid from (see Lists).", choices_from="accounts", example="(an account)", example2="(an account)"),
            Column("amount", "Amount", "money", True, "Positive amount in ETB.", example=48927.5, example2=6500, width=14),
            Column("currency", "Currency", "enum", False, "ETB (default). Must match the account currency.", choices_from="currencies", example="ETB", example2="ETB", width=10),
            Column("payment_method", "Payment Method", "enum", False, "How it was paid.", choices_from="payment_methods", example="cash", example2="mobile_money"),
            Column("payment_status", "Payment Status", "enum", False, "paid (default) or pending.", choices_from="expense_statuses", example="paid", example2="paid"),
            Column("invoice_number", "Supplier Invoice Number", "text", False, "The supplier's invoice/receipt number, if any.", max_len=60, example="INV-77821", example2=""),
            Column("notes", "Notes", "text", False, "Added to the description.", max_len=500, example="", example2="", width=24),
        ),
    ),
    "product": Spec(
        key="product", title="Products",
        description="Shop products (stock items). New products can start with an opening stock quantity, recorded as a stock "
                    "adjustment in the inventory ledger. Existing products are matched by SKU.",
        group_by=None, modes=("create", "skip_duplicates", "update", "strict"),
        permission=("shop", "create"), update_permission=("shop", "update"),
        columns=(
            Column("sku", "Product SKU", "text", True, "Unique code: letters, digits, - _ . / (max 60). Matching is case-insensitive.", max_len=60, example="CEM-DAN-50", example2="REB-12MM"),
            Column("name", "Product Name", "text", True, "Product name.", max_len=150, example="Dangote cement 50 kg", example2="Rebar 12 mm (12 m)", width=28),
            Column("category", "Category", "text", False, "Product category; created if it does not exist.", max_len=100, example="Cement", example2="Steel"),
            Column("unit", "Unit of Measure", "enum", True, "One of the listed units.", choices_from="units", example="bag", example2="piece"),
            Column("purchase_price", "Purchase Price", "money", True, "Cost per unit in ETB (used for stock value).", example=1250, example2=980, width=14),
            Column("selling_price", "Selling Price", "money", True, "Price per unit in ETB.", example=1400, example2=1100, width=14),
            Column("initial_stock", "Initial Stock Quantity", "quantity", False, "New products only: opening stock (recorded as a stock adjustment). Ignored for existing products.", example=200, example2=50, width=14),
            Column("min_stock", "Minimum Stock Level", "quantity", False, "Low-stock alert level.", example=40, example2=10, width=14),
            Column("barcode", "Barcode", "text", False, "Optional barcode.", max_len=60, example="", example2=""),
            Column("location", "Warehouse Location", "text", False, "Optional storage location.", max_len=100, example="Store A", example2="Yard"),
        ),
    ),
    "sale": Spec(
        key="sale", title="Sales",
        description="Shop sales invoices. One row per product line; rows with the same Invoice Number form one invoice. "
                    "Stock is deducted and paid invoices are posted as product_sales revenue, exactly like a manual sale.",
        group_by="invoice_number", modes=("create", "skip_duplicates", "strict"),
        permission=("shop", "create"), update_permission=None,
        columns=(
            Column("invoice_number", "Invoice Number", "text", True, "Groups the lines of one invoice. Must not exist already.", max_len=60, example="S-0001", example2="S-0001"),
            Column("date", "Sale Date", "date", True, "Same for all lines of an invoice.", example="2026-11-05", example2="2026-11-05", width=14),
            Column("customer", "Customer Name", "text", False, "Created if it does not exist. Same for all lines.", max_len=150, example="Walk-in customer", example2="Walk-in customer"),
            Column("customer_phone", "Customer Phone", "text", False, "Used when a new customer is created.", max_len=30, example="", example2=""),
            Column("sku", "Product SKU", "lookup", True, "Must be an existing product SKU (import Products first).", max_len=60, example="CEM-DAN-50", example2="REB-12MM"),
            Column("product_name", "Product Name", "text", False, "Optional check: warns if it differs from the product's name.", max_len=150, example="Dangote cement 50 kg", example2="Rebar 12 mm (12 m)", width=26),
            Column("quantity", "Quantity", "quantity", True, "Quantity sold (> 0).", example=20, example2=10, width=10),
            Column("unit_price", "Unit Price", "money", True, "Selling price per unit in ETB.", example=1400, example2=1100, width=12),
            Column("discount", "Discount", "money", False, "Discount on this line in ETB; the invoice discount is the sum of its lines.", example=500, example2=0, width=10),
            Column("payment_status", "Payment Status", "enum", True, "paid, partial or pending. Unpaid amounts go to the customer's balance.", choices_from="trade_statuses", example="paid", example2="paid"),
            Column("payment_method", "Payment Method", "enum", False, "How it was paid.", choices_from="payment_methods", example="cash", example2="cash"),
            Column("account", "Account", "lookup", False, "Required when paid: account that received the money.", choices_from="accounts", example="(an account)", example2="(an account)"),
        ),
        notes=("Import Products (and Purchases) before Sales: a sale cannot take stock below zero.",
               "Header fields (date, customer, payment status/method, account) must be the same on every line of an invoice."),
    ),
    "purchase": Spec(
        key="purchase", title="Purchases",
        description="Stock purchases from suppliers. One row per product line; rows with the same Purchase Order Number form one purchase. "
                    "Stock is increased; paid purchases are posted as inventory_purchase expenses and unpaid ones to the supplier's payable.",
        group_by="invoice_number", modes=("create", "skip_duplicates", "strict"),
        permission=("shop", "create"), update_permission=None,
        columns=(
            Column("invoice_number", "Purchase Order Number", "text", True, "Groups the lines of one purchase. Must not exist already.", max_len=60, example="PO-0001", example2="PO-0001"),
            Column("date", "Purchase Date", "date", True, "Same for all lines of a purchase.", example="2026-11-01", example2="2026-11-01", width=14),
            Column("supplier", "Supplier Name", "text", False, "Created if it does not exist. Same for all lines.", max_len=150, example="Dangote Cement Ethiopia", example2="Dangote Cement Ethiopia"),
            Column("supplier_phone", "Supplier Phone", "text", False, "Used when a new supplier is created.", max_len=30, example="", example2=""),
            Column("sku", "Product SKU", "lookup", True, "Must be an existing product SKU (import Products first).", max_len=60, example="CEM-DAN-50", example2="REB-12MM"),
            Column("product_name", "Product Name", "text", False, "Optional check: warns if it differs from the product's name.", max_len=150, example="Dangote cement 50 kg", example2="Rebar 12 mm (12 m)", width=26),
            Column("quantity", "Quantity", "quantity", True, "Quantity received (> 0).", example=100, example2=40, width=10),
            Column("unit_price", "Unit Purchase Price", "money", True, "Net cost per unit in ETB (after any discount, tax included).", example=1250, example2=980, width=14),
            Column("payment_status", "Payment Status", "enum", True, "paid, partial or pending. Unpaid amounts go to the supplier's payable.", choices_from="trade_statuses", example="pending", example2="pending"),
            Column("account", "Account", "lookup", False, "Required when paid: account the money was paid from.", choices_from="accounts", example="", example2=""),
        ),
        notes=("Header fields (date, supplier, payment status, account) must be the same on every line of a purchase.",),
    ),
}

STATIC_LISTS = {
    "revenue_categories": REVENUE_CATEGORIES,
    "expense_categories": EXPENSE_CATEGORIES,
    "payment_methods": PAYMENT_METHODS,
    "units": UNITS,
    "currencies": CURRENCIES,
    "revenue_statuses": ["received", "pending"],
    "expense_statuses": ["paid", "pending"],
    "trade_statuses": ["paid", "partial", "pending"],
}
