# Install and run

## Requirements

- Python 3.11+
- Node.js/npm for building the dashboard
- Optional external tools:
  - `ngspice` for real passive-circuit simulation
  - `kicad-cli` for native ERC/DRC and export commands. PCB Sentinel probes each required command independently; missing commands are reported `BLOCKED` without rejecting the installed KiCad version or disabling internal checks.

## Local install

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

cd frontend
npm ci
npm run build
cd ..
```

Optional external tools:

```bash
bash scripts/setup_sandbox_tools.sh
export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
```

The setup script installs ngspice and an isolated KiCad 9.0.3 wrapper
(`kicad-cli-9`). On systems without root/sudo, it may not be usable; install ngspice and
KiCad 9 through your package manager instead and point `PCB_SENTINEL_KICAD_CLI` /
`PCB_SENTINEL_NGSPICE` at the binaries. The wrapper uses direct chroot as root and an
unprivileged user/mount namespace when run as a normal user.

Verify detection:

```bash
.venv/bin/pcb-sentinel doctor
```

`doctor` prints detected tool paths, versions and notes. Missing or failed version
commands show `available: false` and a `BLOCKED` reason.

## Run CLI

```bash
.venv/bin/pcb-sentinel verify samples/DemoBoard.zip --profile Deep --out out/demo --bundle
.venv/bin/pcb-sentinel compare out/a/report/report.json out/b/report/report.json
```

Exit codes: `0` completed and CI threshold satisfied, `2` gate HOLD/CI failure,
`3` rejected archive, invalid input or job error.

## Run API and dashboard

```bash
.venv/bin/pcb-sentinel serve --port 8000
# open http://127.0.0.1:8000 ; health: curl http://127.0.0.1:8000/api/health
```

For frontend development:

```bash
cd frontend
npm run dev   # :3000, proxies /api to :8000
```

Data directory: `./data` by default (`PCB_SENTINEL_DATA`).

## Windows host toolchain (version-agnostic KiCad + ngspice)

PCB Sentinel runs locally on Windows; Docker and administrator rights are not required. Use **Windows PowerShell 5.1** (the built-in powershell.exe), opened at the repository root.

First prepare the Python environment and build the dashboard:

~~~powershell
if (!(Test-Path .\.venv\Scripts\python.exe)) {
    py -3 -m venv .venv
}
.\.venv\Scripts\python.exe -c "import sys; print(sys.version); assert sys.version_info >= (3, 11), 'Python 3.11+ is required'"
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

Push-Location .\frontend
npm ci
npm run build
Pop-Location
~~~

Python 3.11+ and Node.js/npm are prerequisites. The project virtual environment is also used by the setup helper to unpack the verified ngspice archive when needed.

Then run the automatic KiCad CLI + ngspice setup:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_windows_toolchain.ps1
~~~

The setup helper prints the detected executable paths and runs pcb-sentinel doctor when setup succeeds.

The helper:
- Accepts any KiCad major/minor/patch release when its kicad-cli.exe version command runs and reports a version. It discovers versioned Program Files and per-user folders dynamically, reads the Windows uninstall registry InstallLocation and DisplayIcon (including custom locations), checks PATH, and selects the newest detected version. There is no hard-coded 10.0.x allowlist.
- Does not silently download or execute KiCad's large vendor installer. If no working KiCad CLI is found, it opens the official [KiCad Windows download page](https://www.kicad.org/download/windows/); install any official release that includes kicad-cli. KiCad CLI is needed for native ERC/DRC and native exports, while PCB Sentinel's internal checks remain usable without it.
- Accepts any working ngspice version bundled with KiCad or installed on the system. Only when no working ngspice is detected does it download the pinned ngspice 47 fallback, verify its SHA-256, and extract it under the current user's profile.
- Saves PCB_SENTINEL_KICAD_CLI and PCB_SENTINEL_NGSPICE for the current Windows user and runs pcb-sentinel doctor.

After setup, stop and restart the running pcb-sentinel serve process so it receives the updated environment. In the dashboard, open **Toolchain** and click **Run self-test**.

The KiCad self-test probes schematic ERC and PCB DRC command entry points separately. If a build lacks one command, only that capability is BLOCKED; another available command and the rest of PCB Sentinel continue. A smoke PASS does **not** mean an uploaded design passed ERC or DRC. To test a specific ZIP, import it and run a project verification profile such as **Deep**; inspect the actual native_erc, native_drc, and simulation results.

### KiCad release monitoring

The .github/workflows/kicad-release-watch.yml workflow checks the official KiCad Windows stable-download page and release-notes feed once per day (and can be run manually). When the stable version or latest release/RC announcement changes, it opens a GitHub issue with links and the versions detected. It never upgrades users or blocks an installed version automatically. Scheduled runs activate once this workflow is merged into the repository's default branch.

## Docker

```bash
docker build -t pcb-sentinel:1.4 .
docker run --rm -p 127.0.0.1:8000:8000 -v pcb_sentinel_data:/data pcb-sentinel:1.4
curl http://127.0.0.1:8000/api/health
```

The image builds the dashboard, installs ngspice and the Python package, and runs as a
non-root user with data in `/data`. Native KiCad ERC/DRC stays `BLOCKED` in the image
because no `kicad-cli` 9 is installed; internal checks, ngspice simulation, repairs and
reports work. To expose beyond localhost, set a 16+ character
`PCB_SENTINEL_API_TOKEN` (the container sets `PCB_SENTINEL_ALLOW_INSECURE_BIND=1` for
binding `0.0.0.0`; publish the port on loopback or add the token).

## Configuration and secrets

Set secrets in the environment or the platform's project secrets UI; never commit keys.
Common variables: `PCB_SENTINEL_DATA`, `PCB_SENTINEL_API_TOKEN`,
`PCB_SENTINEL_KICAD_CLI`, `PCB_SENTINEL_NGSPICE`, `PCB_SENTINEL_ASSISTANT`,
`PCB_SENTINEL_CORS_ORIGINS`, rate/size limits. See [SECURITY.md](SECURITY.md) and
[API.md](API.md).

## Verification

Run the smallest check for your change:

```bash
PYTHONPATH=. .venv/bin/pytest -q
(cd frontend && npm run build)
```

With external tools configured, run `pytest -q` again to exercise real-tool tests.
See [VERIFICATION.md](VERIFICATION.md) for the full matrix and evidence rules.
