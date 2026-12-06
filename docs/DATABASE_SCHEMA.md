# AssetFlow Database Schema

PostgreSQL (Neon in production). Managed exclusively by Alembic (`assetflow-backend/alembic/versions`). Generated from the SQLAlchemy models; current revision **0002**.

Rules: UUID primary keys; money is `NUMERIC(16,2)`/`NUMERIC(14,2)`; financial rows are soft-deleted (`deleted_at`); `idempotency_key` columns are UNIQUE; every mutation writes `audit_logs` in the same transaction.

## Migrations

| Revision | Change | Data impact |
|---|---|---|
| 0001 | Initial schema | — |
| 0002 | `users`: failed_login_attempts, locked_until, pin_failed_attempts, pin_locked_until, password_changed_at; `project_transactions.idempotency_key` (unique); indexes on `created_at` of revenue/expense/audit | Additive only; existing rows untouched |

## `account_transfers`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| from_account_id | UUID | no | FK → accounts.id |
| to_account_id | UUID | no | FK → accounts.id |
| amount | NUMERIC(16, 2) | no |  |
| transfer_date | DATE | no |  |
| created_by | UUID | yes | FK → users.id |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

## `accounts`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| name | VARCHAR(100) | no |  |
| account_type | VARCHAR(30) | no |  |
| account_number | VARCHAR(60) | yes |  |
| opening_balance | NUMERIC(16, 2) | no |  |
| current_balance | NUMERIC(16, 2) | no |  |
| currency | VARCHAR(10) | no |  |
| status | VARCHAR(20) | no |  |
| id | UUID | no | PK |

## `attachments`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| owner_type | VARCHAR(40) | no |  |
| owner_id | UUID | no |  |
| file_url | TEXT | no |  |
| uploaded_by | UUID | yes | FK → users.id |
| uploaded_at | DATETIME | no |  |
| id | UUID | no | PK |

## `audit_logs`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| user_id | UUID | yes | FK → users.id |
| entity_type | VARCHAR(50) | no |  |
| entity_id | UUID | no |  |
| action | VARCHAR(20) | no |  |
| previous_value | JSONB | yes |  |
| new_value | JSONB | yes |  |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

Indexes/checks: `idx_audit_created_at` (created_at); `idx_audit_entity` (entity_type, entity_id)

## `business_categories`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| code | VARCHAR(30) | no | UNIQUE |
| name | VARCHAR(100) | no |  |
| id | UUID | no | PK |

## `business_units`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| category_id | UUID | no | FK → business_categories.id |
| unit_type | VARCHAR(30) | no |  |
| name | VARCHAR(150) | no |  |
| status | VARCHAR(30) | no |  |
| id | UUID | no | PK |
| created_at | DATETIME | no |  |
| deleted_at | DATETIME | yes |  |

## `customers`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| name | VARCHAR(150) | no |  |
| phone | VARCHAR(30) | yes |  |
| email | VARCHAR(150) | yes |  |
| address | VARCHAR | yes |  |
| credit_limit | NUMERIC(14, 2) | no |  |
| outstanding_balance | NUMERIC(14, 2) | no |  |
| id | UUID | no | PK |

## `expense_transactions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| transaction_code | VARCHAR(30) | no | UNIQUE |
| business_unit_id | UUID | no | FK → business_units.id |
| account_id | UUID | no | FK → accounts.id |
| supplier_id | UUID | yes | FK → suppliers.id |
| category | VARCHAR(60) | no |  |
| description | TEXT | yes |  |
| amount | NUMERIC(16, 2) | no |  |
| currency | VARCHAR(10) | no |  |
| payment_method | VARCHAR(30) | yes |  |
| payment_status | VARCHAR(20) | no |  |
| invoice_number | VARCHAR(60) | yes |  |
| txn_date | DATE | no |  |
| idempotency_key | UUID | yes | UNIQUE |
| created_by | UUID | yes | FK → users.id |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |
| deleted_at | DATETIME | yes |  |

Indexes/checks: `idx_expense_unit_date` (business_unit_id, txn_date); `idx_expense_created_at` (created_at); `ck_expense_amount_nonneg` amount >= 0

## `inventory_transactions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| product_id | UUID | no | FK → products.id |
| txn_type | VARCHAR(20) | no |  |
| reference_id | UUID | yes |  |
| quantity_change | NUMERIC(14, 3) | no |  |
| resulting_quantity | NUMERIC(14, 3) | no |  |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

Indexes/checks: `idx_inventory_product` (product_id)

## `maintenance_records`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| business_unit_id | UUID | no | FK → business_units.id |
| description | TEXT | yes |  |
| cost | NUMERIC(14, 2) | yes |  |
| performed_at | DATE | yes |  |
| next_due | DATE | yes |  |
| id | UUID | no | PK |

## `notifications`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| user_id | UUID | yes | FK → users.id |
| type | VARCHAR(50) | no |  |
| title | VARCHAR(200) | yes |  |
| body | TEXT | yes |  |
| is_read | BOOLEAN | no |  |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

## `payments`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| transaction_code | VARCHAR(30) | no | UNIQUE |
| account_id | UUID | no | FK → accounts.id |
| direction | VARCHAR(10) | no |  |
| related_type | VARCHAR(30) | yes |  |
| related_id | UUID | yes |  |
| amount | NUMERIC(16, 2) | no |  |
| payment_date | DATE | no |  |
| created_by | UUID | yes | FK → users.id |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

## `permissions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| role_id | UUID | no | FK → roles.id |
| resource | VARCHAR(100) | no |  |
| action | VARCHAR(20) | no |  |
| id | UUID | no | PK |

## `product_categories`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| name | VARCHAR(100) | no | UNIQUE |
| id | UUID | no | PK |

## `products`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| business_unit_id | UUID | no | FK → business_units.id |
| name | VARCHAR(150) | no |  |
| sku | VARCHAR(60) | yes | UNIQUE |
| barcode | VARCHAR(60) | yes |  |
| category_id | UUID | yes | FK → product_categories.id |
| unit | VARCHAR(20) | no |  |
| purchase_price | NUMERIC(14, 2) | yes |  |
| selling_price | NUMERIC(14, 2) | yes |  |
| current_quantity | NUMERIC(14, 3) | no |  |
| min_stock_level | NUMERIC(14, 3) | no |  |
| warehouse_location | VARCHAR(100) | yes |  |
| id | UUID | no | PK |
| deleted_at | DATETIME | yes |  |

## `project_transactions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| project_id | UUID | no | FK → projects.id |
| txn_type | VARCHAR(30) | no |  |
| category | VARCHAR(60) | yes |  |
| amount | NUMERIC(16, 2) | no |  |
| txn_date | DATE | no |  |
| created_by | UUID | yes | FK → users.id |
| idempotency_key | UUID | yes | UNIQUE |
| id | UUID | no | PK |

## `projects`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| business_unit_id | UUID | no | FK → business_units.id, UNIQUE |
| initial_investment | NUMERIC(16, 2) | no |  |
| additional_investment | NUMERIC(16, 2) | no |  |
| status | VARCHAR(30) | no |  |
| id | UUID | no | PK |

## `properties`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| business_unit_id | UUID | no | FK → business_units.id, UNIQUE |
| address | TEXT | yes |  |
| property_type | VARCHAR(50) | yes |  |
| rooms | INTEGER | yes |  |
| monthly_rent | NUMERIC(14, 2) | no |  |
| security_deposit | NUMERIC(14, 2) | yes |  |
| payment_frequency | VARCHAR(20) | yes |  |
| status | VARCHAR(20) | no |  |
| id | UUID | no | PK |

## `purchase_items`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| purchase_id | UUID | no | FK → purchases.id |
| product_id | UUID | no | FK → products.id |
| quantity | NUMERIC(14, 3) | no |  |
| unit_price | NUMERIC(14, 2) | no |  |
| line_total | NUMERIC(16, 2) | no |  |
| id | UUID | no | PK |

## `purchases`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| invoice_number | VARCHAR(60) | no | UNIQUE |
| supplier_id | UUID | yes | FK → suppliers.id |
| business_unit_id | UUID | yes | FK → business_units.id |
| total_cost | NUMERIC(16, 2) | no |  |
| payment_status | VARCHAR(20) | no |  |
| purchase_date | DATE | no |  |
| created_by | UUID | yes | FK → users.id |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

## `refresh_tokens`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| user_id | UUID | no | FK → users.id |
| jti | VARCHAR(64) | no | UNIQUE |
| revoked | BOOLEAN | no |  |
| replaced_by_jti | VARCHAR(64) | yes |  |
| expires_at | DATETIME | no |  |
| id | UUID | no | PK |
| created_at | DATETIME | no |  |

## `rental_transactions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| property_id | UUID | no | FK → properties.id |
| tenant_id | UUID | yes | FK → tenants.id |
| period_month | DATE | no |  |
| amount_due | NUMERIC(14, 2) | no |  |
| amount_paid | NUMERIC(14, 2) | no |  |
| status | VARCHAR(20) | no |  |
| id | UUID | no | PK |

Indexes/checks: `idx_rental_property_period` (property_id, period_month)

## `revenue_transactions`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| transaction_code | VARCHAR(30) | no | UNIQUE |
| business_unit_id | UUID | no | FK → business_units.id |
| account_id | UUID | no | FK → accounts.id |
| customer_id | UUID | yes | FK → customers.id |
| category | VARCHAR(60) | no |  |
| description | TEXT | yes |  |
| amount | NUMERIC(16, 2) | no |  |
| currency | VARCHAR(10) | no |  |
| payment_method | VARCHAR(30) | yes |  |
| payment_status | VARCHAR(20) | no |  |
| reference_number | VARCHAR(60) | yes |  |
| txn_date | DATE | no |  |
| idempotency_key | UUID | yes | UNIQUE |
| created_by | UUID | yes | FK → users.id |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |
| deleted_at | DATETIME | yes |  |

Indexes/checks: `idx_revenue_unit_date` (business_unit_id, txn_date); `idx_revenue_created_at` (created_at); `ck_revenue_amount_nonneg` amount >= 0

## `roles`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| name | VARCHAR(50) | no | UNIQUE |
| description | TEXT | yes |  |
| id | UUID | no | PK |

## `sale_items`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| sale_id | UUID | no | FK → sales.id |
| product_id | UUID | no | FK → products.id |
| quantity | NUMERIC(14, 3) | no |  |
| unit_price | NUMERIC(14, 2) | no |  |
| line_total | NUMERIC(16, 2) | no |  |
| id | UUID | no | PK |

## `sales`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| invoice_number | VARCHAR(60) | no | UNIQUE |
| customer_id | UUID | yes | FK → customers.id |
| business_unit_id | UUID | yes | FK → business_units.id |
| total_amount | NUMERIC(16, 2) | no |  |
| discount | NUMERIC(14, 2) | no |  |
| payment_method | VARCHAR(30) | yes |  |
| payment_status | VARCHAR(20) | no |  |
| sale_date | DATE | no |  |
| created_by | UUID | yes | FK → users.id |
| created_at | DATETIME | no |  |
| id | UUID | no | PK |

## `suppliers`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| name | VARCHAR(150) | no |  |
| phone | VARCHAR(30) | yes |  |
| email | VARCHAR(150) | yes |  |
| address | VARCHAR | yes |  |
| outstanding_payable | NUMERIC(14, 2) | no |  |
| id | UUID | no | PK |

## `tenants`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| property_id | UUID | no | FK → properties.id |
| name | VARCHAR(150) | no |  |
| phone | VARCHAR(30) | yes |  |
| contract_start | DATE | yes |  |
| contract_end | DATE | yes |  |
| active | BOOLEAN | no |  |
| id | UUID | no | PK |

## `users`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| full_name | VARCHAR(150) | no |  |
| email | VARCHAR(150) | no | UNIQUE |
| phone | VARCHAR(30) | yes |  |
| password_hash | TEXT | no |  |
| role_id | UUID | no | FK → roles.id |
| biometric_enabled | BOOLEAN | no |  |
| pin_hash | TEXT | yes |  |
| active | BOOLEAN | no |  |
| last_login_at | DATETIME | yes |  |
| failed_login_attempts | INTEGER | no |  |
| locked_until | DATETIME | yes |  |
| pin_failed_attempts | INTEGER | no |  |
| pin_locked_until | DATETIME | yes |  |
| password_changed_at | DATETIME | yes |  |
| id | UUID | no | PK |
| created_at | DATETIME | no |  |
| deleted_at | DATETIME | yes |  |

Indexes/checks: `ix_users_email` (email)

## `vehicles`

| Column | Type | Null | Key / constraint |
|---|---|---|---|
| business_unit_id | UUID | no | FK → business_units.id, UNIQUE |
| plate_number | VARCHAR(50) | yes |  |
| vehicle_type | VARCHAR(50) | yes |  |
| manufacturer | VARCHAR(50) | yes |  |
| model | VARCHAR(50) | yes |  |
| year | INTEGER | yes |  |
| purchase_date | DATE | yes |  |
| purchase_price | NUMERIC(14, 2) | yes |  |
| current_value | NUMERIC(14, 2) | yes |  |
| driver_name | VARCHAR(150) | yes |  |
| mileage | NUMERIC(12, 2) | no |  |
| operating_hours | NUMERIC(12, 2) | yes |  |
| status | VARCHAR(30) | no |  |
| insurance_expiry | DATE | yes |  |
| registration_expiry | DATE | yes |  |
| id | UUID | no | PK |

## Backup and recovery

- **Primary**: Neon point-in-time restore / branches (configure retention in the Neon console). Before any migration, create a Neon branch as a recovery point.
- **Application export**: `GET /api/v1/backup/export` (super_admin) downloads all tables as JSON; `POST /api/v1/backup/restore` re-inserts missing rows only (`ON CONFLICT DO NOTHING`).
- Never fix data by deleting rows; see `assetflow-backend/scripts/legacy_unit_cleanup.md` for the soft-delete procedure.

