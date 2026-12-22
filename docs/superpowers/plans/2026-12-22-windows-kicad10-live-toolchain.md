# Windows KiCad 10 + live toolchain Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make KiCad 10 and ngspice discoverable and genuinely self-testable from the existing Windows local PCB Sentinel dashboard.

**Architecture:** Add Windows-specific executable discovery to the backend, a rate-limited API self-test for KiCad CLI command availability and a generated ngspice RC run, and an independent Vite module that displays live status. A PowerShell helper discovers KiCad 10, installs and hash-verifies ngspice 47 in the current user's profile when needed, sets per-user overrides, and runs doctor.

**Tech Stack:** Python 3.11+, FastAPI, pytest, vanilla TypeScript, Vite, Playwright, PowerShell 5.1+, ngspice 47.

**Spec:** `docs/superpowers/specs/2026-12-22-windows-kicad10-live-toolchain-design.md`

## Global Constraints

- Local-first; no cloud upload or telemetry.
- Windows setup must not silently install the large KiCad vendor installer.
- Explicit `PCB_SENTINEL_KICAD_CLI` and `PCB_SENTINEL_NGSPICE` overrides take precedence over auto-discovery.
- Native ERC/DRC requires KiCad 8+.
- Missing tools = BLOCKED; self-test must never claim that a real uploaded design passed.
- Uploaded SPICE content is untrusted; self-test uses only a generated fixed RC deck.
- No shell interpolation for executable runs; use subprocess argument arrays and timeouts.
- Keep the current vanilla TypeScript + Vite stack and existing API security middleware.
- Do not edit uploaded source files or merge PRs.

## Review Focus

- Explicit override points to a missing or broken file — remain BLOCKED and do not silently fall back.
- KiCad 7 is installed — version may be detectable, but native ERC/DRC smoke state must be BLOCKED.
- Windows has both KiCad 9 and 10 — discovery must prefer 10.0.
- ngspice is absent or returns a convergence/version error — show BLOCKED and preserve the real reason.
- Self-test receives malformed or unused request data — it must execute no uploaded content and stay within time/rate limits.

---

### Task 1: Windows executable discovery

**Files:**
- Modify: `pcb_sentinel/tools.py`
- Modify: `tests/test_tool_detection.py`

**Interfaces:**
- Produces `windows_tool_candidates(tool_name, environ=None) -> list[str]` and a private default resolver used by `detect_toolchain()`.
- Preserves `detect_toolchain() -> dict` and the existing ToolInfo schema.

- [x] Add tests for the Windows install candidates, KiCad 10 preference, ngspice standard paths, explicit override precedence, and old/missing tools.
- [x] Run the focused test file and confirm the new behavior fails before implementation.
- [x] Implement only the smallest path-discovery additions.
- [x] Run focused and full pytest suites; no-tool and real-tool CI suites passed.

### Task 2: Safe backend self-test

**Files:**
- Modify: `pcb_sentinel/tools.py`
- Modify: `pcb_sentinel/api/main.py`
- Create: `tests/test_toolchain_selftest.py`

**Interfaces:**
- Produces `run_toolchain_self_test() -> dict`.
- Adds `POST /api/toolchain/self-test`; the endpoint reuses existing middleware and has a 20/hour rate limit.
- KiCad result names are `schematic_erc_cli` and `pcb_drc_cli`; they represent CLI smoke tests only.
- ngspice result reports the generated RC testbench, waveform point count, version, and failure reason.

- [x] Write endpoint/helper tests for all-tools-missing, successful fake command/simulation paths, and KiCad 7 gating.
- [x] Run the focused tests and confirm they fail for the missing helper/route.
- [x] Implement bounded, shell-free CLI checks and a fixed generated ngspice transient.
- [x] Run focused and full pytest suites; no-tool and real-tool CI suites passed.

### Task 3: Dashboard live panel

**Files:**
- Modify: `frontend/index.html`
- Create: `frontend/src/toolchain-live.ts`
- Create: `frontend/src/toolchain-live.css`
- Create: `frontend/e2e/toolchain-live.spec.ts`

**Interfaces:**
- Uses existing `apiGet`, `apiPost`, and `esc` exports from `frontend/src/api.ts`.
- Renders a keyboard-accessible, collapsible live toolchain panel with refresh and self-test buttons.
- Polls `GET /api/toolchain` every 20 seconds and refreshes when the tab becomes visible.
- Displays tool path/version, state, last checked time, CLI smoke results, and honest caveats.

- [x] Add an E2E test for panel open, refresh, and self-test results.
- [x] Run the frontend build and browser test; new selectors absent before implementation; new Toolchain E2E test passed.
- [x] Add the independent entry module and responsive styling.
- [x] Run `npm run build` and the Toolchain E2E test; full legacy Playwright suite had 3 unrelated 30-second timeout failures.

### Task 4: Windows setup helper and documentation

**Files:**
- Create: `scripts/setup_windows_toolchain.ps1`
- Modify: `docs/INSTALL.md`
- Modify: `README.md`

**Behavior:**
- Locate KiCad 10 CLI from standard Windows installation directories or PATH.
- If KiCad is missing, open the official KiCad Windows download page and stop with explicit instructions; never silently install a roughly 1 GB vendor installer.
- Locate bundled/system ngspice first; otherwise download ngspice 47 Windows 64-bit archive, verify SHA-256 `59225971bd68cdd1199443649aa4615a9e6d684933f205ab49006a3942518f5a`, extract under the current user's LocalAppData, and set `PCB_SENTINEL_NGSPICE`.
- Persist `PCB_SENTINEL_KICAD_CLI` and `PCB_SENTINEL_NGSPICE` as user environment variables; run `.venv\\Scripts\\pcb-sentinel.exe doctor` if present.

- [x] Add a script content/static test for official source URL, checksum, user-scoped environment writes, and no arbitrary execution.
- [x] Implement the PowerShell helper; Windows runner parsed its syntax.
- [x] Document install/run/restart steps and limitations.
- [x] Run script/static, Python, frontend build, Windows PowerShell parse/path tests and Linux root/chroot native-tool validation.

### Task 5: Final verification and handoff

**Files:**
- No product-code changes unless a test identifies a defect.

- [x] Run full Python suites: no-tools 202 passed/7 skipped; real-tools 209 passed.
- [x] Frontend production build passed; Toolchain E2E passed. Full legacy suite: 13 passed, 3 unrelated timeouts.
- [x] Inspect GitHub Actions after pushing: dedicated Windows + Linux native-tool validation passed.
- [x] Review implementation files against the design and acceptance criteria.
- [ ] Open a PR targeting `main`; do not merge it.
- [ ] Record the branch, PR, checks, limitations, and required Windows-side action in the existing Notion project page.

## Acceptance criteria

- Windows standard KiCad 10.0 path is discovered without requiring PATH edits.
- The standalone ngspice 47 binary is discovered from the install helper's location.
- Tool failures and unsupported KiCad versions remain BLOCKED with their real reason.
- The dashboard refreshes status from the local API and can execute the self-test.
- An actual ngspice waveform is required for ngspice smoke PASS.
- KiCad smoke PASS means the CLI accepts its native ERC/DRC command entry points; project ERC/DRC results remain a separate verification job.
- All available automated checks pass, a PR is opened, and nothing is merged.


## Verification record — 22 December 2026

- Branch: `feat/windows-kicad10-live-toolchain`; base `main`; verified head: `75b09c9de7ba8d180ad32947f29850949394cf57`.
- Dedicated [Native and Windows Toolchain Validation](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51069087604) completed successfully:
  - Windows PowerShell parser: `PowerShell syntax OK`.
  - Windows path/setup tests: `3 passed in 0.32s`.
  - Linux root/chroot Doctor: KiCad CLI 9.0.3 and ngspice 42 detected, no BLOCKED status.
  - Linux real-tool pytest: `209 passed, 1 warning in 6.84s`.
  - DemoBoard Deep generated HTML report and result ZIP; gate correctly HOLD; 61 native ERC and 24 native DRC violations; two passive circuits simulated with ngspice.
- Main CI [run 51068585261](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51068585261) completed successfully overall:
  - No-tool pytest: `202 passed, 7 skipped, 1 warning`.
  - Frontend production build: Vite 8.4.4; `✓ built in 160ms`.
  - Docker smoke test passed.
  - Optional full Playwright suite: `13 passed, 3 failed`; the failures were 30-second timeouts in two existing Ask Sentinel tests and one existing mobile test. The new `toolchain-live.spec.ts` test passed.
- Not run: the PowerShell installer was not executed against a real Windows KiCad 10 installation; ngspice 47 archive download/extraction was not performed on the user's PC; the user's forthcoming ZIP has not yet been supplied or verified; no physical board/fabrication/bench test.
- Windows CI verifies PowerShell syntax and path candidate resolution. Linux native-tool CI uses KiCad 9.0.3/ngspice 42; KiCad 10.0.9/ngspice 47 still need the user-side install and runtime smoke test.
