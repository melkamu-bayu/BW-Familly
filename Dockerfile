# AssetFlow single-service image: API + admin web console on one origin.
# Used by EthioDeploy (repository root). Requires env: DATABASE_URL,
# JWT_SECRET_KEY. Optional: SOURCE_DATABASE_URL (one-time import),
# SEED_ADMIN_EMAIL / SEED_ADMIN_PASSWORD (only for an empty database).

# ---- 1. build the admin web console ----
FROM node:22-alpine AS admin
WORKDIR /admin
COPY assetflow-admin/package.json assetflow-admin/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY assetflow-admin/ ./
# Same-origin API: the browser calls /api/v1 on this host.
ENV VITE_API_BASE_URL=/api/v1
RUN npx vite build

# ---- 2. API runtime ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/code/src \
    ENVIRONMENT=production \
    ADMIN_STATIC_DIR=/code/admin \
    PORT=3000
WORKDIR /code
COPY assetflow-backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY assetflow-backend/alembic.ini assetflow-backend/start.sh ./
COPY assetflow-backend/alembic ./alembic
COPY assetflow-backend/scripts ./scripts
COPY assetflow-backend/src ./src
COPY --from=admin /admin/dist ./admin
RUN chmod +x start.sh && useradd --create-home --uid 10001 assetflow
USER assetflow
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os,urllib.request,sys; sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"3000\")}/health').status==200 else 1)"
CMD ["./start.sh"]
