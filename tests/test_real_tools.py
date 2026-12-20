"""Tests that use the real kicad-cli / ngspice when installed (skipped otherwise), plus version gating."""
from __future__ import annotations

import shutil

import pytest

from pcb_sentinel.engine.orchestrator import execute_checks
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from pcb_sentinel.tools import detect_toolchain, native_checks_unsupported_reason
from conftest import REAL_KICAD_CLI, REAL_NGSPICE  # noqa: E402
from test_intake_and_parsers import _load_sample_ctx  # noqa: E402 (rootdir-style import, no tests package)


def _run_deep(sample_zip, tmp_path):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    tc = detect_toolchain()
    checks, _ = execute_checks(ctx, "Deep", {"manufacturer": "generic-2layer"}, tc, MANUFACTURER_PROFILES["generic-2layer"])
    return {c.check_id: c for c in checks}, tc


def test_kicad7_is_gated_without_running_missing_commands():
    assert "no `pcb drc`" in native_checks_unsupported_reason({"version": "7.0.11"})
    assert native_checks_unsupported_reason({"version": "8.0.4"}) == ""
    assert native_checks_unsupported_reason({"version": "9.0.3"}) == ""
    assert native_checks_unsupported_reason({"version": ""}) == ""  # unknown: let the tool speak


@pytest.fixture()
def real_tools(monkeypatch):
    if REAL_KICAD_CLI:
        monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", REAL_KICAD_CLI)
    if REAL_NGSPICE:
        monkeypatch.setenv("PCB_SENTINEL_NGSPICE", REAL_NGSPICE)


@pytest.mark.skipif(not (shutil.which("ngspice") or REAL_NGSPICE), reason="ngspice not installed")
def test_real_ngspice_runs_rc_circuit(sample_zip, tmp_path, real_tools):
    by, tc = _run_deep(sample_zip, tmp_path)
    assert "ngspice" in tc["ngspice"]["version"].lower()  # banner parsing, not "******"
    titles = " ".join(f.title for f in by["simulation"].findings)
    assert "RC low-pass" in titles
    assert "2 simulated with ngspice" in by["simulation"].message
    sim = by["simulation"]
    assert sim.metrics["simulated"] == 2 and sim.metrics["analytical"] == 0
    assert sim.metrics["ngspice_failures"] == 0 and sim.metrics["spice_timeout_s"] == 60.0


def _kicad_major():
    import re
    import subprocess
    exe = REAL_KICAD_CLI or shutil.which("kicad-cli")
    if not exe:
        return 0
    try:
        out = subprocess.run([exe, "version"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return 0
    m = re.match(r"\s*(\d+)\.", out)
    return int(m.group(1)) if m else 0


@pytest.mark.skipif(_kicad_major() < 8, reason="needs kicad-cli 8+ (set PCB_SENTINEL_KICAD_CLI)")
def test_real_kicad_drc_and_erc_load_the_sample(sample_zip, tmp_path, real_tools):
    by, _ = _run_deep(sample_zip, tmp_path)
    drc, erc = by["native_drc"], by["native_erc"]
    assert drc.state == "FAIL" and erc.state == "FAIL"  # ran for real, not BLOCKED
    types = " ".join(f.title for f in drc.findings)
    assert "solder_mask_bridge" in types and "clearance" in types
    assert any("pin_not_connected" in f.title for f in erc.findings)
