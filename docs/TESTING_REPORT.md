# AssetFlow Testing Report

Date: 2026-12-06 · Branch `assetflow-hardening` · All numbers below are from executed runs (local and GitHub Actions on PR #1). Nothing is reported as passed that was not run.

| Suite | Tool | Where | Result |
|---|---|---|---|
| Backend unit/integration/API/security | pytest + real PostgreSQL 16 | local + *Backend CI* | **52 passed, 0 failed** |
| Backend lint | ruff (E, F, W) | local + CI | clean |
| Migrations up → down → up | Alembic | local + CI | clean (0001 ↔ 0002) |
| Mobile static analysis | `flutter analyze` (Flutter 3.35.7) | *Mobile CI* | 0 errors, 0 warnings, 52 info-level lints (pre-existing style/deprecation notes) |
| Mobile unit + widget | `flutter test` | *Mobile CI* | **26 passed, 0 failed** |
| Android release build | `flutter build apk` / `appbundle` | *Mobile CI* | APK 26 MB, AAB 45 MB built and uploaded as artifacts (debug-signed until keystore secrets are added) |
| Admin typecheck / build | tsc, Vite | local + *Admin CI* | clean |
| Admin unit + component | Vitest + Testing Library | local + CI | **13 passed** |
| End-to-end (browser) | Playwright, Chromium, against a real API + DB | local + CI | **10 passed** (9 desktop journeys + tablet responsive) |
| Dependency audit | `npm audit --audit-level=high` | CI | 0 vulnerabilities after upgrading react-router (gate caught 1 high) |

## What the backend suite covers

- **Auth**: health/readiness, security headers, case-insensitive login, identical errors for unknown user vs bad password, missing/forged/wrong-type/expired tokens, login lockout + admin unlock, refresh rotation, concurrent-refresh grace (409), replay → revoke all sessions, logout, password policy and change (revokes sessions), PIN set/verify/lockout, biometric toggle.
- **RBAC**: viewer cannot write; staff cannot delete or transfer; manager/accountant/staff/viewer blocked from users, backup and account creation; audit visible to manager not staff; notification generation permission; last-super-admin and self-demotion protection; deactivation revokes access immediately; admin password reset.
- **Business workflows**: revenue/expense → balances; soft delete recomputes balance (regression); idempotency; sequential unique transaction codes; 422 (not 500) for invalid/oversized input; 404 for unknown references; transfers (same account, currency mismatch, idempotent, history); vehicle lifecycle, profitability, cost/km, maintenance; duplicate vehicle/house/plate → 409; machines category; shop purchase/sale stock, COGS, gross/net profit, inventory purchase not double-counted; oversell blocked incl. same product on two lines; **8 concurrent sales against 5 units → exactly 5 succeed**; rent partial → paid, idempotent replay, outstanding; project investment idempotent; project expense/revenue post to accounts; dashboard and P&L reconcile with the ledger; CSV/XLSX/PDF export content matches the ledger; pagination and filters.
- **Sync & seed**: push applied/duplicate/rejected without leaking SQL; per-entity permission (bypass regression); pull watermark; seed idempotent and never deletes financial data (regression); seed refuses default admin password in production.

Two regression tests were proven to fail against the original code (oversell lock removed → test fails; old sync endpoint → permission test fails).

## End-to-end journeys (Playwright)

1. Bad credentials rejected → sign in → dashboard loads.
2. Register vehicle; duplicate refused; view details; add maintenance; edit status.
3. Record revenue and expense (with client validation); filter by unit; delete expense; vehicle profit and account balance update.
4. **Cross-platform**: a revenue pushed through the mobile sync API (and retried) appears exactly once in the admin console.
5. Shop: product, paid purchase (stock +20), oversell blocked in UI, sale (stock 12).
6. Rental house: add, partial rent, outstanding balance shown.
7. Reports load; P&L CSV export downloads; by-asset report lists the vehicle.
8. Role restrictions: create viewer → viewer has no admin menus, no create buttons, `/users` denied → sign out.
9. Audit trail shows user-administration entries.
10. Tablet viewport: collapsible menu, no horizontal overflow on five pages.

## Not executed (and why)

- **Mobile device/emulator and Flutter `integration_test`**: no Android emulator in the build environment; covered by unit/widget tests and API-level E2E of the mobile sync path.
- **Tests against production**: no production credentials were available or used; only the public `/health` endpoint was checked (it returned `{"status":"ok","environment":"production"}`). `/health/ready` does not exist on production until this branch is deployed.
- Load/performance and penetration testing.
