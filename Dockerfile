# syntax=docker/dockerfile:1
#
# One image serves everything: FastAPI exposes /api and also serves the built React app.
#   docker build -t insightrag .
#   docker run -p 8000:8000 -e AUTH_SECRET=... -e OPENROUTER_API_KEY=... -v insightrag-data:/var/data insightrag

# ---- Stage 1: build the React frontend ---------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY Frontend/package.json Frontend/package-lock.json ./
RUN npm ci
COPY Frontend/ ./
RUN npm run build

# ---- Stage 2: API + built frontend --------------------------------------------
FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/var/data \
    FRONTEND_DIST=/app/static \
    FASTEMBED_CACHE_PATH=/opt/models \
    PORT=8000

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app

COPY Backend/requirements.txt ./
RUN pip install -r requirements.txt

# Bake the models into the image (cached until the script or requirements change).
# Build with --build-arg PRELOAD_RERANKER=true to include the cross-encoder as well.
ARG PRELOAD_RERANKER=false
COPY Backend/scripts/download_models.py /tmp/download_models.py
RUN if [ "$PRELOAD_RERANKER" = "true" ]; then python /tmp/download_models.py --reranker; else python /tmp/download_models.py; fi \
    && rm /tmp/download_models.py \
    && chmod -R a+rX /opt/models

COPY Backend/ ./
COPY --from=web /web/dist ./static
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh && mkdir -p /var/data && chown app:app /var/data

EXPOSE 8000
VOLUME ["/var/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health/live' % os.environ.get('PORT', '8000'), timeout=4)"

ENTRYPOINT ["entrypoint.sh"]
# Shell form so ${PORT} (set by Render) is expanded. --proxy-headers makes client IPs and
# https scheme come from the load balancer, which the rate limiter and redirects rely on.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
