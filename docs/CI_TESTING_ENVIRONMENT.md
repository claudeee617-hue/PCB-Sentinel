# PCB Sentinel CI testing environment — audit and reproduction guide

Date: 2026-12-22. Scope: how PCB Sentinel was actually tested in CI, what each
environment really proves, and how to repeat it for free.

This page reports only what a log or a local command showed. Where a capability
was not run, it says `BLOCKED` and gives the reason. It does not treat WebKit as
Safari, and it does not treat path discovery as native tool execution.

## 1. Evidence used

| Run | Workflow | Commit | Result |
| --- | --- | --- | --- |
| [51091752730](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51091752730) | `CI` | `f9bb6cc368b5` | success |
| [51091776381](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51091776381) | `Native and Windows Toolchain Validation` | `f9bb6cc368b5` | success |
| [51124130847](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51124130847) | `CI` | `f90758e01189` | success |
| [51124130753](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51124130753) | `Native and Windows Toolchain Validation` | `f90758e01189` | success |

Branch: `feat/windows-kicad10-live-toolchain` (PR #40, kept open).

Later commit `bc8939af` ("test: cover uninstall registry entries with missing
properties") was **red**: `pytest (no external tools)`, `real KiCad 9 + ngspice
tests`, `Native KiCad 9 + ngspice (root chroot)` and `Windows setup script syntax
+ path candidates` all failed ([run
51093569233](https://github.com/claudeee617-hue/PCB-Sentinel/actions/runs/51093569233),
commit checks: <https://github.com/claudeee617-hue/PCB-Sentinel/commit/bc8939af/checks>).

Reason: commit `ddbf240` moved registry reads to the StrictMode-safe
`Get-OptionalRegistryValue` helper, but
`tests/test_windows_setup_script.py` still asserted the old literal
`$installation.InstallLocation`, so the test failed on every OS. Local repro:

```
PYTHONPATH=. ../.venv/bin/python -m pytest -q tests/test_windows_setup_script.py
1 failed, 8 passed
```

Commit `f90758e` fixed the assertion to check the helper and the two names it
passes, which is why the runs linked at the top of this page are green. The full
suite at `f90758e` gives `213 passed, 7 skipped`; at `bc8939a` the same command
gives `1 failed, 212 passed`. Read the commit before blaming the code.

Jobs in run `51124130847` (all on `ubuntu-24.04`): `pytest (no external tools)`,
`dashboard build`, `real KiCad 9 + ngspice tests`, `docker build + smoke test`,
`Playwright browser smoke (optional)`.

Jobs in run `51124130753`: `Native KiCad 9 + ngspice (root chroot)` on
`ubuntu-24.04`, and `Windows setup script syntax + path candidates` on
`windows-2022`.

Facts taken from the downloaded job logs of those two runs:

- `kicad-cli` version `9.0.3`.
- `ngspice-42` on the Linux runner (apt), `ngspice-39` inside the Docker image.
- Native ERC: 61 violations; native DRC: 24 violations on `samples/DemoBoard.zip`
  (the fixture is intentionally defective, so the gate is `HOLD` and exit code 2
  is the expected pass condition).
- `pytest -q` with real tools: `219 passed, 1 skipped`; without external tools:
  `213 passed, 7 skipped`.
- Playwright: `17 passed (31.2s)`.
- Windows PowerShell `5.1.20348.6016: syntax OK`; the Windows job ran a focused
  pytest subset (`18 passed`).
- Docker smoke test: `/api/health` returned `ok`, version `1.4.0`, and
  `/api/toolchain` reported ngspice available.

## 2. Browser testing

### What actually ran

`frontend/playwright.config.ts` on PR #40 has **no `projects` block**. Playwright
then uses its default browser, Chromium. The `e2e` job installs only Chromium:

```yaml
- name: Install Playwright
  working-directory: frontend
  run: npx playwright install --with-deps chromium
```

Log line from run `51124130847`:

```
Downloading Chrome for Testing 161.0.8219.4 (playwright chromium v1260)
17 passed (31.2s)
```

### Browser compatibility matrix (truthful)

| Browser engine | Where it ran | Version | OS | Result |
| --- | --- | --- | --- | --- |
| Chromium (Chrome for Testing) | run `51124130847`, job `Playwright browser smoke (optional)` | 161.0.8219.4 | `ubuntu-24.04` | PASS, 17 tests |
| Firefox | not in PR #40 CI | — | — | BLOCKED (not installed, not run) |
| WebKit (Safari engine) | not in PR #40 CI | — | — | BLOCKED (not installed, not run) |
| Native Safari (`webdriver.Safari`) | only on open PR #39 (`safari-native`, `macos-15`) | — | macOS runner | NOT PROVEN here; that job is green on PR #39, not on `main` |

So: on this branch, **only Chromium was tested**. WebKit and Firefox coverage
exists only in open PR #39, and native Safari only on a macOS runner in that PR.
A pass on WebKit is not a pass on Safari; they share an engine family, not a
release or a platform.

### Cross-browser configuration (taken from PR #39, not on this branch)

```ts
projects: [
  { name: "chromium", use: { browserName: "chromium" } },
  { name: "firefox", use: { browserName: "firefox" } },
  { name: "webkit-safari-engine", use: { browserName: "webkit" } },
],
```

```bash
npx playwright install --with-deps chromium firefox webkit
npx playwright test
```

Verified result on PR #39's own run: `60 passed` across the three projects.
That result belongs to PR #39. Do not copy it onto `main` or onto PR #40.

### Covered user flows

The 17 Chromium tests in `frontend/e2e/` exercise: dashboard load and `/api/health`,
ZIP upload and processing, sidebar navigation and every view, toolchain panel,
Ask Sentinel, command palette, compare/history views, mobile layout without
horizontal overflow, and API interactions.

## 3. KiCad 9

### How it is installed (`scripts/setup_sandbox_tools.sh`, run as root)

Ubuntu 24.04 ships KiCad 7.0.11, which has no `pcb drc` and no `sch erc`. The
script unpacks KiCad 9 packages from the Ubuntu `questing` archive into an
isolated root (`/opt/kc9`) so the system stays clean:

```bash
apt-get update -qq && apt-get install -y -qq --no-install-recommends ngspice

Q=/opt/qapt; R=/opt/kc9
mkdir -p "$Q/state/lists/partial" "$Q/cache/archives/partial" "$R"
echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] http://archive.ubuntu.com/ubuntu questing main universe" > "$Q/sources.list"
APT_CONFIG="$Q/apt.conf" apt-get update -qq
APT_CONFIG="$Q/apt.conf" apt-get install -d -y -qq --no-install-recommends kicad
for d in "$Q"/cache/archives/*.deb; do dpkg -x "$d" "$R"; done
```

Then `/usr/local/bin/kicad-cli-9` is a wrapper:

- as root it bind-mounts `/tmp`, `/home`, `/mnt`, `/proc`, `/dev` into `/opt/kc9`
  and `chroot`s in;
- as a normal user it uses `unshare -Urm` when permitted;
- otherwise it prints `BLOCKED: kicad-cli-9 needs unprivileged user namespaces
  (unshare -Ur) or root for chroot.` and exits 126.

Use absolute paths only. The wrapper can see `/tmp`, `/home`, `/mnt`, `/proc`,
`/dev` and nothing else; the adapter stages projects into an absolute `/tmp` path
(`pcb_sentinel.tools.staged_kicad`).

CI always runs the native job as root, so the chroot branch is the one exercised:

```bash
sudo bash scripts/setup_sandbox_tools.sh
export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
pcb-sentinel doctor
```

### Discovery

`pcb_sentinel/tools.py` looks for `PCB_SENTINEL_KICAD_CLI`, then `kicad-cli` on
`PATH`, then standard and registry-registered installs (Windows). The version
gate accepts any working CLI; KiCad 7 is reported as `BLOCKED` with the reason,
not as a pass.

### ERC, DRC and report validation

`pcb_sentinel/engine/checks/pcb.py` and `schematic.py` run `pcb drc` and
`sch erc` with JSON output, then check the report for the expected arrays and
violation fields. Unknown or malformed formats become `BLOCKED`, never zero
violations and never `PASS`.

Existing test coverage: `tests/test_real_tools.py` (skips when no real CLI),
`tests/test_kicad_report_schema.py` (schema and fail-closed parsing).

Observed in run `51124130753`: `Native KiCad ERC (kicad-cli) - 61 ERC violation(s)`
and `Native KiCad DRC (kicad-cli) - 24 DRC violation(s)` on `DemoBoard.zip`.
The DemoBoard gate is `HOLD` and the job asserts exit code 2.

Worth knowing: in the run without tools, the same checks report
`BLOCKED: kicad-cli exists at /usr/local/bin/kicad-cli-9 but cannot run ...`.
That is the intended fail-closed behaviour, and it is how you can tell a real
run from a skipped one.

## 4. ngspice

- Linux runner: `apt-get install ngspice` gives `ngspice-42`.
- Docker image: `apt-get install ngspice` in `python:3.12-slim-bookworm` gives
  `ngspice-39`.
- Windows helper (`scripts/setup_windows_toolchain.ps1`) downloads a pinned
  ngspice 47 fallback, verifies SHA-256, then extracts it; a bundled or system
  ngspice is used when present.

Execution: the simulation check and the specialist checks write a generated
deck to a temporary directory and run `ngspice -b -o <log> <deck>`, capped by
`spice_timeout_s` (1–120 s). Results are split into `simulated` (real ngspice
output) and `analytically_estimated` (formula fallback). Convergence and
`timestep too small` failures are reported as `BLOCKED` findings, not passes.

Decks are produced by one module, `pcb_sentinel/engine/deck.py`, which enforces
finite positive values and a per-line allow-list; `.control`, `.include` and
`.lib` are never accepted from uploads.

## 5. Docker

`Dockerfile` is a two-stage build:

1. `node:22-bookworm-slim` builds `frontend/dist`.
2. `python:3.12-slim-bookworm` installs `ngspice` and `curl`, does an editable
   install so `pcb_sentinel` can find `/app/frontend/dist`, runs as uid 10001,
   and starts `pcb-sentinel serve --host 0.0.0.0 --port 8000`.

Native KiCad ERC/DRC is `BLOCKED` inside the image on purpose: no `kicad-cli 9`
is installed there. The image comment says so.

CI steps: build, start with `-p 8000:8000`, poll `/api/health`, check the
dashboard HTML contains `PCB Sentinel`, assert `ngspice.available == true`, print
container logs on failure, remove the container.

```bash
docker build -t pcb-sentinel:ci .
docker run -d --name pcb-sentinel -p 127.0.0.1:8000:8000 pcb-sentinel:ci
curl -fsS http://127.0.0.1:8000/api/health
docker logs pcb-sentinel
docker rm -f pcb-sentinel
```

For use beyond this machine, publish on `127.0.0.1` only, or set
`PCB_SENTINEL_API_TOKEN=<16+ chars>`. Never leave
`PCB_SENTINEL_ALLOW_INSECURE_BIND=1` on a reachable host.

## 6. Windows native testing

`native-toolchain-validation.yml` job `windows-script` runs on `windows-2022`:

1. Assert Windows PowerShell **5.1** (log: `5.1.20348.6016: syntax OK`).
2. Parse `scripts/setup_windows_toolchain.ps1` with the PowerShell parser;
   report every parse error with line and column.
3. Install the package and run a focused pytest subset:
   `test_tool_detection.py` (version families and ngspice locations),
   `test_windows_setup_script.py`, `test_toolchain_selftest.py`,
   `test_kicad_report_schema.py` → `18 passed`.

What this job does **not** prove: KiCad or ngspice were installed and executed on
Windows. It exercises registry/PATH discovery logic and script syntax. Native
ERC/DRC on Windows is `BLOCKED` in CI and must be checked on a real Windows
machine with KiCad installed.

## 7. What this audit could and could not reproduce locally

Reproduced in a Linux sandbox with no root and no X11 libraries:

| Check | Command | Result |
| --- | --- | --- |
| Python suite (`main`) | `.venv/bin/pytest -q` | PASS — `191 passed, 7 skipped` (7 = real-tool tests) |
| Python suite (PR #40 branch at `f90758e`) | `PYTHONPATH=. ../.venv/bin/python -m pytest -q` | PASS — `213 passed, 7 skipped`. At the earlier `bc8939a`: `1 failed, 212 passed` |
| Dashboard build | `cd frontend && npm ci && npm run build` | PASS — `✓ built in 234ms` |

BLOCKED in that sandbox, with reasons:

| Capability | Why |
| --- | --- |
| `scripts/setup_sandbox_tools.sh` | needs root; `sudo` fails with `no new privileges`, `/opt` and dpkg lock are not writable |
| `kicad-cli-9` | chroot needs root; `unshare -Ur` is not permitted; no KiCad 9 binary exists locally |
| ngspice | package install needs root; no binary present |
| Docker build | no Docker daemon or root |
| Playwright Firefox / WebKit | browser binaries download, but the host has no `libX11`, `libxcb`, `libgtk-3`, `libasound`, `freetype` or `fontconfig`, and `npx playwright install-deps` needs root. Launch fails with "Host system is missing dependencies to run browsers" |
| Native Safari | needs macOS |
| Windows runner | needs a `windows-*` GitHub runner |
| `samples`/user ZIP verification | the owner's interleaved-buck project ZIP was not supplied to this workspace, so no upload ran |

The skipped real-tool tests are exactly `tests/test_real_tools.py`; a skip is not
a pass.

## 8. Reproduce it yourself, free

### GitHub Actions (recommended, no local install)

Push a branch; the workflows run on free hosted runners:

- `.github/workflows/ci.yml` — pytest, dashboard build, real KiCad 9 + ngspice,
  Docker, Playwright.
- `.github/workflows/native-toolchain-validation.yml` — root chroot native tools
  on `ubuntu-24.04`, Windows PowerShell script test on `windows-2022`.

To add Firefox and WebKit, take the config and the `install --with-deps chromium
firefox webkit` step from PR #39. To prove Safari, keep the `safari-native` job
that runs `sudo safaridriver --enable` on `macos-15`; a WebKit pass alone is not
Safari.

### Ubuntu 24.04 (local or container)

```bash
sudo apt-get update && sudo apt-get install -y git python3.12 python3.12-venv
git clone https://github.com/claudeee617-hue/PCB-Sentinel.git && cd PCB-Sentinel
sudo bash scripts/setup_sandbox_tools.sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
.venv/bin/pcb-sentinel doctor        # expect kicad-cli 9.x and ngspice
.venv/bin/pytest -q                  # expect 0 skips when both tools work
.venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/demo --bundle
```

`verify` prints the gate; exit code 2 means `HOLD`, which is the expected result
for the defective DemoBoard fixture.

### Windows 11

1. Install Python 3.12 (`winget install Python.Python.3.12`) and Node.js 22
   (`winget install OpenJS.NodeJS.LTS`).
2. Install KiCad from https://www.kicad.org/download/windows/ (9.x or newer).
   The vendor installer must be run by you; the helper never downloads it.
3. Install ngspice from https://ngspice.sourceforge.io/ (or let the helper fetch
   the pinned fallback and verify its SHA-256).
4. Open **Windows PowerShell 5.1** (not PowerShell 7) and run:

```powershell
git clone https://github.com/claudeee617-hue/PCB-Sentinel.git
cd PCB-Sentinel
powershell -ExecutionPolicy Bypass -File scripts\setup_windows_toolchain.ps1
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\pcb-sentinel doctor
.\.venv\Scripts\pytest -q
.\.venv\Scripts\pcb-sentinel serve --port 8000
```

5. Open http://127.0.0.1:8000, upload a project ZIP, run the Deep profile, and
   confirm ERC/DRC show native results (not `BLOCKED`) in the Toolchain panel.

### Docker

```bash
docker build -t pcb-sentinel:1.4 .
docker run --rm -p 127.0.0.1:8000:8000 -v pcb_sentinel_data:/data pcb-sentinel:1.4
```

## 9. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `BLOCKED: kicad-cli ... exited with code 126` | wrapper cannot chroot | run as root, or allow `unshare -Ur` (`sudo sysctl -w kernel.unprivileged_userns_clone=1` on hosts that gate it) |
| `doctor` reports KiCad 7 | Ubuntu 24.04 default package | run `setup_sandbox_tools.sh`; use `/usr/local/bin/kicad-cli-9` |
| `cannot run: ... can only see /tmp...` | wrapper chroot paths | pass absolute paths under `/tmp`, `/home`, `/mnt` |
| pytest shows `5 skipped`/`7 skipped` | no real tools on the machine | install them, then re-run; do not count skips as passes |
| Playwright: "Host system is missing dependencies" | missing shared libraries | `sudo npx playwright install-deps`, or run the job on `ubuntu-24.04` in Actions |
| Firefox/WebKit tests do not appear | config has no `projects` block | add the `projects` list and install all three browsers |
| Docker: `/api/health` never becomes ok | container exited on start | `docker logs pcb-sentinel`; check `PCB_SENTINEL_ALLOW_INSECURE_BIND` and volume permissions |
| Windows helper finds no KiCad | custom install path not in registry | set `PCB_SENTINEL_KICAD_CLI` to the full `kicad-cli.exe` path |
| `test_windows_setup_script.py` fails on every OS | test asserts a script literal that a later commit replaced with the StrictMode-safe helper | assert behaviour (`Get-OptionalRegistryValue ... "InstallLocation"`), not dot access |
| pytest passes locally but not in CI (or the reverse) | Windows-only checks run on `windows-2022`, not on Linux | read the job name before blaming the code |

## 10. Status summary

| Environment | Capability | Status |
| --- | --- | --- |
| ubuntu-24.04 | pytest, dashboard build, Docker, ngspice simulations | PASS (runs `51124130847`, `51124130753`) |
| ubuntu-24.04 | native KiCad 9 ERC/DRC | PASS (61 ERC / 24 DRC on DemoBoard, gate `HOLD`) |
| ubuntu-24.04 | Chromium E2E | PASS (17 tests) |
| ubuntu-24.04 | Firefox E2E | BLOCKED on this branch (only PR #39 has it) |
| ubuntu-24.04 | WebKit E2E | BLOCKED on this branch (only PR #39 has it) |
| macos-15 | native Safari smoke | Not on this branch; green on PR #39 only |
| windows-2022 | PowerShell 5.1 syntax + discovery tests | PASS (18 tests) |
| windows-2022 | native KiCad/ngspice execution | BLOCKED (no KiCad/ngspice installed on the runner) |
| this Linux sandbox | pytest, dashboard build | PASS |
| this Linux sandbox | KiCad, ngspice, Docker, Firefox, WebKit, Safari | BLOCKED (no root, no X11 libs, no macOS) |
