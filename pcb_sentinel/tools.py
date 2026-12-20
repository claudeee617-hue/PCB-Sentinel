"""Toolchain detection. Never claims a tool ran when it is not installed."""
from __future__ import annotations

import contextlib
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
    kicad = resolve_tool_path(os.environ.get("PCB_SENTINEL_KICAD_CLI") or shutil.which("kicad-cli") or "")
    info = ToolInfo(name="kicad-cli")
    if kicad and os.path.exists(kicad):
        ver, err = _probe_version([kicad, "version"], "kicad")
        info.path = kicad
        if ver:
            info.available = True
            info.version = ver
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
    ngspice = resolve_tool_path(os.environ.get("PCB_SENTINEL_NGSPICE") or shutil.which("ngspice") or "")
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


KICAD_SUPPORTED_MAJOR = (7, 8, 9)  # file parsing; native ERC/DRC need 8+ (see NATIVE_CHECKS_MIN_MAJOR)


def parse_kicad_version_text(text: str) -> str:
    m = re.search(r"(\d+)\.(\d+)", text or "")
    return f"{m.group(1)}.{m.group(2)}" if m else ""


NATIVE_CHECKS_MIN_MAJOR = 8


def native_checks_unsupported_reason(tool: dict) -> str:
    """Empty string if kicad-cli can run ERC/DRC; otherwise why not (the commands exist only in KiCad 8+)."""
    if not tool:
        return "kicad-cli is not available"
    if tool.get("available") is False:
        return tool.get("note") or "kicad-cli is not available"
    m = re.search(r"(\d+)\.(\d+)", (tool or {}).get("version", "") or "")
    if m and int(m.group(1)) < NATIVE_CHECKS_MIN_MAJOR:
        return (f"kicad-cli {m.group(1)}.{m.group(2)} has no `pcb drc` / `sch erc` commands "
                f"(added in KiCad {NATIVE_CHECKS_MIN_MAJOR}.0); install KiCad {NATIVE_CHECKS_MIN_MAJOR} or newer")
    return ""
