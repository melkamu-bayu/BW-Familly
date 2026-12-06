# AssetFlow Security Report

Review date: 2026-12-06 · Scope: backend API, mobile app, admin web, CI/CD, deployment config · Reference: OWASP ASVS 4 / OWASP API Security Top 10 (2023).

## Findings and status

| # | Severity | Finding | Status |
|---|---|---|---|
| S1 | Critical | Seed script (run on every container start) hard-deleted revenue/expense/maintenance rows for a list of unit names, without recomputing balances. Any unit later created with one of those names lost its financial history on the next restart. | **Fixed** – removed; seed is create-only. Regression test. |
| S2 | High | Broken function-level authorization in `/sync/push`: a user with only `revenue:create` could create expenses (and `/sync/pull` exposed expenses to `revenue:read`). | **Fixed** – per-item permission checks. Regression test proves the bypass is closed. |
| S3 | High | No brute-force protection on login or device PIN (unlimited guesses; 4-digit PIN). | **Fixed** – lockout after 5 failures (15 min) for both; admin unlock; audit entries. |
| S4 | High | No way to change a password, no user administration; default admin password `ChangeMe123!` published in README. | **Fixed** – change-password (revokes other sessions), admin user management & reset; seed refuses the default password in production. **Action required:** change the production admin password if it is still the default. |
| S5 | High | Production could start with the placeholder JWT secret (Docker path). | **Fixed** – startup refuses default/short secrets when `ENVIRONMENT=production`. |
| S6 | High | Mobile: concurrent refreshes replayed the rotating refresh token → server revoked every session (forced logouts); offline launch wiped tokens. | **Fixed** – single-flight refresh, 30 s server grace window (409), offline-safe session restore. |
| S7 | Medium | Raw database exceptions (SQL text) returned to clients in `/sync/push` errors. | **Fixed** – generic message; details logged server-side with request id. |
| S8 | Medium | Unhandled DB errors returned 500 with framework defaults; over-long strings caused 500s. | **Fixed** – global handlers (409/422/503), schema length limits. |
| S9 | Medium | CORS `*` combined with `allow_credentials=True`. | **Fixed** – credentials disabled (Bearer header auth only), explicit methods/headers. |
| S10 | Medium | Missing security headers. | **Fixed** – `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store` on API; strict CSP on admin web. |
| S11 | Medium | Account enumeration via login timing (unknown e-mail skipped argon2). | **Fixed** – dummy hash verification. |
| S12 | Medium | Race conditions: concurrent sales could oversell; concurrent balance recomputation; duplicate project investments on retry. | **Fixed** – row locks, idempotency key (migration 0002), tests incl. an 8-thread oversell test. |
| S13 | Medium | Android: biometric unlock non-functional; `allowBackup` default true (app data in device backups); release signed with debug key. | **Fixed** – FragmentActivity + `USE_BIOMETRIC`, `allowBackup=false`, `usesCleartextTraffic=false`; optional release keystore from CI secrets. |
| S14 | Medium | Admin web dependency `react-router` 6.x had high-severity advisories (open redirect, ReDoS). | **Fixed** – upgraded to 7.18.7; `npm audit --audit-level=high` gate in CI. |
| S15 | Low | `/notifications/generate` callable by any reader. | **Fixed** – `notifications:generate` permission (manager+). |
| S16 | Low | Worker JWT secret length not enforced (would break existing sessions if enforced). | Documented – rotate to ≥32 bytes per DEPLOYMENT_GUIDE. |
| S17 | Low | Rate limiter fails open if the Cloudflare/Redis limiter errors. | Accepted (availability over throttling); login/PIN lockout no longer depends on it. |
| S18 | Info | Refresh token kept in `sessionStorage` in the admin web (XSS would expose it). | Mitigated by strict CSP (`script-src 'self'`), no inline scripts, React escaping. |

## Controls verified by automated tests

Authentication (bad credentials, tampered/expired/wrong-type tokens, lockout, unlock, refresh rotation + replay detection, logout revocation, password policy & change, PIN lockout), authorization (viewer/staff/manager/accountant cannot reach admin, backup, transfers, deletes; per-entity sync permissions; deactivated users lose access immediately), input validation (422 instead of 500), idempotency and concurrency. See TESTING_REPORT.md.

## Not verified / residual risk

- No penetration test against the live Worker; no load test.
- Python dependency audit (`pip-audit`) runs in CI as informational only.
- Production secrets and Neon access controls are outside the repository and were not inspected.
