# Stage 1: Build React + TypeScript frontend bundle
FROM node:22-alpine AS web-builder
WORKDIR /app
COPY packages/contracts ./packages/contracts
COPY apps/web/package*.json ./apps/web/
RUN npm --prefix apps/web ci
COPY apps/web ./apps/web
RUN npm --prefix apps/web run build

# Stage 2: Runtime Python FastAPI + OpenCV + Static UI
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AEGIS_ENV=production \
    AEGIS_SERVE_STATIC=true \
    AEGIS_DB_PATH=/app/data/aegis360.db \
    AEGIS_UPLOAD_DIR=/app/uploads \
    AEGIS_OUTPUT_DIR=/app/outputs

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY services/api/requirements.txt ./services/api/requirements.txt
RUN pip install --no-cache-dir -r services/api/requirements.txt

COPY services ./services
COPY packages ./packages
COPY --from=web-builder /app/apps/web/dist ./apps/web/dist

RUN useradd --create-home --shell /bin/bash aegis \
    && mkdir -p /app/data /app/uploads /app/outputs \
    && chown -R aegis:aegis /app

USER aegis
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health')"

CMD ["sh", "-c", "uvicorn services.api.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
