# Mobile app audit and redevelopment (v2.0.0)

App: **BW Familly Asset Manager** (`assetflow_mobile/`, Flutter, Android).
Companion to the admin web (`assetflow-admin/`); both use the same API
(`/api/v1`) and the same role/permission model.

## 1. What the audit found in v1.1

| Area | Finding | Severity |
|---|---|---|
| Configuration | Default API URL still pointed at the retired Cloudflare Worker; a build without `--dart-define` talked to the wrong server. | High |
| Feature coverage | Read-mostly: no transaction list/filters/delete, no account create/edit or transfer history, no vehicle registration/edit or maintenance log, no property create/edit or rent history, no product/supplier/customer management, no sales/purchase history, no project entries or status, no audit trail, no "run checks" for notifications. | High |
| Permissions | Write actions (record rent, add tenant, sale, purchase, transfer) were shown to every role; only the record-transaction button was gated, and partly on role names. Read-only users hit server refusals. | Medium |
| Shop | Sale and purchase dialogs took a single product line, had no local stock check, and replaced the server's reason with a generic "check stock availability" message. | Medium |
| Navigation | Plain shell route plus a hand-written parent-route map for the back button, which had to be kept in sync with every new page. | Low |
| Code health | Duplicate model classes (`models.dart`, `home_models.dart`) drifting from the API; 27 providers in one file; per-screen styling not matching the admin web. | Low |
| Startup | First frame rendered the dashboard (and fired API calls) before the session had been restored. | Low |

Kept because they were sound (and covered by tests): token storage and
rotating refresh (single in-flight refresh), offline outbox + sync service,
login, app lock (PIN/biometric), idle lock, validators, change password.

## 2. Admin web vs mobile — feature matrix

✓ = available · R = read-only · — = intentionally not on mobile

| Capability (API permission) | Admin web | Mobile v1.1 | Mobile v2.0 |
|---|---|---|---|
| Dashboard KPIs, 12-week trend, category performance, insights | ✓ | ✓ | ✓ |
| Revenue/expense: record (offline-capable) | ✓ | ✓ | ✓ |
| Revenue/expense: list, filter (unit, category, dates), page, delete (`revenue/expense:delete`) | ✓ | — | ✓ |
| Accounts: list/balances | ✓ | ✓ | ✓ |
| Accounts: create/edit (`accounts:create/update`) | ✓ | — | ✓ |
| Transfers: create + history | ✓ | create only | ✓ |
| Vehicles & machines: list, search, profitability | ✓ | ✓ | ✓ |
| Vehicles: register/edit, status, document expiry warnings | ✓ | — | ✓ |
| Maintenance log: list + add | ✓ | — | ✓ |
| Rental houses: list, dashboard | ✓ | ✓ | ✓ |
| Rental houses: add/edit, occupancy | ✓ | — | ✓ |
| Tenants: list + add | ✓ | ✓ | ✓ |
| Rent: record payment (partial/advance, idempotent), history | ✓ | record only | ✓ |
| Shop: dashboard, products, low-stock | ✓ | ✓ | ✓ |
| Shop: add/edit product | ✓ | — | ✓ |
| Shop: sale/purchase | ✓ (multi-line, stock check) | single line, no stock check | ✓ (multi-line, stock totalled per product, discount check) |
| Shop: sales & purchase history | ✓ | — | ✓ |
| Shop: suppliers/customers list + add | ✓ | list | ✓ |
| Gold project: dashboard, entries, add entry, change status | ✓ | dashboard | ✓ |
| Reports: P&L, by asset, cash flow, receivables, payables | ✓ | ✓ | ✓ (date presets + custom range) |
| Reports: CSV export | ✓ | — | — (desktop task; download from admin web) |
| Notifications: list, unread filter, mark read | ✓ | ✓ | ✓ |
| Notifications: run checks now (`notifications:generate`) | ✓ | — | ✓ |
| Audit trail (`audit:read`) with filters and before/after | ✓ | — | ✓ |
| Users & roles, password reset, unlock (`users:*`) | ✓ | — | — (admin-only by design) |
| Backup / restore | ✓ | — | — (admin-only by design) |
| Change password, PIN, biometrics, lock, sync status | — | ✓ | ✓ |

Not built because the system does not have them (no API, no tables):
employees, departments, asset assignment/check-out, depreciation schedules.
The app does not invent these.

## 3. Architecture (v2.0)

```
lib/
  app/home_shell.dart        bottom navigation (StatefulShellRoute, 5 tabs)
  router.dart                splash → login → tabs; module pages pushed above tabs
  core/                      api_client (auth, refresh, retry), outbox, sync, theme, format, config
  data/entities.dart         typed models matching the API schemas
  data/providers.dart        Riverpod providers, one per endpoint
  data/api.dart              JSON helpers + idempotency keys
  ui/kit.dart, charts.dart   shared components (KPI tiles, forms, sheets, states)
  ui/perm.dart               ref.can('resource','action') from /auth/me permissions
  features/<module>/         dashboard, transactions, accounts, vehicles, properties,
                             shop, project, reports, notifications, audit, assets, more
```

- Every button that changes data is shown only when the user has the
  matching permission; the server still enforces every check.
- Every money-moving write sends an idempotency key that is kept across
  retries of the same action (no double posting on flaky networks).
- Revenue/expense entry is offline-first through the existing outbox.
- Theme colours match the admin web (navy `#0B1A33`, brand `#0B6BDC`).
- Default API: `https://bw-familly.ethiodeploy.app/api/v1` (override with
  `--dart-define=API_BASE_URL=…`).

## 4. Tests

| Suite | Where | What |
|---|---|---|
| Unit | `test/validators_test.dart`, `models_test.dart`, `outbox_test.dart`, `entities_test.dart` | validators, session model, outbox, entity parsing, query building, formatting |
| Widget | `test/login_screen_test.dart`, `test/screens_test.dart` | screens against an in-memory fake API: KPIs, error/retry, permission gating, validation, mark-read, audit paging |
| Emulator E2E | `integration_test/app_e2e_test.dart` (CI job `android-e2e`) | real API + Postgres: sign in, every tab, create an account (verified server-side), sign out |
| Build | CI | analyze, debug/profile/release APK, release AAB, release binary must contain the production URL and no local URLs or cleartext |

## 5. Known limitations

- Release signing: CI signs with the debug key unless the
  `ANDROID_KEYSTORE_*` repository secrets are set (not Play-Store ready
  until a keystore is added).
- CSV export, user administration and backups remain admin-web only.
