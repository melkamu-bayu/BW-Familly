# Changelog

## 2.6.0 — 2026-12-11 (branch `feat/user-idle-timeout-setting`)

### Added
- **Log out after inactivity** is a per-user setting: 1, 2, 3, 5, 10 or 15 minutes (the API accepts any whole minute 1-15; default and maximum 15). Set it in the admin web (My Account > Security & Active Sessions) or the app (More > Automatic logout); it is saved to the account (migration 0008, CHECK 1-15) and applies at once to all the user's sessions, each measured on its own activity.
- Warning *Your session is about to expire due to inactivity.* with *Continue Session*, one minute before (30 seconds for a 1-minute limit); after the limit: *You have been logged out due to inactivity. Please sign in again.*
- Changes made on one device reach the others with the next activity heartbeat (within a minute of use).

### Fixed
- Active Sessions showed the hosting platform's internal proxy IP (10.0.250.1) instead of the device's; the forwarded-address chain is now read from the right, skipping internal proxies.
- Admin web: cached server data is cleared from memory on every sign-out.
- Mobile: reopening the app (also offline) after the idle limit no longer restores the session; on sign-out, cached server data is removed from the phone; records recorded offline upload only for the user who recorded them.

## 2.5.0 — 2026-12-10 (branch `feat/idle-session-timeout`)

### Added
- **Automatic sign-out after inactivity** (default 15 minutes, `SESSION_IDLE_TIMEOUT_MINUTES`, 0 = off), enforced by the server and by both apps:
  - server: a session with no user activity for the limit loses access at once and cannot be refreshed; automatic polling and token refreshes do not count as activity; audited as `idle_timeout` (server) or `idle_logout` (app).
  - admin web and mobile app: keyboard/mouse/touch/scroll count as activity; *Are you still there?* appears one minute before with *Stay signed in* / *Sign out now*; the sign-in screen then explains why. In the app, time in the background counts; records waiting to sync stay on the device.

### Fixed
- An intermittent backend test failure: the revenue import test built its .xlsx twice and files embed their creation time.

## 2.4.0 — 2026-12-10 (branch `feat/mobile-admin-session-management`)

### Added
- **Security & Active Sessions** on My Account (admin web): every sign-in is a session (kept across token rotation) with browser/OS, device type, IP, sign-in and last-activity times; this device is marked. Sign out one session, *Log Out All Other Devices*, *Log Out Everywhere*. Revoking a session cuts its API access immediately (access tokens carry the session id and every request checks it). Per-user rate limit; audited under module *auth*. The mobile app identifies itself as "BW Family mobile app".
- Responsive audit (`e2e/responsive-audit.spec.ts`): 15 admin routes and 5 dialogs at 9 screen sizes from 320×568 to 1920×1080, with realistic data.

### Changed
- The gold-mining project ledger is retired: no screens (web and mobile), no endpoints; `/project` opens Business Ventures. Its tables and rows are kept; historical entries show read-only on the Gold Mining business. The business's ledger unit, labelled "Projects", now carries the business's name.
- Changing your password signs out your other devices and keeps this one signed in.
- Staff and viewer roles can read Business Ventures (they could read the gold-mining project before).

### Fixed
- Presenting a refresh token that had been revoked by sign-out was treated as token theft and signed the user out on every device.
- Phones: dashboard and Intelligence pages scrolled sideways (wide tables widened their grid cell); 10 tables now scroll inside their card; mobile menu button is a 44px target; the menu drawer closes when tapping outside or pressing Escape; dialogs fit small screens.
- The client IP is taken from the proxy-added (right-most) `X-Forwarded-For` entry, not the client-supplied one.

## 2.3.0 — 2026-12-10 (branch `feat/business-ventures-user-admin`)

### Added
- **Business Ventures** replaces the Gold-Mining Project category: configurable business types (data, not code), businesses with type, location, responsible person, start date, capital, valuation, status, notes and supporting documents; assign, transfer and remove existing assets with full history (no duplicate asset records). The existing Gold-Mining project is preserved and linked to a "Gold Mining Project" business.
- **Mobile app Business Ventures** (Assets tab > Business ventures): list with search and filters, business types, add/edit business, details with finance, assign/transfer/remove assets, assignment history, and document upload/download/remove. Covered by widget tests and the emulator journey.
- Asset categories Equipment, Electronics, Furniture and Other assets in the existing asset module (web and mobile form; Equipment segment on mobile).
- **Super Admin user management**: details, role/status filters, suspend/lift, sign out everywhere, and soft delete with typed e-mail confirmation and reason. Backend guards: no self-deletion, never the last active super admin, super admin only, confirmation required. Deleted identities stay on transactions, assets and audit records.
- **Audit trail**: actor name and role, module, record name, request id, IP and result on every new entry; refused sensitive operations are recorded; search, module and result filters. The table is append-only at database level (UPDATE/DELETE/TRUNCATE rejected).
- Migration 0006 (additive; conservative, refusing downgrade). Docs: `docs/BUSINESS_VENTURES_AND_USER_ADMIN.md`.

### Changed
- Fleet analytics and utilisation count only vehicles and machines.
- Reports show the PROJECT category as "Business Ventures".

## 2.2.1 — 2026-12-09 (branch `fix/bw-family-branding`)

### Fixed
- Official name is now spelled **BW Family Asset Manager** everywhere it is shown: admin web (browser title, login, sidebar, error messages, BI texts), mobile app (Android app label, login, home header, logo accessibility label, app-lock prompt, error messages), backend texts (BI advisor/summary, import templates, template download file names) and docs.
- Migration 0005 (data only, reversible) corrects the spelling in the three curated market-research texts already stored in the database.
- `tests/test_branding.py` and `e2e/branding.spec.ts` guard against the old spelling.
- Unchanged on purpose: the EthioDeploy domain/project `bw-familly` (live URL used by the deployed apps), the GitHub repository name, and historical changelog entries.

## 2.2.0 — 2026-12-09 (Bulk Import Center, branch `feature/bulk-import`)

### Added
- **Bulk Import Center** (admin web, Administration > Import Center): Excel/CSV templates generated by the app (instructions, dropdowns, examples, live lists), upload with progress, row-level validation, preview with financial and inventory impact, modes Create new / Skip duplicates / Update existing / Strict, results, history and downloadable error reports. Covers revenue, expenses, products, sales (multi-line invoices) and purchases (multi-line orders).
- Migration 0004 (additive): `import_batches`, `expense_transactions.reference_number`, `imports:create` permission (manager, accountant).
- Sample import files in `docs/import-samples/`; docs in `docs/BULK_IMPORT.md`.

### Changed
- Revenue/expense and shop purchase/sale recording moved into shared services (`ledger_service`, `shop_service`) used by both manual entry and imports. Behaviour unchanged (all existing tests pass).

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
