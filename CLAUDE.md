# CLAUDE.md

Before doing anything in this repository, read **AGENTS.md** and follow it.

Quick start for a fresh sandbox:

```bash
bash scripts/setup_sandbox_tools.sh                 # ngspice + KiCad 9.0.3 (needs root; ~180 MB)
export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
(cd frontend && npm ci && npm run build)
.venv/bin/pytest -q
.venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/demo --bundle
```

Rules: never fake a PASS, never hide a BLOCKED/INCONCLUSIVE state, stage KiCad runs under `/tmp` (the adapter does this), and always approve repair actions before applying them.
