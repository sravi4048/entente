# ---- 1. build the React frontend
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Python runtime: FastAPI + Diplomacy adjudicator
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR=/app/static \
    DATA_DIR=/data \
    PORT=8000
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
# Heavy one-off engine work for the built-in maps runs here, not on the 512 MB server: computing a big map's
# convoy paths takes over 1 GB. The results go into the engine's cache inside the image.
RUN HOME=/tmp/bake DATA_DIR=/tmp/bake python -m app.bake && rm -rf /tmp/bake
COPY --from=web /web/dist ./static
RUN mkdir -p /data && useradd --create-home --uid 1000 entente && chown -R entente /data /app
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/healthz')"
# Starts as root only to chown the mounted volume (Fly/Docker volumes mount root-owned),
# then drops to the unprivileged user. HOME is set here because Fly's init overrides
# image ENV HOME; the engine caches an uploaded map's convoy paths under $HOME/.cache, so HOME is on the
# data volume and they survive deploys (built-in maps' paths are baked into the image above).
# One worker on purpose: websockets and the deadline scheduler live in-process.
CMD ["sh", "-c", "mkdir -p \"$DATA_DIR/home\" && chown -R entente:entente \"$DATA_DIR\" && exec env HOME=\"$DATA_DIR/home\" setpriv --reuid=entente --regid=entente --init-groups uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
