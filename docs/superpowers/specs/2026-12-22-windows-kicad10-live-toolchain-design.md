# Windows KiCad 10 + live toolchain — design

**Date:** 22 December 2026  
**Status:** Approved by the project owner in chat; implementation in progress  
**Target:** Local PCB Sentinel running at `http://127.0.0.1:8000` on Windows through the existing Python environment.

## Intent

Make the real local toolchain visible and testable from PCB Sentinel. The owner does not have Docker and is already using the local browser dashboard. The app must detect KiCad 10 and standalone ngspice on the same Windows host, run honest smoke tests, and explain what is missing without implying that GitHub CI tools are installed on the owner’s computer.

## Goals

- Discover `kicad-cli.exe` from an explicit `PCB_SENTINEL_KICAD_CLI` override, PATH, and standard Windows KiCad installation directories (prefer KiCad 10 over older versions).
- Discover `ngspice.exe` from `PCB_SENTINEL_NGSPICE`, PATH, KiCad installation directories when present, the conventional `C:\\Spice64\\bin` location, and the setup helper's per-user install location.
- Add a server-side self-test that re-detects tools at request time, exercises the KiCad 8+ ERC/DRC CLI entry points, and runs a generated, safe RC transient with the real ngspice executable.
- Add a dashboard panel that refreshes live tool detection, invokes the self-test, and labels CLI smoke tests distinctly from design-specific ERC/DRC/simulation results.
- Add a PowerShell helper to detect KiCad 10, install standalone ngspice 47 per user when needed, persist executable overrides, and run `pcb-sentinel doctor`.
- Document the Windows local `.venv` flow. No Docker dependency.

## Non-goals

- Do not install KiCad silently or download its approximately 1 GB installer automatically. If missing, open the official Windows download page and ask the owner to complete the signed installer.
- Do not run arbitrary uploaded `.cir`, `.lib`, or `.spice` content in the self-test.
- Do not treat a tool-version check or CLI help invocation as proof that a user design passes ERC/DRC.
- Do not modify uploaded project source files, publish a hosted service, or merge any PR.
- Do not change the existing Dockerfile; the owner is using the Python local runtime.

## Approaches considered

1. **Windows local host integration (selected):** detect and run tools in the same Python process that serves localhost. This matches the existing installation and avoids Docker.
2. **Docker image with both tools:** useful for reproducibility, but rejected because Docker is not installed and the request is specifically about the current local dashboard.
3. **CI-only checks:** already available on GitHub-hosted runners, but they cannot make tools available to the owner's PC or report its runtime state.

## Design

- Keep `PCB_SENTINEL_KICAD_CLI` and `PCB_SENTINEL_NGSPICE` as explicit overrides. Auto-discovery is used only when an override is absent.
- Windows candidates are built from `ProgramFiles`, `ProgramFiles(x86)`, `ProgramW6432`, and `LOCALAPPDATA`; newest supported KiCad path is considered first.
- Self-test responses include timestamps, tool paths/versions, per-command states, concise error text, and an overall PASS/PARTIAL/BLOCKED state. KiCad CLI smoke checks establish that the ERC/DRC commands can be invoked; actual design results are produced only by a verification job on an imported project.
- The ngspice smoke test uses a hard-coded generated RC circuit and checks that real waveform points are returned. It never loads user-supplied SPICE directives.
- Add an authenticated-by-existing-middleware, loopback-friendly `POST /api/toolchain/self-test` endpoint with a conservative hourly cap.
- The dashboard module is an independent Vite entry added to `frontend/index.html`; it uses the existing authenticated API helpers and same-origin API only.
- Windows setup stores standalone ngspice 47 under `%LOCALAPPDATA%\\PCB-Sentinel\\tools\\ngspice-47`, verifies the published SHA-256 before extraction, and persists explicit tool paths for the current user. KiCad remains a user-confirmed vendor installation.
- Missing tools remain BLOCKED. A CLI smoke PASS is not a board PASS.

## Constraints

- Preserve local-first operation and the existing FastAPI security middleware.
- Keep the frontend vanilla TypeScript + Vite; no new runtime JS dependencies.
- Do not use shell execution for tool commands; use argument arrays and timeouts.
- Use the exact release artifact and checksum recorded from the ngspice 47 stable download page.
- Preserve the existing rule: missing tools = BLOCKED; missing SPICE models = INCONCLUSIVE; analytical estimates remain explicitly labelled.
