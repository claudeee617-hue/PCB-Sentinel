# Verification and acceptance

## Evidence rules

- Report only what was actually run or observed.
- A skipped test is not a pass. A missing tool is `BLOCKED` or `NOT CHECKED`, with the
  exact reason.
- Analytical results stay labeled `analytically_estimated`; only real tool output is
  `simulated`/native.
- UI changes need a build and a real-browser check; unit tests alone do not verify
  layout or interactions.
- CI jobs with `continue-on-error` can leave the overall workflow green while a job
  fails. Always inspect individual job conclusions.

## Local checks

### Python suite

```bash
PYTHONPATH=. .venv/bin/pytest -q
```

On the base `main` branch this gives `102 passed, 2 skipped` without external tools.
Feature branches add tests; real-tool tests in `tests/test_real_tools.py` skip
only when the required `sch erc` and `pcb drc` CLI commands or ngspice are absent.
KiCad version numbers alone do not decide whether a native command test is skipped.
With the required tools configured, the tests must run and pass instead of skipping.

Focused real-tool checks:

```bash
# point at real binaries if not on PATH
export PCB_SENTINEL_NGSPICE=/path/to/ngspice
export PCB_SENTINEL_KICAD_CLI=/path/to/kicad-cli-9
PYTHONPATH=. .venv/bin/pytest -q tests/test_real_tools.py
```

### Frontend

```bash
cd frontend
npm run build
```

For UI changes, start the app and check the actual browser (desktop and mobile), with
no console/page errors, no horizontal overflow, and visible expected controls/text.
Playwright E2E tests live in `frontend/e2e/` and run in CI (`npx playwright test`).

### CLI and API smoke

```bash
.venv/bin/pcb-sentinel doctor
.venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/ci --bundle
# DemoBoard gate is HOLD -> exit code 2 is expected; report.html and result_bundle.zip must exist
```

## CI matrix (`.github/workflows/ci.yml`)

| Job | Purpose |
| --- | --- |
| `pytest (no external tools)` | Hermetic tests with external tools hidden; verifies BLOCKED paths |
| `dashboard build` | `npm ci` + `npm run build` (TypeScript + Vite) |
| `real KiCad 9 + ngspice tests` | Installs real tools, checks `doctor`, runs full pytest, verifies DemoBoard (expects exit 2 = HOLD and artifacts) |
| `docker build + smoke test` | Builds image, starts container, checks `/api/health`, dashboard HTML and `/api/toolchain` with `ngspice.available == true` |
| `Playwright browser smoke (optional)` | `continue-on-error: true`; runs browser/API E2E tests. Check its own conclusion, not only the workflow badge |

Workflow files cannot be modified with the current token scope (missing `workflow`
scope). Branches therefore use the existing workflow on push.

## Feature-branch acceptance evidence

Each branch is separate from `origin/main` and is not merged by the agent:

| Branch | Local checks | CI (all jobs except noted) |
| --- | --- | --- |
| `fix/kicad-tool-detection` | Full pytest `107 passed, 2 skipped`; real KiCad 9.0.3 test `2 passed, 1 skipped` (ngspice absent); local real KiCad ERC 61 / DRC 22 violations, 2 unconnected | Run `50643647307`: all 5 jobs success |
| `p1/dfm-profile-provenance` | Full pytest `108 passed, 2 skipped` | Run `50644949257`: all 5 jobs success |
| `p1/datasheet-pdf-extraction` | Full pytest `108 passed, 2 skipped`; `npm run build`; Playwright mobile real app upload/verify, no overflow/errors | Run `50648064085`: all 5 jobs success |
| `p2/specialist-adapters` | Full pytest `111 passed, 2 skipped`; adapter e2e expectation updated | Initial run `50649588204` had Playwright job failure (stale expected `thermal=planned`); fixed in `15192a3`; rerun `50651840440` on branch `p2/specialist-adapters` passed all 5 jobs |
| `p2/ngspice-waveforms` | Full pytest `118 passed, 1 skipped` with extracted ngspice 42 (KiCad absent locally); all 5 topologies real-tested; real DemoBoard API run: 2 simulated circuits, 0 failures; browser Simulation view checked with real ngspice waveform, no errors/overflow | Run `50651308409`: all 5 jobs success |

Local environment limitations: Docker daemon and root/sudo are not available in the
sandbox, so local Docker build was not run (CI docker job covers it). KiCad 9 was tested
using extracted `.deb` files and an unprivileged namespace wrapper; ngspice 42 was
tested with an extracted binary. Full real-tool CI logs are the authoritative evidence
for KiCad + ngspice together.

## PR handling

PRs are opened separately per branch when API permissions allow; if PR creation is
forbidden by the token, use the GitHub compare URL for the branch against `main`,
provide the branch commits/checks, and do not merge. Never push to `main`.

## Manual verification checklist

- [ ] Gate and evidence labels match findings; no `PASS` for skipped checks.
- [ ] Report files include hashes, tool versions, scope and limitations.
- [ ] BLOCKED findings show the concrete missing tool/input and reason.
- [ ] ngspice failures/convergence errors are visible and do not claim simulated.
- [ ] Repairs apply only to working copy and undo works.
- [ ] UI uses escaped text, mobile layout has no horizontal page overflow, wide tables
      scroll inside their container.
- [ ] No secrets in repo, logs, reports, bundles or chat.
