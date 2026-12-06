# AssetFlow Architecture

AssetFlow is a business, revenue and expense management system for a family-owned portfolio: road **vehicles**, heavy **machines**, **rental houses**, a **construction-materials shop** and a **gold-mining project**. Every one of these earns or spends money; AssetFlow keeps one ledger for all of them.

> Scope note: AssetFlow is not an employee asset-assignment system. Employee assignment, inter-department transfers, returns, depreciation schedules and disposal workflows are **not** part of the current data model or requirements and were deliberately not invented. See *Known gaps* below.

```
 ┌───────────────────────┐      ┌──────────────────────┐
 │ Flutter mobile app     │      │ Admin web (React)     │
 │ assetflow_mobile/      │      │ assetflow-admin/      │
 │ offline outbox (SQLite)│      │ Cloudflare Pages      │
 └──────────┬────────────┘      └──────────┬───────────┘
            │  HTTPS, Bearer JWT            │
            ▼                               ▼
 ┌──────────────────────────────────────────────────────┐
 │ FastAPI backend  assetflow-backend/                   │
 │ Cloudflare Python Worker (production)                 │
 │ Docker / uvicorn (local, CI, fallback)                │
 │  api/v1 → services (financial_calculator, audit) →    │
 │  SQLAlchemy models                                     │
 └──────────┬───────────────────────────────────────────┘
            │ Hyperdrive (pg8000)  /  psycopg2 locally
            ▼
 ┌──────────────────────────┐
 │ PostgreSQL (Neon)         │  schema managed by Alembic
 └──────────────────────────┘
```

## Backend (`assetflow-backend/`)

| Layer | Location | Responsibility |
|---|---|---|
| Entry points | `src/worker.py` (Workers), `src/app/main.py` (ASGI) | App, middleware, error handlers, health |
| Core | `src/app/core/` | settings, DB sessions (local pool or per-request Hyperdrive engine), JWT/argon2, RBAC dependencies, rate limiting |
| API | `src/app/api/v1/` | One router per domain: auth, users/roles/audit, revenue, expenses, accounts, vehicles, properties, shop, projects, dashboard, reports, analytics, sync, notifications, backup, business-units |
| Services | `src/app/services/` | `financial_calculator` (the only place balances/profit/ROI are computed), `audit_service`, `transaction_code`, `notification_rules`, `export_service`, `backup_service` |
| Models | `src/app/models/` | SQLAlchemy 2.0 models (see DATABASE_SCHEMA.md) |
| Migrations | `alembic/versions/` | `0001` initial schema, `0002` security hardening (additive) |

Key design rules:

1. **Server is authoritative.** Balances, profit, ROI, stock levels and permissions are computed/enforced only on the server. Clients only display.
2. **One ledger.** Every revenue/expense — from the mobile app, shop sales/purchases, rent and project entries — is a `revenue_transactions`/`expense_transactions` row tied to a `business_unit`. Account balances are recomputed from the ledger (`opening + income − expenses ± transfers`) inside the same DB transaction as the write, with the account row locked.
3. **Every mutation is audited** in the same transaction (`audit_logs`).
4. **Idempotent writes.** Client-generated keys make retries (offline sync, flaky networks) safe.
5. **Soft delete** for financial records; seeding is create-only and never deletes.
6. **Concurrency**: stock and balances use `SELECT … FOR UPDATE`; transaction codes use an advisory lock.

## Mobile (`assetflow_mobile/`)

Flutter + Riverpod + go_router + Dio. Tokens in Android Keystore (`flutter_secure_storage`). Revenue/expense entry is **offline-first**: writes go to a SQLite outbox and `SyncService` pushes them (`/sync/push`) when online, single-flight with exponential backoff; server-rejected entries are parked for review instead of being retried forever. `/sync/pull` caches server records using a server-supplied watermark. PIN/biometric unlock only re-opens a still-valid local session.

## Admin web (`assetflow-admin/`)

Vite + React 18 + TypeScript + TanStack Query + Recharts; no UI framework, a small in-house design system (`src/styles.css`, `src/components/ui.tsx`). Navigation and buttons are gated by `/auth/me` permissions, every page is also protected by the API. Access token in memory, refresh token in `sessionStorage`. Deployed as static files on Cloudflare Pages with a strict CSP (`public/_headers`).

## Known gaps / ambiguous business rules (documented, not guessed)

- Revenue/expense `payment_status` (`pending`) does **not** exclude an entry from the account balance; the admin web therefore only records settled entries. Decide whether receivables should be tracked separately before exposing "pending".
- Shop COGS uses the product's *current* cost price, not the cost at sale time (add `unit_cost` to `sale_items` to fix).
- `sync/pull` does not propagate deletions to devices.
- Maintenance records do not post an expense automatically (record the payment as an expense).
- Single project (`/projects/gold-mining`); the schema supports many.
- Notification generation is manual or via an external scheduler (no Cron Trigger yet).
- No file attachments API although an `attachments` table exists.
