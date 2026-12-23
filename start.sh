#!/usr/bin/env bash
# PCB Sentinel - one command start.
#
#   ./start.sh            # start (Docker if installed, else local Python)
#   ./start.sh --build    # rebuild the image first
#   ./start.sh stop       # stop the Docker container
#
# Docker is the easy path. Without Docker the script builds a local venv and the
# dashboard once, then serves it. It needs python3 and node/npm for that path.
set -euo pipefail

cd "$(dirname "$0")"
PORT="${PCB_SENTINEL_PORT:-8000}"
URL="http://127.0.0.1:${PORT}"

have() { command -v "$1" >/dev/null 2>&1; }

compose() {
  if have docker && docker compose version >/dev/null 2>&1; then
    docker compose "$@"
  else
    docker-compose "$@"
  fi
}

wait_health() {
  for _ in $(seq 1 60); do
    if curl -fsS "${URL}/api/health" >/dev/null 2>&1; then
      echo ""
      echo "PCB Sentinel is running: ${URL}"
      echo "Drop a KiCad ZIP on the first screen, then click 'Start verification and get the report'."
      echo "Stop it with: ./start.sh stop"
      return 0
    fi
    sleep 1
  done
  echo "The app did not answer on ${URL}. Check the log: ./start.sh logs" >&2
  return 1
}

if [[ "${1:-}" == "stop" ]]; then
  if have docker; then compose down; fi
  pkill -f "pcb-sentinel serve" 2>/dev/null || true
  echo "Stopped."
  exit 0
fi

if [[ "${1:-}" == "logs" ]]; then
  compose logs -f
  exit 0
fi

if have docker && (docker info >/dev/null 2>&1); then
  if [[ "${1:-}" == "--build" ]]; then
    compose build
  fi
  echo "Starting PCB Sentinel with Docker..."
  PCB_SENTINEL_PORT="$PORT" compose up -d --build
  wait_health
  exit 0
fi

echo "Docker is not available. Starting PCB Sentinel locally instead."
if [[ ! -x .venv/bin/python ]] && [[ ! -x .venv/Scripts/python.exe ]]; then
  echo "Creating Python environment (one time)..."
  python3 -m venv .venv
fi
PY=".venv/bin/python"
[[ -x "$PY" ]] || PY=".venv/Scripts/python.exe"
"$PY" -m pip install -q -e ".[dev]"
if [[ ! -f frontend/dist/index.html ]]; then
  if ! have npm; then
    echo "Missing npm. Install Node.js 22, or install Docker and run ./start.sh again." >&2
    exit 1
  fi
  echo "Building the dashboard (one time)..."
  (cd frontend && npm ci --no-audit --no-fund && npm run build)
fi
echo "Starting PCB Sentinel locally on ${URL} ..."
"$PY" -m pcb_sentinel.cli serve --port "$PORT" &
wait_health
wait
