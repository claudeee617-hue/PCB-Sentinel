"""Toolchain detection. Never claims a tool ran when it is not installed."""
from __future__ import annotations

import contextlib
import glob
import ntpath
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from .models import ToolInfo


def resolve_tool_path(value: str) -> str:
    """Resolve an env override that may be a bare command name or a path."""
    if not value:
        return ""
    if os.path.exists(value):
        return os.path.abspath(value)
    return shutil.which(value) or ""


@contextlib.contextmanager
def staged_kicad(source_dir, prefix: str = "pcbs_kicad_"):
    """Copy a project into an absolute scratch dir under the system temp dir.

    kicad-cli-9 (the chroot wrapper) needs absolute input/output paths, and it can
    only see the host temp dir (plus /home and /mnt). The sandbox project lives in
    /workspace, which the chroot cannot see, so every invocation works on this copy.
    Override the scratch base with PCB_SENTINEL_KICAD_STAGE_DIR if needed.
    """
    base = os.environ.get("PCB_SENTINEL_KICAD_STAGE_DIR") or tempfile.gettempdir()
    os.makedirs(base, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=prefix, dir=base)).resolve()
    work = stage / "in"
    out = stage / "out"
    out.mkdir(parents=True)
    try:
        shutil.copytree(Path(source_dir), work)
        yield work, out
    finally:
        shutil.rmtree(stage, ignore_errors=True)



def _is_windows() -> bool:
    return os.name == "nt"


def _version_dir_key(path: str) -> tuple[int, int, str]:
    """Sort versioned KiCad install folders newest-first without a fixed allowlist."""
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.\d+)?", os.path.basename(path))
    if not match:
        return (-1, -1, os.path.basename(path).lower())
    return (int(match.group(1)), int(match.group(2)), "")


def _versioned_kicad_bin_candidates(base: str, executable: str) -> list[str]:
    candidates: list[str] = []
    version_dirs = [path for path in glob.glob(os.path.join(base, "*")) if os.path.isdir(path)]
    version_dirs.sort(key=_version_dir_key, reverse=True)
    candidates.extend(os.path.join(path, "bin", executable) for path in version_dirs)
    candidates.append(os.path.join(base, "bin", executable))
    # Common paths are retained for deterministic diagnostics and test fixtures.
    # Any other existing versioned folder is still discovered dynamically above.
    for version in ("12.0", "11.0", "10.1", "10.0", "9.0", "8.0", "7.0"):
        candidate = os.path.join(base, version, "bin", executable)
        if candidate not in candidates:
            candidates.append(candidate)
    return candidates


def windows_tool_candidates(tool_name: str, environ: dict | None = None) -> list[str]:
    """Return candidate paths across KiCad releases; no major/minor allowlist.

    Existing versioned install folders are inspected dynamically, including future
    major/minor release folders. This helper is OS-independent for CI testing.
    """
    env = os.environ if environ is None else environ
    roots: list[str] = []
    for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        root = env.get(key, "").strip()
        if root and root not in roots:
            roots.append(root)

    candidates: list[str] = []
    if tool_name == "kicad-cli":
        for root in roots:
            candidates.extend(_versioned_kicad_bin_candidates(os.path.join(root, "KiCad"), "kicad-cli.exe"))
        local = env.get("LOCALAPPDATA", "").strip()
        if local:
            candidates.extend(_versioned_kicad_bin_candidates(
                os.path.join(local, "Programs", "KiCad"), "kicad-cli.exe"
            ))
    elif tool_name == "ngspice":
        for root in roots:
            candidates.extend(_versioned_kicad_bin_candidates(os.path.join(root, "KiCad"), "ngspice.exe"))
            candidates.append(os.path.join(root, "ngspice", "bin", "ngspice.exe"))
        local = env.get("LOCALAPPDATA", "").strip()
        if local:
            tools_root = os.path.join(local, "PCB-Sentinel", "tools")
            for install in glob.glob(os.path.join(tools_root, "ngspice-*")):
                for relative in (
                    os.path.join("Spice64", "bin", "ngspice.exe"),
                    os.path.join("bin", "ngspice.exe"),
                    "ngspice.exe",
                ):
                    candidates.append(os.path.join(install, relative))
            candidates.extend([
                os.path.join(tools_root, "ngspice-47", "Spice64", "bin", "ngspice.exe"),
                os.path.join(tools_root, "ngspice-47", "bin", "ngspice.exe"),
                os.path.join(tools_root, "ngspice-47", "ngspice.exe"),
            ])
        drive = env.get("SystemDrive", "C:").rstrip("\\\\/")
        candidates.append(ntpath.join(drive + "\\\\", "Spice64", "bin", "ngspice.exe"))
    return list(dict.fromkeys(candidates))


def _resolve_default_tool(env_name: str, command: str, tool_name: str) -> str:
    """Honor an explicit override, then PATH, then common Windows install paths."""
    configured = os.environ.get(env_name)
    if configured:
        # A broken explicit override must remain BLOCKED; never silently select
        # a different installation behind the operator's back.
        return resolve_tool_path(configured)
    if _is_windows():
        for candidate in windows_tool_candidates(tool_name):
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)
    found = shutil.which(command)
    return found or ""


def _probe_version(cmd: list[str], kind: str, timeout: float = 5.0) -> tuple[str, str]:
    """Run a tool's version command.

    Returns (version, error). A tool counts as available only when the command exits 0
    AND its output contains a real version. A wrapper that prints a chroot/permission
    error is not a working tool, even if the executable exists on disk.
    """
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "", f"version command timed out after {timeout:g}s"
    except OSError as e:
        return "", f"could not execute version command: {e}"
    out = (p.stdout or "") + (p.stderr or "")
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    # ngspice prints a decorative "******" banner line before the version line
    clean = [ln for ln in lines if ln.strip("*# =-")] or lines
    if p.returncode != 0:
        first = (lines[0] if lines else "no output")[:240]
        return "", f"version command exited with code {p.returncode}: {first}"
    for line in clean:
        text = line.strip("* ").strip()
        if kind == "kicad":
            m = re.search(r"(?<![\w.])(\d+\.\d+(?:\.\d+)?)(?![\w.])", text)
            if m:
                return m.group(1), ""
        elif kind == "ngspice":
            if re.search(r"\bngspice[- ]?\d+(?:\.\d+)*\b", text, re.I):
                return text, ""
        elif text:
            return text, ""
    first = (clean[0] if clean else "no output")[:240]
    return "", f"version command produced no recognizable {kind} version: {first}"


def detect_toolchain() -> dict:
    tools: dict[str, ToolInfo] = {}

    # KiCad CLI
    kicad = _resolve_default_tool("PCB_SENTINEL_KICAD_CLI", "kicad-cli", "kicad-cli")
    info = ToolInfo(name="kicad-cli")
    if kicad and os.path.exists(kicad):
        ver, err = _probe_version([kicad, "version"], "kicad")
        info.path = kicad
        if ver:
            info.version = ver
            # Version is informational only. Native feature availability is
            # decided by probing the specific CLI command, not by a release
            # range that would reject future KiCad builds.
            info.available = True
            info.state = "AVAILABLE"
        else:
            info.available = False
            info.version = ""
            info.state = "BLOCKED"
            info.note = (f"BLOCKED: kicad-cli exists at {kicad} but cannot run: {err}. "
                         "Native ERC/DRC and export regeneration are BLOCKED; internal parsers still run.")
    else:
        info.state = "BLOCKED"
        info.note = "BLOCKED: kicad-cli not found. Native ERC/DRC and export regeneration are BLOCKED; internal parsers still run."
    tools["kicad-cli"] = info

    # ngspice
    ngspice = _resolve_default_tool("PCB_SENTINEL_NGSPICE", "ngspice", "ngspice")
    info = ToolInfo(name="ngspice")
    if ngspice and os.path.exists(ngspice):
        ver, err = _probe_version([ngspice, "--version"], "ngspice")
        info.path = ngspice
        if ver:
            info.available = True
            info.version = ver
            info.state = "AVAILABLE"
        else:
            info.available = False
            info.version = ""
            info.state = "BLOCKED"
            info.note = (f"BLOCKED: ngspice exists at {ngspice} but cannot run: {err}. "
                         "SPICE simulation is BLOCKED; analytical estimates are labeled as estimates.")
    else:
        info.state = "BLOCKED"
        info.note = "BLOCKED: ngspice not found. SPICE simulation is BLOCKED; analytical estimates are labeled as estimates."
    tools["ngspice"] = info

    return {k: v.to_dict() for k, v in tools.items()}




def _run_cli_smoke(path: str, args: list[str], timeout: float = 15.0) -> dict:
    """Run a bounded CLI capability query without invoking a shell."""
    try:
        proc = subprocess.run([path, *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"state": "BLOCKED", "returncode": None, "note": f"Command timed out after {timeout:g}s"}
    except OSError as exc:
        return {"state": "BLOCKED", "returncode": None, "note": f"Could not execute command: {exc}"}
    output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    if proc.returncode == 0 and output:
        return {"state": "PASS", "returncode": proc.returncode, "note": "CLI command accepted"}
    if proc.returncode == 0:
        note = "Command exited successfully but returned no help text"
    else:
        note = output.splitlines()[0][:240] if output else f"Command exited with code {proc.returncode}"
    return {"state": "BLOCKED", "returncode": proc.returncode, "note": note}


def run_toolchain_self_test() -> dict:
    """Re-detect and exercise local tools; this is not a project ERC/DRC verdict."""
    from datetime import datetime, timezone
    from .engine.checks.simulation import _ngspice_circuit

    detected = detect_toolchain()
    results: dict[str, dict] = {}

    kicad = detected.get("kicad-cli", {})
    kresult = {
        "state": "BLOCKED",
        "available": bool(kicad.get("available")),
        "version": kicad.get("version", ""),
        "path": kicad.get("path", ""),
        "checks": {},
        "note": kicad.get("note", "kicad-cli is not available"),
    }
    if kicad.get("available"):
        kpath = kicad["path"]
        kresult["checks"] = {
            "schematic_erc_cli": _run_cli_smoke(kpath, ["sch", "erc", "--help"]),
            "pcb_drc_cli": _run_cli_smoke(kpath, ["pcb", "drc", "--help"]),
        }
        check_states = [value["state"] for value in kresult["checks"].values()]
        failures = [
            f"{name}: {value['note']}" for name, value in kresult["checks"].items()
            if value["state"] != "PASS"
        ]
        if all(state == "PASS" for state in check_states):
            kresult["state"] = "PASS"
            kresult["note"] = (
                "KiCad ERC/DRC command entry points are executable. "
                "This does not mean an uploaded design has passed ERC or DRC."
            )
        elif any(state == "PASS" for state in check_states):
            kresult["state"] = "PARTIAL"
            kresult["note"] = "Some native KiCad commands are available; " + "; ".join(failures)
        else:
            kresult["state"] = "BLOCKED"
            kresult["note"] = (
                "The installed KiCad CLI was detected, but the required ERC/DRC command "
                "entry points are unavailable: " + "; ".join(failures)
            )
    results["kicad-cli"] = kresult

    ng = detected.get("ngspice", {})
    nresult = {
        "state": "BLOCKED",
        "available": bool(ng.get("available")),
        "version": ng.get("version", ""),
        "path": ng.get("path", ""),
        "simulation": {"state": "BLOCKED"},
        "note": ng.get("note", "ngspice is not available"),
    }
    if ng.get("available"):
        circuit = {
            "id": "pcb_sentinel_toolchain_smoke",
            "type": "rc_lowpass",
            "R": {"value": 1000.0},
            "C": {"value": 1e-7},
        }
        ok, waveform, log, failure = _ngspice_circuit(
            ng["path"], circuit, vin=1.0, step_v=1.0, timeout=30.0
        )
        points = len((waveform or {}).get("time", []))
        signals = (waveform or {}).get("signals", {})
        has_output = points >= 2 and len(signals.get("v(out)", [])) == points
        if ok and has_output:
            nresult["state"] = "PASS"
            nresult["simulation"] = {
                "state": "PASS", "circuit": "generated RC low-pass", "waveform_points": points,
            }
            nresult["note"] = "ngspice ran a generated RC transient and returned waveform data."
        else:
            detail = (log or failure or "ngspice returned no usable waveform")[-500:]
            nresult["simulation"] = {
                "state": "BLOCKED", "failure_kind": failure, "waveform_points": points,
            }
            nresult["note"] = detail
    results["ngspice"] = nresult

    states = [value["state"] for value in results.values()]
    overall = "PASS" if all(state == "PASS" for state in states) else (
        "BLOCKED" if all(state == "BLOCKED" for state in states) else "PARTIAL"
    )
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "overall_state": overall,
        "tools": results,
        "scope_note": (
            "Toolchain self-test only. KiCad command smoke tests do not validate an uploaded board; "
            "run a project verification profile for actual ERC, DRC and project-derived simulation results."
        ),
    }


KICAD_SUPPORTED_MAJOR = (7, 8, 9)  # file parsing; native ERC/DRC need 8+ (see NATIVE_CHECKS_MIN_MAJOR)


def parse_kicad_version_text(text: str) -> str:
    m = re.search(r"(\d+)\.(\d+)", text or "")
    return f"{m.group(1)}.{m.group(2)}" if m else ""


def native_checks_unsupported_reason(tool: dict) -> str:
    """Return a reason only when the CLI is absent; feature support is probed per command."""
    if not tool:
        return "kicad-cli is not available"
    if tool.get("available") is False:
        return tool.get("note") or "kicad-cli is not available"
    return ""
