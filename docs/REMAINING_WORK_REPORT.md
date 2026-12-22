# PCB Sentinel v2.1 — work report (Freebuff) and handoff to Claude

Date: 2026-12-22. Base: `main` after PR #30 (`b014b9d`). Branch: `p2/v2-sim-and-p1`.

## What Freebuff completed in this pass

### 1. Static checks upgraded to simulation (ngspice when installed, labelled fallback otherwise)

| Item | Before | Now | Honesty limits |
| --- | --- | --- | --- |
| F14 Power-on sequence | analytical timing only | Generated ngspice PWL transient deck (ideal source + 1 kohm load per rail); if ngspice is absent, an analytical linear-ramp waveform with the same shape is produced and labelled `ANALYTICALLY_ESTIMATED`. Dashboard draws a multi-rail waveform chart. | Regulator startup, UVLO, load transient not modelled. |
| F33 I2C/SPI/UART audit | static topology only | I2C rise-time simulation from connected pull-up resistor value + supplied `bus_capacitance_pf`; generated ngspice RC deck or analytical 0.8473·R·C waveform; compares with `max_rise_time_ns` (defaults by speed 100k/400k/1M). Dashboard chart. SPI/UART remain topology checks and say `NOT_TESTED` for runtime. | Needs declared bus capacitance; ideal RC, no bus capacitance from board geometry. |
| F34 Boot/reset analyzer | static net inspection | Finds reset R/C values in the schematic, computes tau and release time, runs generated ngspice RC transient (or analytical exponential waveform). Checks optional `min_reset_hold_ms` from supplied `mcu_data`; dashboard chart. | Boot strap polarity and MCU startup are not simulated; reset RC assumes pull-up + capacitor to ground. |
| F15 Thermal stress | steady-state estimate | Steady-state plus lumped thermal-RC transient when `thermal_capacitance_j_per_k` is supplied; dashboard chart. | Single-node lumped model, never thermal certification. |
| F08 Differential pairs | length/skew geometry | Adds first-order propagation delay and delay skew from declared `options.stackup.er`; reports `NOT_TESTED` for delay when stack-up is not declared. | Uniform `c/sqrt(er)` approximation, not a 2D field solver. |
| F12/F13 Monte Carlo / worst-case | analytical simulation | Already analytical simulation with recorded seed/corners; unchanged in this pass except wording and tests. ngspice-per-sample is left for Claude (see below). | Analytical passive formulas only. |
| F42/F43/F45 / P1.7 3D | JSON data only | Interactive 3D board viewer (pure canvas, no new dependency): drag/wheel/keyboard rotate, zoom, explode slider, labels, component table. Data includes pad-based bounding boxes and board outline. | Bounding-box preview with display-estimated heights; exact STEP/WRL meshes still not parsed. |
| F43 Signal animation | illustrative path data | Still path data (illustrative track order), not a timing solver. | Pending: animated playback + transmission-line timing is left for Claude. |
| F32 Firmware | metadata only | Unchanged: records supplied build metadata; does not compile or run firmware. | Firmware build execution needs an external toolchain and is left for Claude. |

### 2. P1 backlog status (from `FREEBUFF_TASKS.md`)

| # | Item | Status | Notes |
| --- | --- | --- | --- |
| 1 | Manufacturer DFM profiles | DONE | Every built-in profile now has `source`, `source_date`, `source_notes` and per-field `field_sources`. Vendor pages are cited for JLCPCB/PCBWay; non-published or generic values are explicitly marked conservative/project baseline. UI shows source/date and notes. |
| 2 | Accessibility pass | DONE | Audit fixes: visible focus ring verified with keyboard (2 px cyan), `aria-current="page"` and labels on nav, aria-labels on previously unnamed filters, repair checkboxes and JSON textareas, canvas roles/labels, reduced-motion CSS verified (`animation-name: none`), skip link already present. Automated browser audit across all 22 views found 0 unnamed buttons, 0 unlabeled fields, 0 canvas without accessible name. |
| 3 | Cross-artifact checks | DONE (already on `main` via PR #7) | Verified `bom_vs_pcb` already compares BOM value/footprint vs PCB; `docs/CROSS_ARTIFACT_GAPS.md` updated. Remaining "schematic placement hints" gap is not implementable (schematic has no placement data). |
| 4 | Net explorer | DONE | `toolkit.net_explorer` + `/api/jobs/{id}/net-explorer` + Dashboard **Net explorer** (summary KPIs, highlighted SVG board geometry, pads table, schematic pin connections). |
| 5 | SPICE builder | DONE | `engine/testbench.py` builds passive decks (RC/RL/LC/divider) from schematic values with finite/positive checks, an allow-list check of every generated line and no `.control`/`.include`/`.lib`. API: `GET /api/jobs/{id}/testbenches`; dashboard: **Testbenches**. Tests: `tests/test_testbench.py`. The simulation check still runs its own generated decks for scoring. |
| 6 | BOM/datasheet assistant | DONE (local part) | `toolkit.bom_assistant` + `/api/jobs/{id}/bom-assistant` + Dashboard **BOM assistant**: local BOM/schematic/PCB consistency checks, missing MPN flags, compare supplied datasheet metadata (pin count, footprint/package, revision/page). No PDF extraction or network lookup (separate item by design). |
| 7 | 3D viewer | DONE | Pure-canvas interactive 3D bounding-box viewer in Dashboard **3D viewer** using `/api/jobs/{id}/models3d`; no external library added. Exact STEP/WRL mesh rendering is left for Claude. |

### 3. Dashboard improvements

- Added views: **Net explorer**, **BOM assistant**, **3D viewer**.
- Specialist cards now render SVG waveform charts for power-on sequence, reset RC, I2C rise time and thermal transient, and mark `SIMULATED` vs `ANALYTICALLY_ESTIMATED`.
- Profile manager shows per-profile source, date and source notes.
- Accessibility labels/roles and reduced-motion styling extended to new views.

### 4. Checks run

- `PYTHONPATH=. .venv/bin/pytest -q`: **143 passed, 2 skipped, 1 warning** (skips = `tests/test_real_tools.py` real KiCad/ngspice tests).
- `cd frontend && npm run build`: **PASS** (tsc + vite).
- Browser check (DemoBoard Deep job, real browser via preview):
  - Net explorer GND: SVG rendered, 6 pads, 122.17 mm track, 5 vias, 1 zone.
  - BOM assistant: 11 lines rendered, metadata POST compared successfully.
  - 3D viewer: canvas rendered (non-empty pixels), keyboard rotation worked; screenshot reviewed.
  - Specialist power-on chart rendered with two rails; thermal chart rendered; screenshot reviewed.
  - Accessibility audit over all 22 views: no unnamed visible buttons, no unlabeled visible fields, no unnamed canvas; active nav has `aria-current`; reduced-motion disables animations; keyboard Tab shows 2 px focus outline.
  - Mobile 390 px: no horizontal overflow on new views.
- Real tool tests: **BLOCKED / not run**. `bash scripts/setup_sandbox_tools.sh` failed in this container (non-root: apt lists and `/opt` permission denied; no `ngspice` or `kicad-cli` binary present). The 2 real-tool tests therefore stayed skipped.

## What Claude still needs to do

Priority ordered:

1. **P1.5 SPICE builder — DONE** (`engine/testbench.py`, `/api/jobs/{id}/testbenches`, `tests/test_testbench.py`). Still open in that area: ngspice-backed Monte Carlo per sample and deeper models.
2. **Real-tool verification** — run `bash scripts/setup_sandbox_tools.sh` as root, then `PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9 pytest -q` (expect 145 passed, 0 skipped) and a DemoBoard Deep verify. Confirm ngspice-backed simulation states (`SIMULATED`) for power-on, reset RC, I2C rise time and the existing RC low-pass. CI real-tools and Docker jobs were not run here.
3. **ngspice-backed Monte Carlo / worst-case** — optionally run ngspice per corner/sample with a cap and timeout; keep analytical fallback and honest labels. This is performance-sensitive.
4. **Deeper simulation models** — multi-node thermal coupling, actual differential-pair field solver or IBIS-like models, return-path/reference-plane solver, SPI/UART timing checks with declared bus capacitance/rise times, boot-strap polarity states. Keep physical claims out unless validated.
5. **3D mesh parsing/rendering** — parse actual STEP/WRL model bounding boxes/meshes (or stream them to the viewer) instead of display-estimated heights; keep the current viewer as fallback. This needs a bundle-size decision.
6. **Firmware build/run integration** — compile/run a supplied firmware project in an isolated sandbox if desired; current feature is metadata-only by design.
7. **F43 signal animation playback** — animate pulses along the path in the dashboard; current backend path is illustrative only.
8. **PDF datasheet extraction** — local PDF text/table extraction for the BOM assistant under the security rules (no uploads to network); current assistant takes user-supplied metadata.
9. **Hosted/multi-user features** — out of scope for local-first: per-user auth, hosted multi-tenant mode, malware scanning, supplier pricing/lifecycle APIs.
10. **Old open PRs #23–#29** — their changes are already in `main` via #30; close them if no longer needed. PRs #8–#22 were not touched.

## Known limits kept on purpose

- Missing tool/data stays `BLOCKED` / `NOT_TESTED` / `LIMITED`; no fake `PASS`.
- Every analytical result carries `analytically_estimated`; ngspice-run results carry `simulated`.
- Uploaded files are never edited in place; repairs still need preview, approval, regression and undo.
