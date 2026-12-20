# syntax=docker/dockerfile:1
# PCB Sentinel v1.4 - dashboard + API with real ngspice.
# Native KiCad ERC/DRC stays BLOCKED in this image (no kicad-cli 9); internal checks,
# ngspice simulation, repairs and reports all work.
# Build:  docker build -t pcb-sentinel:1.4 .
# Run:    docker run --rm -p 127.0.0.1:8000:8000 -v pcb_sentinel_data:/data pcb-sentinel:1.4
# Open:   http://127.0.0.1:8000

# ---------- frontend build ----------
FROM node:22-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- runtime ----------
FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PCB_SENTINEL_DATA=/data \
    PCB_SENTINEL_ALLOW_INSECURE_BIND=1
# ^ The server must listen on 0.0.0.0 inside the container. That is only safe when the port is
#   published on 127.0.0.1 (see "Run" above). To publish it beyond this machine, set
#   -e PCB_SENTINEL_API_TOKEN=<16+ random characters> so every /api call requires a bearer token.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ngspice curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Editable install keeps __file__ at /app/pcb_sentinel, so the API finds /app/frontend/dist.
COPY pyproject.toml ./
COPY pcb_sentinel ./pcb_sentinel
RUN pip install -e .
COPY --from=frontend /src/frontend/dist ./frontend/dist
RUN useradd --create-home --uid 10001 sentinel \
    && mkdir -p /data \
    && chown -R sentinel:sentinel /data /app
USER sentinel
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1
CMD ["pcb-sentinel", "serve", "--host", "0.0.0.0", "--port", "8000"]
