# AGENTS.md — read this first (PCB Sentinel)

This file tells any AI agent (Claude, Codex, etc.) exactly what to do in a fresh chat / fresh sandbox.

> **Current task list for Freebuff / any agent: read `FREEBUFF_TASKS.md` and follow it step by step.**

## TL;DR for a new chat

1. Read this file and `README.md`.
2. Run the sandbox tool setup (installs ngspice + isolated KiCad 9; ~180 MB, a few minutes, needs root):
   ```bash
   bash scripts/setup_sandbox_tools.sh
   export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
   ```
   Check: `.venv/bin/pcb-sentinel doctor` must show `kicad-cli` version `9.x` and `ngspice`.
3. Set up Python + frontend:
   ```bash
   python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
   (cd frontend && npm ci && npm run build)
   ```
4. Run tests and the demo:
   ```bash
   .venv/bin/pytest -q
   .venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/demo --bundle
   ```
5. To show the dashboard: `.venv/bin/pcb-sentinel serve --port 8000` (binds 127.0.0.1; or `cd frontend && npm run dev` on :3000 with the API on :8000). `serve` **refuses** a non-loopback `--host` unless `PCB_SENTINEL_API_TOKEN` (16+ chars) is set, because the API has no login of its own. Never work around that by exporting `PCB_SENTINEL_ALLOW_INSECURE_BIND=1` on a machine that other people can reach.

## Facts an agent must not get wrong

- **The sandbox is not persistent.** Installed tools disappear after the chat ends. `PCB_Sentinel_v1_4.zip` and this script are what survive. Re-run `scripts/setup_sandbox_tools.sh` in every new chat.
- If `setup_sandbox_tools.sh` needs root and the chat is not root, say so and do not fake tool results. The tests then skip the real-tool cases (they need `kicad-cli` 8+).
- **Ubuntu 24.04 only ships KiCad 7.0.11** which has no `pcb drc` / `sch erc`. Native ERC/DRC need **KiCad 8+**; the script unpacks KiCad 9.0.3 into `/opt/kc9` and exposes `/usr/local/bin/kicad-cli-9`. The adapter checks the version and reports KiCad 7 as `BLOCKED` with the right reason.
- `kicad-cli-9` is a chroot wrapper. As root it chroots directly; as a normal user it uses an unprivileged user+mount namespace (`unshare -Urm`) so it works on CI runners without sudo. If neither is permitted, the wrapper exits with a clear BLOCKED message, and `doctor` reports `available: false`, not a fake version. Relative file arguments are made absolute by the wrapper, but it can only see `/tmp`, `/home`, `/mnt`, `/proc`, `/dev`. The adapter stages projects into an absolute temp dir under `/tmp` (`pcb_sentinel.tools.staged_kicad`), so do not pass `/workspace/...` paths directly to it.
- Never fake a `PASS`. Missing tools = `BLOCKED`; active parts without SPICE models = `INCONCLUSIVE`; estimates are labeled `analytically_estimated`.
- Never edit uploaded source files in place. Repairs work in a new copy (`data/projects/<pid>/work/<txn>`) with diff, approval, regression revalidation and undo.
- Tier A = deterministic repairs; Tier B = constrained deterministic repairs (silk width, via size, dangling stub, mask margin); Tier C = high-risk edits (pad net assignment). All auto-applied actions go through approval + regression + undo.
- Frontend is vanilla TypeScript + Vite (no React). Rebuild with `npm run build`; FastAPI serves `frontend/dist`.

## Where things are

- `pcb_sentinel/parsers/` — KiCad schematic/PCB, Gerber, Excellon, BOM, placement, 3D models, `.kicad_pro`.
- `pcb_sentinel/engine/checks/` — schematic, pcb (native DRC), cross-artifact, dfm (silk/mask), analysis, simulation.
- `pcb_sentinel/engine/repair.py` — repair planner + patch applier (diff, approve, revalidate, undo).
- `pcb_sentinel/tools.py` — tool discovery, version gate, `staged_kicad`.
- `pcb_sentinel/api/main.py` — FastAPI + static dashboard; `pcb_sentinel/cli.py` — `doctor`, `verify`, `serve`.
- `frontend/src/` — `main.ts`, `style.css`, `boardView.ts`, `charts.ts`, `api.ts`; `index.html` holds the inline boot loader.
- `tests/` — pytest suite; `tests/test_real_tools.py` uses real tools when present.
- `Dockerfile` + `.dockerignore` — image with ngspice, built dashboard, `pcb-sentinel serve` on :8000 (data volume `/data`; no kicad-cli 9 inside).
- `.github/workflows/ci.yml` — CI jobs: `tests`, `frontend`, `real-tools` (runs `setup_sandbox_tools.sh`), `docker` (build + smoke test `/api/health`, `/api/toolchain`, dashboard).
- `samples/make_sample.py` — regenerates `samples/DemoBoard.zip` with intentional defects.

## Verification before you report success

- `.venv/bin/pytest -q` (expect all pass; 2 skips only when real tools are absent).
- `cd frontend && npm run build` when UI changed.
- `pcb-sentinel verify samples/DemoBoard.zip --profile Deep ...` prints the gate; exit code 2 means `HOLD`.
- Never claim a UI change looks right without viewing it in a browser.
