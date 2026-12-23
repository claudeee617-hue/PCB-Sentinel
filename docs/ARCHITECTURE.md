# Architecture

PCB Sentinel is a local-first verification service for KiCad projects. It combines a
Python verification engine, a FastAPI backend, and a vanilla TypeScript + Vite
dashboard. The engine never treats software checks as proof that a board will work.

## Components

| Path | Role |
| --- | --- |
| `pcb_sentinel/intake.py` | Safely inspect and extract ZIP uploads, reject unsafe archives, hash files, discover KiCad project candidates |
| `pcb_sentinel/parsers/` | Parse KiCad schematics and PCBs, Gerber, Excellon drill, BOM/CPL/assembly, and 3D model references into a project IR |
| `pcb_sentinel/engine/checks/` | Registered checks that inspect the IR and artifacts and return findings with evidence states |
| `pcb_sentinel/engine/orchestrator.py` | Run a job: select checks from a profile, execute them, aggregate findings, compute gate and coverage, write reports |
| `pcb_sentinel/engine/profiles.py` | Built-in check profiles and manufacturer limits |
| `pcb_sentinel/engine/repair.py` | Constrained repair plans and reversible apply/undo transactions |
| `pcb_sentinel/engine/reports.py` | HTML, PDF, JSON and CSV reports plus result bundles |
| `pcb_sentinel/engine/compare.py` | Compare two runs and detect regressions |
| `pcb_sentinel/engine/adapters.py` | Honest registry of optional/specialist analyses and what inputs they need |
| `pcb_sentinel/engine/assistant.py` | Optional local, offline Q&A over findings, with evidence references |
| `pcb_sentinel/tools.py` | Detect `kicad-cli` and `ngspice`, validate versions, stage KiCad runs in a scratch directory |
| `pcb_sentinel/api/main.py` | REST API, SSE progress stream, job queue and static dashboard serving |
| `pcb_sentinel/security.py` | Loopback default, bearer token, Host/Origin checks, rate limits, data quota |
| `pcb_sentinel/store.py` | On-disk project, job and event storage |
| `frontend/` | Dashboard: import, live run, results/repair, PCB/Gerber viewers, BOM, simulation, compare, history, reports |

## Data flow

1. **Import** — A ZIP is inspected for size, entry count, path traversal, symlinks,
   absolute paths and expansion limits, then extracted into a per-project directory.
   KiCad project candidates are discovered from `.kicad_pro`/`.kicad_pcb` files.
2. **Job** — The client selects a profile, manufacturer and optional run inputs
   (`net_currents`, `stackup`, `high_speed_nets`, `supply_voltage_v`, etc.).
3. **Parse** — The engine loads a project context: parsed schematic, PCB, fabrication
   files, assembly data, SPICE model files, and run options.
4. **Check** — The orchestrator runs the selected profile's checks. Each check returns
   `PASS`, `FAIL`, `WARNING`, `INFO`, `INCONCLUSIVE`, `BLOCKED` or `NOT_APPLICABLE`
   findings and state. Checks must not invent missing data; missing tools or inputs are
   `BLOCKED`, and simplified calculations are labeled `analytically_estimated`.
5. **Gate** — The aggregate gate is `HOLD` when supported checks have unwaived
   critical/error failures, `REVIEW REQUIRED` for review items, otherwise
   `SOFTWARE CHECKS PASSED` (explicitly not a fabrication guarantee).
6. **Report** — Reports, finding CSVs and an optional support/result bundle are written
   to the job directory and exposed through the API.
7. **Repair** — Repair plans are generated from findings, applied only to a working copy,
   validated by re-running checks, and recorded as undoable transactions.

## Evidence states and honesty rules

- **Simulated**: produced by a real tool run (for example ngspice) and labeled
  `simulated`.
- **Analytically estimated**: closed-form or simplified calculation. Never presented as
  a simulation or measurement.
- **Static geometry/rule check**: deterministic software rule on parsed data.
- **BLOCKED**: required external tool, input data or supported capability is absent.
  The reason is stored in the finding and metrics.
- **INCONCLUSIVE**: evidence exists but cannot establish pass/fail (for example active
  components without SPICE models, or partial/unsupported artifacts).
- **FAIL** is only reported from actual rule results or real tool output. Missing data is
  never silently converted to `PASS`.
- **EMC compliance** is intentionally unsupported. It is never inferred from geometry.
- Full-wave EM solving is listed as planned, not implemented. Thermal, SI/PI and RF
  capabilities are analytical adapters with explicit input requirements and limits.

## Job execution and concurrency

- Jobs run in background threads with a semaphore (`PCB_SENTINEL_MAX_CONCURRENT_JOBS`,
  default 2); the queue is bounded (`PCB_SENTINEL_MAX_QUEUED_JOBS`, default 8) and
  returns HTTP 503 when full.
- Progress events are persisted and streamed over SSE.
- Jobs can be canceled cooperatively before or during execution.
- KiCad commands run through `staged_kicad()`: the project is copied to an absolute
  scratch directory so the `kicad-cli-9` wrapper never needs access to `/workspace`.

## Dashboard

The dashboard is built into `frontend/dist` and served by FastAPI at `/`. It uses
`esc()`/DOM-safe rendering for project and finding text, horizontal scrolling for wide
tables, and responsive layouts. Main views: Import, Project & run, Live run, Results &
repair, PCB viewer, Gerber & drill, BOM & placement, Simulation, Compare runs, Project
history, Reports, plus feature views added on feature branches.

## Extension points

- Add a check by subclassing `Check` and registering it in
  `pcb_sentinel/engine/checks/`; add it to profiles in `profiles.py`.
- Add an adapter state (implemented/planned/not supported) in `engine/adapters.py` with
  required inputs and blocking reasons.
- Add manufacturer profiles with source URLs, verification date and per-limit basis.

## Limits

Checks use the selected manufacturer profile. When the KiCad project file declares
its own design rules (`board.design_settings.rules`) and a rule is tighter than the
profile, that rule is used instead and recorded in the report under
`options.project_rules_applied` with its source. A declared `0` is KiCad's "no limit".
