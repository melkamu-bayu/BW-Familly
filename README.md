# AssetFlow (BW-Familly)

Business, revenue and expense management for a family business portfolio — vehicles, heavy machines, rental houses, a construction-materials shop and a gold-mining project — with one shared ledger.

| Component | Folder | Stack | Production |
|---|---|---|---|
| API | `assetflow-backend/` | FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL | Cloudflare Python Worker → Hyperdrive → Neon: `https://assetflow-api.melkamubayu2.workers.dev` |
| Mobile app | `assetflow_mobile/` | Flutter · Riverpod · Dio · SQLite outbox | APK/AAB from GitHub Actions (*Mobile CI*) |
| Admin web | `assetflow-admin/` | React 18 · TypeScript · Vite · TanStack Query | Cloudflare Pages (`assetflow-admin`) via *Deploy admin web* |

## Documentation

- [Architecture](docs/ARCHITECTURE.md) · [Database schema](docs/DATABASE_SCHEMA.md) · [API](docs/API_DOCUMENTATION.md)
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
```

CI runs all of these on every pull request (`.github/workflows/`).

## Deploying

Merge to `master` with green CI, then run *Deploy backend* (applies Neon migrations first, then the Worker) and *Deploy admin web* from the Actions tab. Required secrets and the full checklist, including rollback, are in the [deployment guide](docs/DEPLOYMENT_GUIDE.md).
