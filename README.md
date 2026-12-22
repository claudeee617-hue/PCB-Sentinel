# PCB Sentinel

![PCB Sentinel dashboard](screenshots/v13_results.png)

Software-first PCB verification, simulation, diagnostics and constrained auto-repair for KiCad projects.
Version **1.4.0**.

> Inspect the design deeply, validate what can be validated in software, explain what remains uncertain, and never hide an untested condition.

**New here? Read [`AGENTS.md`](AGENTS.md) first.** It tells any AI agent (or new chat) exactly what to run in a fresh sandbox.

Documentation: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/API.md`](docs/API.md), [`docs/SECURITY.md`](docs/SECURITY.md), [`docs/INSTALL.md`](docs/INSTALL.md), [`docs/VERIFICATION.md`](docs/VERIFICATION.md), and the [`docs/` index](docs/README.md).

## What is new in 1.3

- **Dashboard "Aurora" redesign** (`frontend/`): branded PCB-trace boot loader, animated counters and coverage bars, KPI cards (checks run, errors, warnings, not verified, clean, gate), live-run scanner rings, animated toasts, slide-in nav icons, blueprint-grid PCB viewer with pulsing sonar markers and glowing highlighted nets, gradient waveform chart with glow, responsive layout, `prefers-reduced-motion` support. Built with the same vanilla TypeScript + Vite stack (no new runtime dependencies).
- **Silkscreen text analysis**: reference / value / user / board text is parsed (`(property ...)`, `(fp_text ...)`, `(gr_text ...)`) and checked for width and overlap with pads. Glyph strokes are approximated by per-character boxes (marked `confidence: medium`).
- **Mask checks upgraded**: per-pad `solder_mask_margin` overrides, non-tented via openings (`(tenting none)` / `(tenting front)` etc.; vias without the token are tented), touching (0 mm web) vs overlapping openings, and a new `mask_bridge` check for mask openings over other-net **tracks and filled zones** on the same side.
- **Tier B and Tier C repairs** (approval + diff + regression revalidation + undo):
  - Tier B: `fix_silk_width` (line or text stroke), `fix_via_size` (annular ring / net-class diameter), `remove_dangling_track`, `fix_mask_margin` (adds `(solder_mask_margin 0)` to both pads), plus Tier A as before.
  - Tier C: `assign_pad_net` rewrites a pad's `(net ...)` to the schematic net. On DemoBoard this Tier C action is **rejected by regression** because the pad has no GND copper yet — the gate catches it instead of opening GND.
  - `refill_zones` is now an honest manual step: `kicad-cli` has no zone-fill command.
- **KiCad staging**: every `kicad-cli` call (ERC, DRC, Gerber/drill export repair) now runs through `pcb_sentinel.tools.staged_kicad()`. It copies the project to an absolute scratch dir under the system temp dir and passes absolute input/output paths — required by the `kicad-cli-9` chroot wrapper, which cannot see `/workspace`. Override the scratch base with `PCB_SENTINEL_KICAD_STAGE_DIR`. `PCB_SENTINEL_KICAD_CLI` / `PCB_SENTINEL_NGSPICE` now accept bare command names or paths.
- **Tool setup script + agent instructions**: `scripts/setup_sandbox_tools.sh`, `AGENTS.md`, `CLAUDE.md`.

## Install

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
(cd frontend && npm ci && npm run build)
```

External tools (optional, detected at runtime, never faked):

```bash
bash scripts/setup_sandbox_tools.sh        # installs ngspice + isolated KiCad 9.0.3 (/usr/local/bin/kicad-cli-9)
export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9   # needed for native commands supported by that CLI
```

`kicad-cli-9` uses chroot. As root it chroots directly; as a normal user it uses an unprivileged user+mount namespace (`unshare -Urm`). If the wrapper cannot run, `doctor` reports `state: BLOCKED`, `available: false`, and the real error; a missing or broken tool is never reported as available.

- Some older KiCad builds (for example KiCad 7.0.11) do not expose `pcb drc` / `sch erc`. PCB Sentinel probes each command and marks only missing native capabilities `BLOCKED`; version number alone never blocks the CLI or internal checks.
- ngspice simulates all extracted passive circuits (RC low/high-pass, RL low-pass, LC low-pass, DC divider) with generated decks; simulation failures and convergence errors are reported as `BLOCKED` with an analytical fallback and error details in the UI.


- ngspice simulates extracted RC low-pass circuits; other passive circuits stay analytical estimates on this base branch (see feature branches for wider ngspice coverage).

### Windows toolchain (local Python runtime)

On Windows, any installed KiCad release with a working kicad-cli is eligible for discovery; PCB Sentinel does not block users by major/minor version. The setup helper searches standard and registry-registered custom paths, selects the newest detected CLI, and the Toolchain self-test probes ERC and DRC commands independently. Commands/features missing from a particular build are marked BLOCKED without disabling the rest of the product. A working bundled/system ngspice version is accepted; verified ngspice 47 is installed only when none is found. A daily GitHub Actions release watcher checks KiCad's official stable download version and release announcements, then opens an issue when they change. See [Windows install details](docs/INSTALL.md).

## Dashboard

**Dashboard link (local):** [http://127.0.0.1:8000](http://127.0.0.1:8000) after you run `pcb-sentinel serve` (step 3 below). This is a local-first app, so there is no hosted public dashboard; the page runs on your own computer. The dev server is [http://localhost:3000](http://localhost:3000).

[![PCB Sentinel dashboard](screenshots/v13_results.png)](screenshots/v13_results.png)

Open the dashboard in 3 steps:

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
(cd frontend && npm ci && npm run build)
.venv/bin/pcb-sentinel serve --port 8000
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000), import `samples/DemoBoard.zip`, pick a profile and click **Run verification**. Source: [`frontend/`](frontend/) (vanilla TypeScript + Vite), API + static serving: [`pcb_sentinel/api/main.py`](pcb_sentinel/api/main.py).

## Dashboard

**Dashboard link (local):** [http://127.0.0.1:8000](http://127.0.0.1:8000) after you run `pcb-sentinel serve` (step 3 below). This is a local-first app, so there is no hosted public dashboard; the page runs on your own computer. The dev server is [http://localhost:3000](http://localhost:3000).

[![PCB Sentinel dashboard](screenshots/v13_results.png)](screenshots/v13_results.png)

Open the dashboard in 3 steps:

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
(cd frontend && npm ci && npm run build)
.venv/bin/pcb-sentinel serve --port 8000
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000), import `samples/DemoBoard.zip`, pick a profile and click **Run verification**. Source: [`frontend/`](frontend/) (vanilla TypeScript + Vite), API + static serving: [`pcb_sentinel/api/main.py`](pcb_sentinel/api/main.py).

## Run

```bash
.venv/bin/pcb-sentinel doctor
.venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/demo --bundle
.venv/bin/pcb-sentinel serve --port 8000                    # API + built dashboard, 127.0.0.1 only
cd frontend && npm run dev                                  # dev server on :3000, /api proxy to :8000
```

CLI exit codes: `0` completed, `2` gate HOLD, `3` error/rejected archive. Data dir defaults to `./data` (`PCB_SENTINEL_DATA`).

Profiles: Quick, Standard, Deep, High-Speed, Manufacturing, Custom. Manufacturer profiles: `generic-2layer`, `generic-4layer`, `jlcpcb-2layer`, `jlcpcb-4layer`, `pcbway-2layer`, `pcbway-4layer`. Each named profile has source URLs, a verification date and per-limit published/estimate provenance; see [`docs/manufacturer_profiles.md`](docs/manufacturer_profiles.md).
Run options: `net_currents`, `copper_thickness_mm`, `stackup`, `target_impedance_ohm`, `high_speed_nets`, `diff_pairs`, `diff_pair_skew_tolerance_mm`, `supply_voltage_v`, `step_voltage_v`, `decoupling_radius_mm`, `mask_margin_mm`, `silk_pad_margin_mm`, `checks`.

## Docker

### Network safety

The API has no user accounts, and anything that reaches it can upload archives and start CPU-heavy jobs, so it is local-only by default.

- `serve` listens on `127.0.0.1`. A non-loopback `--host` is **refused** unless `PCB_SENTINEL_API_TOKEN` (16+ characters) is set; every `/api` call except `/api/health` then needs `Authorization: Bearer <token>` (the dashboard asks for it once per browser session).
- Without a token, the `Host` header must be `localhost`, `127.0.0.1` or `::1` (blocks DNS rebinding; add names with `PCB_SENTINEL_ALLOWED_HOSTS`) and POST requests from another origin are refused (blocks cross-site requests).
- Caps: `PCB_SENTINEL_MAX_IMPORTS_PER_HOUR` (60), `PCB_SENTINEL_MAX_JOBS_PER_HOUR` (120), `PCB_SENTINEL_MAX_DATA_MB` (10240), job options up to 64 KB.
- The Docker image sets `PCB_SENTINEL_ALLOW_INSECURE_BIND=1` because it must listen on `0.0.0.0` inside the container; publish it as `-p 127.0.0.1:8000:8000`, or add `-e PCB_SENTINEL_API_TOKEN=...` before exposing it further.

The `Dockerfile` builds the dashboard in a Node stage, then installs `ngspice` + the Python package and runs `pcb-sentinel serve` on port 8000 as a non-root user. Project data lives in the `/data` volume. Native KiCad ERC/DRC stays `BLOCKED` in the image (no `kicad-cli` 9); internal checks, ngspice simulation, repairs and reports work.

```bash
docker build -t pcb-sentinel:1.4 .
docker run --rm -p 8000:8000 -v pcb_sentinel_data:/data pcb-sentinel:1.4
# open http://127.0.0.1:8000  -  health: curl http://127.0.0.1:8000/api/health
```

## CI

`.github/workflows/ci.yml` runs on push / pull request / manual dispatch:

| Job | What it does |
| --- | --- |
| `tests` | `pip install -e ".[dev]"`, `pytest -q` without external tools (expect 143 passed, 2 skipped) |
| `frontend` | Node 22, `npm ci`, `npm run build`; uploads `frontend/dist` |
| `real-tools` | `sudo bash scripts/setup_sandbox_tools.sh`, `pcb-sentinel doctor`, `pytest -q` with real KiCad 9.0.3 + ngspice (expect 145 passed, 0 skipped), then `verify DemoBoard` (exit code 2 = HOLD, report + bundle exist) |
| `docker` | `docker build`, run container, check `/api/health`, `/api/toolchain` (`ngspice.available == true`) and the dashboard HTML |

Local check that cannot run in this chat: there is no Docker daemon here, so the image build and the workflow itself were not executed; `pytest` (143 passed, 2 skipped without real tools; the 2 real-tool tests need KiCad 9 + ngspice) and `npm ci && npm run build` were run directly.

## Source layout

| Path | Contents |
| --- | --- |
| `pcb_sentinel/parsers/` | KiCad schematic/PCB, Gerber, Excellon, BOM, placement, 3D models, `.kicad_pro`, SPICE netlist extraction |
| `pcb_sentinel/engine/checks/` | 31 checks: schematic, PCB (native DRC, route graph), cross-artifact, DFM (silk/mask), analysis, simulation |
| `pcb_sentinel/engine/` | Orchestrator, profiles, repair planner/applier, reports, result bundle, congestion, panel, eco, insights, toolkit, specialists, release |
| `frontend/src/` | `main.ts`, `style.css`, `boardView.ts`, `charts.ts`, `p2.ts`, `heatmap.ts`, `panel.ts`, `insights.ts`, `toolkit.ts`, `specialists.ts` |
| `pcb_sentinel/api/main.py` | FastAPI API + static dashboard, SSE live run |
| `pcb_sentinel/cli.py`, `tools.py`, `intake.py`, `ir.py`, `models.py` | CLI, tool discovery/staging, safe ZIP intake, IR |
| `frontend/` | Vanilla TypeScript + Vite dashboard (`src/`, `index.html`) |
| `tests/` | pytest suite; real-tool tests skip only when the required native CLI commands or ngspice are unavailable |
| `samples/` | `DemoBoard.zip` (intentional defects) and `make_sample.py` generator |
| `screenshots/` | Dashboard screenshots (`v13_*.png`) |

The complete runnable package (source, tests, built dashboard, sample, screenshots) is distributed as `PCB_Sentinel_v1_4.zip`. This repository carries the documentation, build/CI configuration and release notes.

## P2 specialist adapters

Three opt-in analytical adapters are registered as checks: `thermal` (component power,
copper-area thermal estimate, junction temperature), `sipi` (impedance, return path,
decoupling, IR drop) and `rf` (Z0, electrical length, first-order matching overview). They
are estimates only (`analytically_estimated`); there is no EM or field solver, and EMC
compliance remains intentionally unsupported. See [`docs/specialist_adapters.md`](docs/specialist_adapters.md).

## Checks (34 registered)

Schematic (native ERC, static, hierarchy, labels, power, no-connect, net classes), PCB (native DRC, outline, parse, connectivity opens/unrouted/orphans/dangling, track width, clearance, copper-to-edge, annular ring, hole spacing, courtyard overlap, via checks, zone fill/islands), cross-artifact (schematic/PCB parity, Gerber completeness, Gerber vs PCB, drill vs PCB, BOM, BOM vs PCB, placement vs PCB, 3D models), DFM (silk width, silk over pads/holes incl. text, mask sliver between pad/via openings, mask openings over other-net copper), analysis (decoupling, voltage-drop estimate, high-speed skew/impedance/return path/via stub), simulation (SPICE + analytical estimates).

## Repairs

| Tier | Kind | What it edits | Auto-applied? |
| --- | --- | --- | --- |
| A | `fix_track_width`, `remove_orphan_track`, `fix_bom_qty`, `kicad_export` | track width, single orphan segment, BOM qty cell, Gerber/drill regeneration | Yes, after approval |
| B | `fix_silk_width`, `fix_via_size`, `remove_dangling_track`, `fix_mask_margin` | silk stroke width/thickness, via `(size ...)`, dangling segment block, `(solder_mask_margin 0)` on pads | Yes, after approval |
| C | `assign_pad_net` | pad `(net id "name")` to match the schematic | Yes, after approval; high risk |
| manual | routing, placement moves, zone refill, diff-pair tuning, stackup changes | — | No (guidance only) |

Every transaction works on a new copy (`data/projects/<pid>/work/<txn>`), shows a unified diff, re-runs all selected checks, rejects new errors and PASS→FAIL changes, and can be undone. The uploaded source is never modified.

## Secure datasheet PDF extraction

The **Datasheet PDF** dashboard view extracts candidate values from an uploaded datasheet locally. It checks the `.pdf` extension, `application/pdf` MIME type, `%PDF-` signature, size and page limits; rejects encrypted files and active/embedded content; runs passive `pypdf` text extraction only; discards the raw PDF; and stores only extraction JSON. Results include MPN/BOM matching, electrical and absolute-maximum ratings, pinout and package candidates, source page numbers, confidence levels, warnings for missing data, and a manual verification action. No external or AI service is used. See [`docs/datasheet_extraction.md`](docs/datasheet_extraction.md).

## What is new in 1.4

- Packaging release: `Dockerfile` (ngspice + dashboard + `pcb-sentinel serve` on :8000), `.github/workflows/ci.yml` (tests, frontend, real-tools, docker), and housekeeping (unused imports/variables removed, Vite 8). No verification logic changed.

## What is verified in this environment (v1.4)

- `pytest`: **143 passed, 2 skipped** without external tools. With KiCad 9 + ngspice installed (root sandbox, `bash scripts/setup_sandbox_tools.sh`, `PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9`), the two real-tool tests in `tests/test_real_tools.py` run instead of skipping (expected 145 passed, 0 skipped). The real-tool run could not be done in this non-root container (setup failed with permission errors), so the 2 tests remain skipped here. New tests in `tests/test_v13_features.py` use a strict fake `kicad-cli-9` that rejects relative paths and anything outside `/tmp`, `/home`, `/mnt` (simulating the chroot wrapper), plus synthetic boards for silk text, per-pad mask margins, via tenting, mask bridging and Tier B/C edits.
- `frontend`: `npm run build` (tsc + vite) passes. Browser check with DemoBoard Deep job on the dev server: all views rendered without console/page errors or horizontal overflow at 390 px; checked interactions include Net explorer (GND geometry), BOM assistant metadata compare, interactive 3D viewer (canvas rendered, keyboard rotate), specialist power-on/thermal simulation charts, manufacturer profile add/delete and review notes. Accessibility audit: no unnamed visible buttons, no unlabeled inputs/selects/textareas, `aria-current` on active nav, reduced-motion turns off animations, and keyboard focus shows a 2 px outline. Screenshots: `browser-check/v3-*.png` (not committed).
- Browser check (real app, served by FastAPI through `vite preview`): boot loader shows and fades, DemoBoard import → Deep run → results (30 checks, 13 FAIL, 15 WARNING, 3 BLOCKED, 2 INCONCLUSIVE, gate HOLD), finding detail, PCB viewer with markers, simulation waveform, repair apply (toast + transaction + undo button), no page errors. Screenshots: `screenshots/v13_*.png`.
- CLI: `verify samples/DemoBoard.zip --profile Deep --bundle` → 30 checks, gate HOLD, exit code 2.
- **Real tools re-run (v1.3/v1.4)**: KiCad 9.0.3 `doctor` OK; `verify DemoBoard --profile Deep` gave 61 native ERC + 24 native DRC findings, ngspice 42 simulated both DemoBoard passive circuits (RC low-pass and divider), gate HOLD. Deep runs 30 of the 31 registered checks: `highspeed` belongs to the High-Speed profile only.
- Housekeeping: unused imports/variables removed, `npm audit` clean (vite 8). The dashboard was smoke-tested over HTTP (served page + assets return 200); the vite 8 build was not re-checked visually in a browser, so the `screenshots/v13_*.png` predate it.

## Known limitations

- `mask_bridge` covers mask openings vs same-side tracks and filled zone polygons; it does not model pads of the same side beyond the opening-vs-opening web in `mask_sliver`, per-pad mask expansion for vias, or KiCad's full `solder_mask_bridge` rule set. Pad shapes are circle/bounding-rect approximations.
- Silkscreen text is approximated by per-character boxes (conservative at angles/kerning). Hidden text is skipped. Stroke-font glyph outlines are not parsed.
- Native ERC/DRC run when the installed CLI exposes the corresponding commands; missing commands are individually `BLOCKED`, independent of version number. `kicad-cli-9` only sees `/tmp`, `/home`, `/mnt` (handled by staging).
- Bus entries / complex bus aliases in schematics are not supported (`INCONCLUSIVE`/parity noise possible). Gerber arcs/macros are approximated. 3D collisions use transformed bounding boxes.
- High-speed impedance/return path/via stub are closed-form heuristics; voltage drop is a 1D estimate and needs `net_currents`.
- Tier C only supports pad net assignment; constrained rerouting, differential-pair tuning, placement moves and zone refill are manual guidance.
- Hosted multi-user mode (auth, tenants, malware scanning) and physical tester integrations are out of scope for this local-first build.

## Capability matrix

| Area | Status |
| --- | --- |
| ZIP intake security + manifest + candidates + non-ASCII + nested folders | Implemented, tested |
| KiCad schematic parse + connectivity + internal static checks | Implemented, tested |
| Native ERC/DRC via kicad-cli | Implemented adapter with command capability probes, staged absolute paths and report-schema validation; real run requires a working compatible CLI |
| KiCad PCB parse, route graph, width, clearance, edge, annular, holes, courtyard, vias, zones | Implemented, tested |
| Gerber + drill parsing, completeness, native vs export comparison | Implemented, tested (arcs/macros approximated) |
| BOM/placement/3D reconciliation | Implemented, tested (3D bounding-box) |
| SPICE adapter + analytical estimates | Implemented; real ngspice run needs setup script |
| DFM: silk width, silk over pads/holes (graphics + text), mask web (pads + open vias, per-pad margins), mask openings over other-net copper | Implemented, tested on synthetic boards; real-KiCad comparison was done in v1.2 on silk/mask basics, not re-run in 1.3 |
| Tier A repairs (4 kinds) | Implemented, tested |
| Tier B repairs (4 kinds) + Tier C pad net assignment | Implemented, tested (incl. regression rejection) |
| Tier B/C rerouting, diff-pair tuning, placement moves, zone refill | Manual guidance |
| Reports HTML/JSON/CSV/PDF, hashes, gate, result ZIP round-trip | Implemented, tested |
| Dashboard (import, live SSE, results/repair, PCB viewer, Gerber/drill, BOM, simulation, reports) + 1.3 UI overhaul | Implemented, built, browser-checked |
| CLI verify/doctor/serve | Implemented, tested manually |
| AGENTS.md / CLAUDE.md / setup_sandbox_tools.sh | Added in 1.3 |
| Single shared bearer token, Host/Origin checks, rate and size caps | Implemented, tested |
| Hosted multi-tenant mode, per-user auth, malware scanning, physical tester integrations | Not implemented / out of scope |

## P2 features (v1.4+)

| Feature | Where |
| --- | --- |
| Compare two runs (new / resolved / worsened, coverage, gate transition) | Dashboard **Compare runs**, `GET /api/compare`, `pcb-sentinel compare A.json B.json` |
| Project history, rename, retention cleanup (dry-run first), delete, support bundle, history export | Dashboard **Project history**, `/api/projects/{id}/...`, `/api/maintenance/cleanup` |
| **Ask Sentinel** read-only explainer drawer. Off by default; `PCB_SENTINEL_ASSISTANT=local` (offline, no key, no network, no paid service). Paid/cloud provider mode was removed. Cannot change status, gate or repairs | Dashboard floating button, `/api/assistant/status`, `/api/jobs/{id}/assistant` |
| CI gate: `verify --fail-on hold|review|not-approved|never`, `--baseline report.json --fail-on-regression`, `ci_summary.md`, composite GitHub Action | `docs/CI_INTEGRATION.md`, `.github/actions/pcb-sentinel` |
| Specialist analyses registry (DC drop, impedance, SPICE ready/blocked; thermal, SI/PI/RF planned; EMC not supported) | Simulation view card, `/api/jobs/{id}/adapters` |
| Routing congestion heatmap (F07) - read-only routed-track density grid, hotspots, assumptions | Dashboard **Congestion heatmap**, `GET /api/jobs/{id}/congestion` |
| Panelization planner (F19) - read-only rails, spacing, fiducials, tooling holes and panel fit | Dashboard **Panelization**, `GET /api/jobs/{id}/panelization` |
| ECO draft (F38) - read-only engineering-change list between two runs | Dashboard **Reviews & release**, `GET /api/eco?a=&b=` |
| Insights suite (F16/F26/F27/F29/F49/F50) - manufacturer profile manager, local search, structured design review, documentation generator, transparent benchmark, digital passport | Dashboard **Insights & docs** and **Fab profiles** tab, `/api/manufacturer-profiles`, `/api/jobs/{id}/search\|review\|documentation\|benchmark\|passport` |
| Local toolkit (F06/F09/F10/F17/F18/F20/F21/F22/F23/F30/F31/F32/F35/F36/F37/F39/F40/F41/F42/F43/F45/F46/F48) - routing/trace advisors, unrouted recovery, Gerber/drill comparison, assembly feasibility, component risk, firmware metadata/trace, layer stack, 3D/exploded data, signal preview, local reviews/assignments/audit, lifecycle notes, alternative comparison, quote prep, voice/text command, evidence/release package | Dashboard **Routing advisors**, **Fab tools**, **Stack, 3D & firmware**, **Reviews & release**, `/api/jobs/{id}/...` |
| Simulation upgrades & P1 lab (P1.4/P1.6/P1.7) - power-on rail transient, reset RC transient, I2C rise-time simulation, thermal lumped-RC transient, differential-pair delay/skew estimate (ngspice when installed; labelled analytical fallback otherwise); net explorer; local BOM/datasheet assistant; interactive 3D board viewer; built-in manufacturer profile source/date per limit | Dashboard **Net explorer**, **BOM assistant**, **3D viewer**, **Specialist analyses** charts, `/api/jobs/{id}/net-explorer\|bom-assistant\|power-on-sequence\|protocol-audit\|boot-reset\|thermal-stress`, `/api/manufacturer-profiles` |
| Specialist local analyses (F01-F05/F08/F11-F15/F24/F25/F28/F33/F34/F44/F47) - net classification/criticality, copper resistance, via geometry, return path, differential pairs, safe passive testbench templates, Monte Carlo, worst-case corners, power-on sequence simulation, thermal stress estimates + transient, footprint/datasheet and derating comparison, root-cause suggestions, I2C/SPI/UART and boot/reset review with simulation, power heatmap, regression verification | Dashboard **Specialist analyses**, `/api/jobs/{id}/net-classification\|net-criticality\|copper-resistance\|via-reliability\|return-path\|differential-pairs\|testbench-generator\|monte-carlo\|worst-case\|power-on-sequence\|thermal-stress\|footprint-datasheet\|derating\|root-cause\|protocol-audit\|boot-reset\|power-heatmap\|regression-verification` |

All v2 local features follow the same honesty rules: missing inputs stay `BLOCKED`, `NOT_TESTED` or `LIMITED`; estimates are labelled `analytically_estimated`; they never claim physical measurement, field-solver accuracy, certification or a guaranteed working board. See [`docs/FEATURES_V2.md`](docs/FEATURES_V2.md) for the full F01-F50 capability matrix.

![Compare runs](docs/media/13-compare-runs.png)
![Project history](docs/media/14-project-history.png)
![Ask Sentinel](docs/media/15-ask-sentinel.png)

## Running costs (for the project owner)

PCB Sentinel is local-first: every user runs it on their own machine with their own CPU, disk and network, so other people using it costs the author nothing.

| Thing | Who pays |
| --- | --- |
| Using the app, CLI, reports, compare, history | The user (their own computer). Nothing is sent to the author. |
| Ask Sentinel `local` mode | Free, offline. |
| GitHub repo, releases, Actions on a public repo | Free for public repositories. |
| A public hosted demo | **Costs the host.** Don't expose the Docker image publicly without auth and limits; keep `PCB_SENTINEL_ASSISTANT` unset there. |

## Privacy, licences and notices

- [PRIVACY.md](PRIVACY.md): what is stored, what (if anything) leaves your machine, how to delete it.
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md): dependency licences, external programs (KiCad, ngspice), trademarks and non-affiliation.
- [LICENSE](LICENSE): MIT.


| Ask Sentinel | Free, offline, local only. No paid/cloud provider mode exists. |
| GitHub repo, releases, Actions on a public repo | Free for public repositories. |
| External vendor/lifecycle/pricing data | Not used. Those features work from local files and manual input only; missing data is reported as `BLOCKED`. |
