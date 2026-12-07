# AssetFlow Deployment Guide

Production topology: **API** on Cloudflare Python Workers (`assetflow-api.melkamubayu2.workers.dev`) → **Hyperdrive** → **Neon PostgreSQL**; **admin web** on Cloudflare Pages; **mobile** APK/AAB built by GitHub Actions.

## 1. One-time setup

### GitHub repository secrets (Settings → Secrets and variables → Actions)

| Secret | Used by | Value |
|---|---|---|
| `NEON_DATABASE_URL` | deploy-backend | Neon **direct** connection string for the role that **owns the tables (`assetflow_owner`)** — migrations need table ownership |
| `CLOUDFLARE_API_TOKEN` | deploy-backend, deploy-admin | Token with *Workers Scripts:Edit*, *Cloudflare Pages:Edit*, *Hyperdrive:Read* |
| `CLOUDFLARE_ACCOUNT_ID` | both | Your Cloudflare account id |
| `ANDROID_KEYSTORE_BASE64` (+ `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`) | mobile CI | `base64 -w0 release.jks`; without them APKs are debug-signed |

Create a GitHub *environment* named `production` (optionally with required reviewers) — both deploy workflows use it.

### Worker secrets (once, from `assetflow-backend/`)

```bash
# >= 32 random bytes. Changing it signs every user out.
python -c "import secrets; print(secrets.token_urlsafe(48))" | npx wrangler secret put JWT_SECRET_KEY
# ENVIRONMENT=production is already configured on the live Worker (/health reports it).
```

CORS: the API allows all origins without credentials (Bearer tokens, no cookies). To restrict, set `CORS_ORIGINS='["https://assetflow-admin.pages.dev"]'`.

## 2. Release procedure (in this order)

1. **Recovery point**: in Neon, create a branch from `main` named `pre-release-YYYYMMDD` (instant, copy-on-write).
2. **Merge** the reviewed PR to `master`. CI must be green (backend, mobile, admin + E2E).
3. **Backend**: Actions → *Deploy backend* → Run workflow → type `deploy`. It runs `alembic upgrade head` against Neon **first** (migration 0002 is additive: new columns with defaults, new indexes, no data changes), then deploys the Worker and checks `/health` and `/health/ready`.
   > Important: the new code reads the new `users` columns. Never deploy the Worker before the migration has run.
4. **Admin web**: Actions → *Deploy admin web* → `deploy`. URL: `https://assetflow-admin.pages.dev` (first run creates the Pages project).
5. **Mobile**: download `AssetFlow-release-apk` / `AssetFlow-release-aab` from the *Mobile CI* run on `master`.
6. **Verify** (checklist): `/health/ready` shows `schema_revision: 0002`; sign in on admin and mobile; record a small revenue on mobile → visible in admin *Revenue & Expenses*; delete it from admin → account balance returns to the previous value; check Worker logs (Cloudflare dashboard → Workers → assetflow-api → Logs).

### Manual alternative (no GitHub secrets)

```bash
cd assetflow-backend
pip install -r requirements.txt
DATABASE_URL='<neon url>' PYTHONPATH=src alembic upgrade head
uv run pywrangler deploy
cd ../assetflow-admin && npm ci && VITE_API_BASE_URL=https://assetflow-api.melkamubayu2.workers.dev/api/v1 npm run build
npx wrangler pages deploy dist --project-name assetflow-admin
```

## 3. Rollback

- **Worker**: Cloudflare dashboard → Workers → assetflow-api → *Deployments* → roll back to the previous version (or `npx wrangler rollback`). The previous code works with the 0002 schema (columns are additive), so no DB rollback is needed.
- **Admin**: Pages → assetflow-admin → *Deployments* → roll back.
- **Database**: only if truly needed: `alembic downgrade 0001` drops the new columns (lockout state, `password_changed_at`, project idempotency keys). For data recovery use the Neon branch from step 1.

## 4. First super_admin on an empty database

The seed refuses to create an admin with the development password when `ENVIRONMENT=production`:

```bash
DATABASE_URL='<neon url>' ENVIRONMENT=production JWT_SECRET_KEY=<any 32+ chars> \
SEED_ADMIN_EMAIL=you@example.com SEED_ADMIN_PASSWORD='<strong password>' \
PYTHONPATH=src python -m app.seed
```

If the existing production admin still uses the documented default password, **change it now** (admin web → My Account) — it is published in this repository's history.

## 5. Local development

```bash
cd assetflow-backend && docker compose up --build        # API on :8000 (migrates + seeds)
cd assetflow-admin && cp .env.example .env && sed -i 's#https://.*#http://localhost:8000/api/v1#' .env && npm ci && npm run dev
cd assetflow_mobile && flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```

## 6. Monitoring

- Liveness `/health`, readiness `/health/ready` (point an uptime monitor such as Cloudflare Health Checks or UptimeRobot at `/health/ready`).
- Worker observability is enabled in `wrangler.jsonc`; every response carries `X-Request-ID`, which also appears in error bodies for log correlation.
- Notifications: schedule `POST /api/v1/notifications/generate` (manager/super_admin token) daily, or add a Cron Trigger.

## 7. Production facts (first deployment, 2026-12-07)

- Live: API `https://assetflow-api.melkamubayu2.workers.dev` (Worker version 1.1.0, schema `0002`), admin `https://assetflow-admin.pages.dev`.
- Production had been created at an uncommitted Alembic revision `d9655a10e45b`. A read-only inspection proved it identical to `0001`; `scripts/adopt_production_schema.py` re-labelled it (guarded, aborts on any unexpected difference) and `0002` was applied.
- Tables are owned by `assetflow_owner`; the deploy secret must use that role.
- `wrangler deploy` replaces dashboard-only Worker variables. `ENVIRONMENT` is now declared in `wrangler.jsonc` and `keep_vars` is on. Secrets (`JWT_SECRET_KEY`) are unaffected.
- Neon auto-suspends idle compute: the first request after idle may get `503`; clients retry automatically.
- Tools: *Inspect production schema (read-only)* and *Production smoke test (read-only)* workflows can be run at any time.

## 8. EthioDeploy (current production, from 2026-12-08)

- **URL:** https://bw-familly.ethiodeploy.app (admin website at `/`, API at `/api/v1`, mobile app default).
- One service built from the root `Dockerfile` (admin site + API). Every push to `master` auto-deploys; *Deploy to EthioDeploy* runs it on demand and sets variables through EthioDeploy's HTTP API (their Node CLI is blocked by bot protection from CI runners).
- Variables: `JWT_SECRET_KEY` (generated once, sensitive), `DATABASE_URL`, `ENVIRONMENT=production`. EthioDeploy routes traffic to `PORT` 3000.
- Database: currently the Neon database (`database=neon`). To move to EthioDeploy's own Postgres: add it in the project's **Addons** tab, delete the manual `DATABASE_URL` variable, then run *Deploy to EthioDeploy* with `database=addon` — the first start copies all data from Neon (`SOURCE_DATABASE_URL`, insert-only, skipped once users exist).
- Rollback: EthioDeploy keeps the previous container live if a new one fails its health check; to roll back a bad release, revert the commit on `master` (auto-deploys). The Cloudflare deployment remains available as a fallback.
