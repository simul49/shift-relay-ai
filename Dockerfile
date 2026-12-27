FROM node:24-alpine AS ui
WORKDIR /build/web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
COPY shiftrelay/hazards.json /build/shiftrelay/hazards.json
RUN npm run build

FROM python:3.12-slim AS core
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache && useradd -m -u 10001 relay
EXPOSE 8210
CMD ["/app/.venv/bin/uvicorn", "shiftrelay.main:app", "--host", "0.0.0.0", "--port", "8210", "--no-access-log"]

FROM core AS voice
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && uv sync --frozen --no-dev --no-install-project --extra voice --no-cache \
    && install -d -o relay -g relay /app/models
ENV RELAY_MODEL_DIR=/app/models HF_HOME=/tmp/hf HF_HUB_DISABLE_TELEMETRY=1
COPY scripts/download_voice.py ./scripts/
COPY shiftrelay/ ./shiftrelay/
COPY --from=ui /build/web/dist ./web/dist/
USER relay

FROM core AS runtime
COPY shiftrelay/ ./shiftrelay/
COPY --from=ui /build/web/dist ./web/dist/
USER relay
