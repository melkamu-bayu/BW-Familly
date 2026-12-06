# Changelog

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
