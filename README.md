# BW Familly Asset Manager (AssetFlow)

Business, revenue and expense management for a family business portfolio — vehicles, heavy machines, rental houses, a construction-materials shop and a gold-mining project — with one shared ledger.

| Component | Folder | Stack | Production |
|---|---|---|---|
| API | `assetflow-backend/` | FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL | EthioDeploy: `https://bw-familly.ethiodeploy.app/api/v1` (Cloudflare Worker kept as fallback) |
| Mobile app | `assetflow_mobile/` | Flutter · Riverpod · go_router · Dio · SQLite outbox | APK/AAB from GitHub Actions (*Mobile CI*) — see [mobile audit](docs/MOBILE_AUDIT.md) |
| Admin web | `assetflow-admin/` | React 18 · TypeScript · Vite · TanStack Query | Served by the API at `https://bw-familly.ethiodeploy.app/` |

## Documentation

- [Architecture](docs/ARCHITECTURE.md) · [Database schema](docs/DATABASE_SCHEMA.md) · [API](docs/API_DOCUMENTATION.md)
- [Mobile audit & admin/mobile feature matrix](docs/MOBILE_AUDIT.md)
- [BW AI Business Intelligence](docs/AI_BUSINESS_INTELLIGENCE.md): metrics, forecasting method, alerts, market research, advisor, governance and the optional AI provider settings
- [Bulk Import Center](docs/BULK_IMPORT.md): Excel/CSV templates and imports for revenue, expenses, products, sales and purchases (sample files in docs/import-samples)
- [Deployment guide](docs/DEPLOYMENT_GUIDE.md) · [Testing report](docs/TESTING_REPORT.md) · [Security report](docs/SECURITY_REPORT.md) · [Changelog](CHANGELOG.md)

## Quick start (local)

```bash
# API + Postgres + Redis (migrates and seeds automatically)
cd assetflow-backend && docker compose up --build          # http://localhost:8000/docs

# Admin web
cd assetflow-admin && npm ci
VITE_API_BASE_URL=http://localhost:8000/api/v1 npm run dev  # http://localhost:5173

# Mobile (Android emulator)
cd assetflow_mobile && flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```

Local development login: `admin@assetflow.app` / `ChangeMe123!` (development only — production refuses to seed this password; change it if your production admin still uses it).

## Tests

```bash
cd assetflow-backend && pip install -r requirements-dev.txt && pytest          # needs Postgres (TEST_DATABASE_URL)
cd assetflow-admin && npm test && npx playwright test                           # E2E needs the API on :8000
cd assetflow_mobile && flutter analyze && flutter test
# Mobile E2E on an emulator (API on the host at :8000)
flutter test integration_test --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1 --dart-define=E2E_PASSWORD=ChangeMe123!
```

CI runs all of these on every pull request (`.github/workflows/`).

## Deploying

Merging to `master` auto-deploys the API and admin web to EthioDeploy (single service built from the root `Dockerfile`); run *Production smoke* (target `ethiodeploy`) afterwards. The Cloudflare workflows remain as a fallback. Secrets and rollback are in the [deployment guide](docs/DEPLOYMENT_GUIDE.md).
