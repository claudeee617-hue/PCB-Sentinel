# PCB Sentinel - Project Overview (v1.4.0)

## What this project is
PCB Sentinel is a software-first PCB verification, simulation and constrained auto-repair
tool for KiCad projects. It reads a KiCad project archive, runs many checks, simulates
circuits, plans repairs, and shows results in a dashboard and reports.

Repository: https://github.com/claudeee617-hue/PCB-Sentinel
License: MIT (holder: claudeee617-hue, year 2026)

## What it does
- Parses KiCad schematics (.kicad_sch), PCBs (.kicad_pcb), Gerber, Excellon, BOM,
  placement, 3D models and .kicad_pro files.
- Runs schematic checks, PCB checks, cross-artifact checks, DFM checks (silk text,
  solder mask bridge, per-pad mask margins, via tenting) and electrical analysis.
- Runs native ERC/DRC through KiCad 9+ when available (KiCad 7 is reported as
  BLOCKED with the correct reason).
- Simulates circuits with ngspice (SPICE). Active parts without SPICE models are
  marked INCONCLUSIVE, not PASS.
- Plans repairs in three tiers:
  - Tier A: deterministic repairs.
  - Tier B: constrained deterministic repairs (silk width, via size, dangling stub,
    mask margin).
  - Tier C: high-risk edits (pad net assignment).
- All auto-applied repairs go through approval, diff, regression revalidation and
  undo. Repairs work on copies, never on the uploaded source.
- Produces reports (HTML, JSON, result bundle zip) and a gate decision
  (PASS / HOLD / FAIL).
- Serves a dashboard ("Aurora" UI) built with vanilla TypeScript + Vite, including
  v2 views: Congestion heatmap, Panelization, Routing advisors, Fab tools,
  Specialist analyses, Insights & docs, Stack/3D/firmware, Reviews & release, plus
  Net explorer, BOM assistant and 3D viewer (P1 lab additions).
- Adds v2 local deterministic modules: congestion (F07), panelization (F19),
  ECO draft (F38), insights (F16/F26/F27/F29/F49/F50), toolkit
  (F06/F09/F10/F17/F18/F20-F23/F30-F32/F35-F37/F39-F43/F45/F46/F48),
  specialists (F01-F05/F08/F11-F15/F24/F25/F28/F33/F34/F44/F47) and a shared
  release-package builder (F46).
- CLI commands: `doctor`, `verify`, `serve`.

## What never happens
- A missing tool is never reported as PASS. It is reported as BLOCKED.
- Estimates are labeled `analytically_estimated`.
- Source files are never edited in place.

## Stack
- Backend: Python 3.12, FastAPI, pytest.
- Frontend: vanilla TypeScript + Vite.
- Tools: KiCad 9+ (ERC/DRC), ngspice (SPICE).
- CI: GitHub Actions (4 jobs: tests, frontend, real-tools, docker).
- Container: Docker image with ngspice and the built dashboard.

## What has been done (v1.3 -> v1.4)
- v1.3: DFM mask/silk checks, Tier B/C repairs, staged kicad-cli (chroot wrapper
  support), Aurora dashboard, tests (test_v13_features.py).
- v1.4: Dockerfile + .dockerignore, GitHub Actions CI, version bump to 1.4.0,
  README/AGENTS cleanup, release v1.4.0 on GitHub.
- Real tools verified: KiCad 9.0.3 and ngspice 42. Tests: 41 passed, 0 skipped.
  DemoBoard real run: 61 native ERC + 24 native DRC, ngspice RC simulation,
  gate HOLD (exit code 2).
- Browser flow verified: DemoBoard import -> Deep run -> 30 checks
  (13 FAIL / 15 WARNING / 3 BLOCKED / 2 INCONCLUSIVE), HOLD, 7 auto repairs,
  apply + toast + undo, board/sim views, no page errors.
- CI: all 4 jobs green on run 50505293156.
- Docker image smoke test: health 1.4.0, ngspice.available true, dashboard HTML
  contains "PCB Sentinel".
- GitHub repo polished: description, topics, MIT LICENSE, release v1.4.0 with
  zip asset.

## How to run
```
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
(cd frontend && npm ci && npm run build)
.venv/bin/pcb-sentinel doctor
.venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/demo --bundle
.venv/bin/pcb-sentinel serve --port 8000
```
Real tools need env vars:
```
export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
export PCB_SENTINEL_NGSPICE=/usr/local/bin/ngspice
```
Install them with `bash scripts/setup_sandbox_tools.sh` (needs root).

## Tests
```
.venv/bin/pytest -q
```
Expected: 145 passed, 1 warning (with real tools); 143 passed, 2 skipped (without real tools).

## Status matrix (P0 reliability)

| Item | Status |
| --- | --- |
| P0.1 CORS/origin allowlist + Docker bind docs + 0.0.0.0 warning | Implemented |
| P0.2 Bounded job queue + back-pressure (503) + /api/queue | Implemented |
| P0.3 Reproducible frontend build (npm ci + tsc + vite) in CI | Implemented |
| P0.4 Playwright browser E2E smoke (optional CI job) | Added, NOT TESTED locally |
| P0.5 Real-tool validation (KiCad 9 + ngspice) in CI | Implemented |
| P0.6 Documentation/version reconciliation | In progress |

## Status matrix (P2 advanced)

| Item | Status |
| --- | --- |
| P2.1 Ask Sentinel (read-only, off by default; `local` offline mode only; paid/cloud provider mode removed) | Implemented in API (`/api/assistant/status`, `/api/jobs/{id}/assistant`) and dashboard drawer; tests prove no network call is made |
| P2.2 Revision comparison (`/api/compare`, `pcb-sentinel compare`, `verify --baseline`) | Implemented (API + CLI + dashboard Compare view) |
| P2.3 CI integration (`verify --fail-on`, `--fail-on-regression`, `ci_summary.md`, composite action `.github/actions/pcb-sentinel`, `docs/CI_INTEGRATION.md`) | Implemented; action NOT TESTED on GitHub Actions |
| P2.4 Project/session management (rename, last opened, history export, dry-run retention cleanup, delete, support bundle without source/secrets) | Implemented (API + dashboard Project history view) |
| P2.5 Specialist adapters registry (`/api/jobs/{id}/adapters`) | Partial (dashboard card on the Simulation view): DC drop + impedance estimates already existed; thermal and SI/PI/RF are planned, EMC not supported - reported honestly, no new solver added |
| P2.6 Congestion heatmap (F07), panelization (F19), ECO draft (F38) | Implemented (API + dashboard views, read-only) |
| P2.7 Insights suite (F16/F26/F27/F29/F49/F50) | Implemented (API + dashboard **Insights & docs** / **Fab profiles**) |
| P2.8 Local toolkit (F06/F09/F10/F17/F18/F20-F23/F30-F32/F35-F37/F39-F43/F45/F46/F48) | Implemented (API + dashboard views; missing input -> BLOCKED) |
| P2.9 Specialist local analyses (F01-F05/F08/F11-F15/F24/F25/F28/F33/F34/F44/F47) | Implemented as deterministic local estimates/advisories with explicit limits (API + dashboard **Specialist analyses**); no paid API, no physical measurement claims |
| P2.10 Paid cloud assistant mode | Removed; Ask Sentinel is local-only and offline |

## Links
- Repo: https://github.com/claudeee617-hue/PCB-Sentinel
- CI run: https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/50505293156
- Release: https://github.com/claudeee617-hue/PCB-Sentinel/releases/tag/v1.4.0
- Zip asset: https://github.com/claudeee617-hue/PCB-Sentinel/releases/download/v1.4.0/PCB_Sentinel_v1_4.zip
