# Install and run

## Requirements

- Python 3.11+
- Node.js/npm for building the dashboard
- Optional external tools:
  - `ngspice` for real passive-circuit simulation
  - `kicad-cli` 8+ for native ERC/DRC (KiCad 9 recommended; KiCad 7 lacks
    `pcb drc`/`sch erc` and is reported `BLOCKED`)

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

## Windows host toolchain (KiCad 10 + ngspice 47)

PCB Sentinel can run locally on Windows through the existing Python `.venv`; Docker is not required.

From a PowerShell window opened at the repository root, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_windows_toolchain.ps1
```

The helper:
- Searches standard installation directories for KiCad 10 and verifies that `kicad-cli version` really reports 10.x.
- Does not silently download or execute KiCad's large vendor installer. If KiCad 10 is missing, it opens the official [KiCad Windows download page](https://www.kicad.org/download/windows/) for the user to install it.
- Reuses an ngspice executable beside KiCad or in a conventional local install when possible. Otherwise it downloads the stable ngspice 47 Windows 64-bit archive from the [official ngspice download page](https://ngspice.sourceforge.io/download.html), verifies SHA-256 `59225971bd68cdd1199443649aa4615a9e6d684933f205ab49006a3942518f5a`, and extracts it under `%LOCALAPPDATA%\PCB-Sentinel\tools\ngspice-47`. The existing project `.venv` installs `py7zr` only as an archive-extraction helper.
- Saves `PCB_SENTINEL_KICAD_CLI` and `PCB_SENTINEL_NGSPICE` for the current Windows user and runs `pcb-sentinel doctor`.

After setup, stop and restart the running `pcb-sentinel serve` process so it receives the updated environment. In the dashboard, open **Toolchain** and click **Run self-test**.

The KiCad self-test invokes the native schematic ERC and PCB DRC command entry points; it does **not** run them against an uploaded design. The ngspice self-test runs a generated RC transient and requires real waveform data. To test a specific ZIP, import it and run a project verification profile such as **Deep**; inspect the actual `native_erc`, `native_drc`, and `simulation` results. A toolchain smoke PASS is never a project release approval.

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
