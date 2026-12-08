# Changelog

## 2.1.0 — 2026-12-08 (BW AI Business Intelligence, branch `feature/ai-business-intelligence`)

### Added
- **BW AI Business Intelligence** in the admin web and mobile app: executive summary, health score, KPIs and period comparisons, business-line and target-vs-actual views; 3/6/12/24-month forecasts with holdout-validated model selection and 80/95% ranges; early-warning alerts with evidence, impact and actions (critical/high also sent as notifications); 18 cited Ethiopian market research items; AI advisor (English/Amharic intents, conversation memory, evidence and sources); growth planner (30d–3y, ranked initiatives, scenarios); what-if simulator (never writes the accounts); executive report snapshots.
- Provider-independent AI layer (server-side keys only, budget and usage tracking, numeric grounding check); everything works without a provider.
- Permissions `intelligence:read|generate|manage` (manager: read+generate, accountant: read); migration 0003 (additive, reversible).
- Docs: `docs/AI_BUSINESS_INTELLIGENCE.md`.

## 2.0.0 — 2026-12-08 (mobile, branch `mobile-v2`)

### Added
- Mobile app redeveloped as a full companion to the admin web: five-tab layout (Home, Money, Assets, Reports, More) in the admin web's colours.
- Transactions list with unit/category/date filters, paging and delete; account create/edit and transfer history; vehicle/machine registration and edit with document-expiry warnings; maintenance log; rental house add/edit, rent history, tenants; shop products (add/edit, low-stock filter), multi-line sales and purchases, sales/purchase history, suppliers and customers; gold project entries and status; reports with date presets/custom range (P&L, by asset, cash flow, receivables, payables); notification "run checks"; audit trail with before/after values.
- Permission-aware UI from `/auth/me` permissions (`resource:action`).
- Tests: fake-API widget tests, entity unit tests and an emulator E2E job against a real API + Postgres; CI builds debug, profile and release and checks the release binary for dev URLs.

### Fixed
- Default API URL pointed at the retired Cloudflare Worker; now `https://bw-familly.ethiodeploy.app/api/v1`.
- Write actions were shown to read-only roles; sale/purchase forms lacked stock and discount checks and hid the server's error.
- App rendered the dashboard before the session was restored (now a splash route).
- Audit pager overflowed on 360 dp screens.

### Removed
- Old screens, providers and duplicate model classes (`home_models.dart`, `data_providers.dart`, nav shell, back-button map).

## 1.1.0 — 2026-12-06 (branch `assetflow-hardening`)

### Fixed — critical/high
- Seeding no longer deletes financial records on start-up (previously hard-deleted transactions of certain units on every boot).
- Soft-deleting a revenue/expense now updates the account balance (balances were computed from stale, unflushed state).
- `/sync/push` enforces revenue vs expense permissions per item; `/sync/pull` filters by permission.
- Shop sales lock product rows: concurrent sales can no longer oversell.
- Project transactions are idempotent: a retried investment is no longer counted twice (migration 0002).
- Mobile: a server-rejected offline entry no longer causes an endless re-sync loop.
- Mobile: concurrent token refresh no longer revokes every session; opening the app offline no longer signs the user out.
- Mobile: biometric unlock works (FragmentActivity, `USE_BIOMETRIC`); missing login logo asset fixed.
- Docker build fixed (missing `requirements.txt`, wrong source path).

### Added
- Admin web console (`assetflow-admin/`).
- API: users/roles administration, password change/reset, account unlock, audit-log browsing, account create/update, transfer history, business-unit lookup, shop purchase/sale history, `/health/ready`.
- Login and PIN lockout, password policy, security headers, request ids, consistent JSON errors.
- Duplicate vehicle/house/plate registration rejected; machines registrable in their own category.
- Mobile: change password, sync status with review/retry/discard of rejected entries, offline session cache.
- Tests: 52 backend (PostgreSQL), mobile unit/widget tests, 13 admin unit tests, 10 Playwright E2E journeys.
- CI for backend, mobile (APK + AAB) and admin (incl. E2E); manual production deploy workflows.
- Documentation in `docs/`.

### Changed
- Migration `0002` (additive): lockout columns, `password_changed_at`, project idempotency key, `created_at` indexes.
- CORS without credentials; production refuses default JWT secret.
- Removed stale `bw-familly-fixes.patch`, unused `render.yaml`, dead nested mobile workflow.
