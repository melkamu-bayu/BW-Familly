# AssetFlow API Documentation

Base URL (production): `https://assetflow-api.melkamubayu2.workers.dev/api/v1`
Interactive docs (generated from the code, always current): `/docs` (Swagger UI) and `/redoc`.

## Conventions

- **Auth**: `POST /auth/login` returns `access_token` (15 min) and `refresh_token` (30 days, rotating). Send `Authorization: Bearer <access_token>`. On `401`, call `POST /auth/refresh` **once** and share the result between concurrent requests: refresh tokens rotate, and presenting a rotated token again after 30 s revokes every session of that user (theft detection). Within 30 s the server answers `409` instead.
- **Authorization**: every endpoint checks the caller's role permissions in the database (`resource:action`). `GET /auth/me` returns the caller's `permissions` (`["*"]` for super_admin) for UI gating.
- **Errors** (all endpoints): `{"success": false, "error": "<message>", "detail": <message or field list>, "request_id": "<id>"}`. Status codes: `400` business rule, `401` unauthenticated, `403` forbidden, `404` not found, `409` conflict/duplicate, `422` validation, `429` rate limit / lockout, `503` database unavailable.
- **Idempotency**: every money-moving POST takes a client-generated `idempotency_key` (UUID). Retrying with the same key returns the original record instead of posting twice.
- **Money**: decimals with at most 2 places, `> 0`. Currency defaults to `ETB`.
- **Pagination**: list endpoints take `page` (from 1) and `per_page` (≤ 200); the audit log returns `{items, total, page, per_page}`.
- **Health**: `GET /health` (liveness, no DB) and `GET /health/ready` (DB + schema revision).

## Endpoints

### Accounts

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts` | List Accounts |
| GET | `/api/v1/accounts/transfers/history` | List Transfers |
| GET | `/api/v1/accounts/{account_id}` | Get Account |
| PATCH | `/api/v1/accounts/{account_id}` | Update Account |
| POST | `/api/v1/accounts` | Create Account |
| POST | `/api/v1/accounts/transfer` | Transfer Between Accounts |

### Administration

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/audit-logs` | List Audit Logs |
| GET | `/api/v1/roles` | List Roles |
| GET | `/api/v1/users` | List Users |
| PATCH | `/api/v1/users/{user_id}` | Update User |
| POST | `/api/v1/users` | Create User |
| POST | `/api/v1/users/{user_id}/reset-password` | Reset Password |
| POST | `/api/v1/users/{user_id}/unlock` | Unlock User |
| GET | `/api/v1/users/{user_id}` | User details |
| POST | `/api/v1/users/{user_id}/suspend` | Suspend user (reason) |
| POST | `/api/v1/users/{user_id}/unsuspend` | Lift suspension |
| POST | `/api/v1/users/{user_id}/revoke-sessions` | Sign out everywhere |
| DELETE | `/api/v1/users/{user_id}` | Soft delete (super admin; `{confirm_email, reason}`) |
| GET/POST/PATCH | `/api/v1/ventures/...` | Business Ventures, see `BUSINESS_VENTURES_AND_USER_ADMIN.md` |

### Analytics

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/analytics/insights` | Insights |
| GET | `/api/v1/analytics/trends` | Revenue Expense Trend |

### Auth

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/auth/me` | Me |
| POST | `/api/v1/auth/biometric` | Set Biometric Enabled |
| POST | `/api/v1/auth/change-password` | Change Password |
| POST | `/api/v1/auth/login` | Login |
| POST | `/api/v1/auth/logout` | Logout (ends this sign-in session on the server) |
| GET | `/api/v1/auth/sessions` | My active sessions (current one marked; never returns tokens) |
| DELETE | `/api/v1/auth/sessions/{session_id}` | Sign out one of my other sessions |
| POST | `/api/v1/auth/sessions/revoke-others` | Log out all other devices |
| POST | `/api/v1/auth/sessions/revoke-all` | Log out everywhere (including this session) |
| POST | `/api/v1/auth/pin/set` | Set Pin |
| POST | `/api/v1/auth/pin/verify` | Verify Pin |
| POST | `/api/v1/auth/refresh` | Refresh |
| POST | `/api/v1/auth/token` | Token |

### Backup

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/backup/export` | Backup Export |
| GET | `/api/v1/backup/manifest` | Backup Manifest |
| POST | `/api/v1/backup/restore` | Backup Restore |

### Business Units

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/business-units` | List Business Units |

### Dashboard

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/dashboard/business-performance` | Business Performance |
| GET | `/api/v1/dashboard/summary` | Financial Summary |

### Expenses

| Method | Path | Summary |
|---|---|---|
| DELETE | `/api/v1/expenses/{expense_id}` | Delete Expense |
| GET | `/api/v1/expenses` | List Expenses |
| GET | `/api/v1/expenses/{expense_id}` | Get Expense |
| POST | `/api/v1/expenses` | Create Expense |

### Health

| Method | Path | Summary |
|---|---|---|
| GET | `/health` | Health Check |
| GET | `/health/ready` | Readiness Check |

### Notifications

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/notifications` | List Notifications |
| PATCH | `/api/v1/notifications/{notification_id}/read` | Mark Read |
| POST | `/api/v1/notifications/generate` | Generate Notifications |

### Projects (retired)

The gold-mining project ledger endpoints (`/api/v1/projects/gold-mining/...`) were removed in 2.4.0. The Gold Mining business lives under Business Ventures; any historical ledger entries are returned read-only as `legacy_ledger` by `GET /api/v1/ventures/{id}`.

### Properties

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/properties` | List Properties |
| GET | `/api/v1/properties/{property_id}` | Get Property |
| GET | `/api/v1/properties/{property_id}/dashboard` | Property Dashboard |
| GET | `/api/v1/properties/{property_id}/rent-history` | Rent History |
| GET | `/api/v1/properties/{property_id}/tenants` | List Tenants |
| PATCH | `/api/v1/properties/{property_id}` | Update Property |
| POST | `/api/v1/properties` | Create Property |
| POST | `/api/v1/properties/{property_id}/rent` | Collect Rent |
| POST | `/api/v1/properties/{property_id}/tenants` | Add Tenant |

### Reports

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/reports/cash-flow` | Cash Flow |
| GET | `/api/v1/reports/export` | Export Report |
| GET | `/api/v1/reports/payables` | Payables |
| GET | `/api/v1/reports/profit-loss` | Profit Loss |
| GET | `/api/v1/reports/profit-loss/by-asset` | Profit Loss By Asset |
| GET | `/api/v1/reports/receivables` | Receivables |

### Revenue

| Method | Path | Summary |
|---|---|---|
| DELETE | `/api/v1/revenue/{revenue_id}` | Delete Revenue |
| GET | `/api/v1/revenue` | List Revenue |
| GET | `/api/v1/revenue/{revenue_id}` | Get Revenue |
| POST | `/api/v1/revenue` | Create Revenue |

### Shop

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/shop/customers` | List Customers |
| GET | `/api/v1/shop/dashboard` | Shop Dashboard |
| GET | `/api/v1/shop/products` | List Products |
| GET | `/api/v1/shop/purchases` | List Purchases |
| GET | `/api/v1/shop/sales` | List Sales |
| GET | `/api/v1/shop/suppliers` | List Suppliers |
| PATCH | `/api/v1/shop/products/{product_id}` | Update Product |
| POST | `/api/v1/shop/customers` | Create Customer |
| POST | `/api/v1/shop/products` | Create Product |
| POST | `/api/v1/shop/purchases` | Create Purchase |
| POST | `/api/v1/shop/sales` | Create Sale |
| POST | `/api/v1/shop/suppliers` | Create Supplier |

### Sync

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/sync/pull` | Sync Pull |
| POST | `/api/v1/sync/push` | Sync Push |

### Vehicles

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/vehicles` | List Vehicles |
| GET | `/api/v1/vehicles/{vehicle_id}` | Get Vehicle |
| GET | `/api/v1/vehicles/{vehicle_id}/maintenance` | List Maintenance Records |
| GET | `/api/v1/vehicles/{vehicle_id}/profitability` | Vehicle Profitability |
| PATCH | `/api/v1/vehicles/{vehicle_id}` | Update Vehicle |
| POST | `/api/v1/vehicles` | Create Vehicle |
| POST | `/api/v1/vehicles/{vehicle_id}/maintenance` | Add Maintenance Record |
