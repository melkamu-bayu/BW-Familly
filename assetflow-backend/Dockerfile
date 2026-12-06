# Local / self-hosted image. Production runs on Cloudflare Python Workers
# (see wrangler.jsonc and DEPLOYMENT_GUIDE.md); this image is for local
# development, CI and as a fallback host.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/code/src

WORKDIR /code

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini entrypoint.sh ./
COPY alembic ./alembic
COPY src ./src

RUN chmod +x entrypoint.sh && useradd --create-home --uid 10001 assetflow
USER assetflow

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

CMD ["./entrypoint.sh"]
