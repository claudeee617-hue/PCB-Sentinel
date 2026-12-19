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


def _run_version(cmd: list[str], timeout: float = 5.0) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "") + (p.stderr or "")
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        # ngspice prints a decorative "******" banner line before the version line
        lines = [ln for ln in lines if ln.strip("*# =-")] or lines
        return lines[0].strip("* ").strip() if lines else ""
    except Exception:
        return ""


def detect_toolchain() -> dict:
    tools: dict[str, ToolInfo] = {}

    # KiCad CLI
    kicad = resolve_tool_path(os.environ.get("PCB_SENTINEL_KICAD_CLI") or shutil.which("kicad-cli") or "")
    info = ToolInfo(name="kicad-cli")
    if kicad and os.path.exists(kicad):
        ver = _run_version([kicad, "version"])
        info.available = True
        info.path = kicad
        info.version = ver or "unknown"
    else:
        info.note = "kicad-cli not found. Native ERC/DRC and export regeneration are BLOCKED; internal parsers still run."
    tools["kicad-cli"] = info

    # ngspice
    ngspice = resolve_tool_path(os.environ.get("PCB_SENTINEL_NGSPICE") or shutil.which("ngspice") or "")
    info = ToolInfo(name="ngspice")
    if ngspice and os.path.exists(ngspice):
        ver = _run_version([ngspice, "--version"])
        info.available = True
        info.path = ngspice
        info.version = ver or "unknown"
    else:
        info.note = "ngspice not found. SPICE simulation is BLOCKED; analytical estimates are labeled as estimates."
    tools["ngspice"] = info

    return {k: v.to_dict() for k, v in tools.items()}


KICAD_SUPPORTED_MAJOR = (7, 8, 9)  # file parsing; native ERC/DRC need 8+ (see NATIVE_CHECKS_MIN_MAJOR)


def parse_kicad_version_text(text: str) -> str:
    m = re.search(r"(\d+)\.(\d+)", text or "")
    return f"{m.group(1)}.{m.group(2)}" if m else ""


NATIVE_CHECKS_MIN_MAJOR = 8


def native_checks_unsupported_reason(tool: dict) -> str:
    """Empty string if kicad-cli can run ERC/DRC; otherwise why not (the commands exist only in KiCad 8+)."""
    m = re.search(r"(\d+)\.(\d+)", (tool or {}).get("version", "") or "")
    if m and int(m.group(1)) < NATIVE_CHECKS_MIN_MAJOR:
        return (f"kicad-cli {m.group(1)}.{m.group(2)} has no `pcb drc` / `sch erc` commands "
                f"(added in KiCad {NATIVE_CHECKS_MIN_MAJOR}.0); install KiCad {NATIVE_CHECKS_MIN_MAJOR} or newer")
    return ""
