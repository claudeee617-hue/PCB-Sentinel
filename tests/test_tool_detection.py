"""Tool detection must not report a tool as available when its version command fails."""
from __future__ import annotations

import stat

import pytest

from pcb_sentinel.engine.orchestrator import execute_checks
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from pcb_sentinel.tools import detect_toolchain, native_checks_unsupported_reason
from test_intake_and_parsers import _load_sample_ctx


def _script(tmp_path, name: str, body: str):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_kicad_wrapper_error_is_blocked_not_available(tmp_path, monkeypatch):
    bad = _script(tmp_path, "kicad-cli-9",
                  "echo \"chroot: cannot change root directory to '/opt/kc9': Operation not permitted\" >&2\nexit 1\n")
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(bad))
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)
    tc = detect_toolchain()
    k = tc["kicad-cli"]
    assert k["available"] is False
    assert k["state"] == "BLOCKED"
    assert k["version"] == ""
    assert "BLOCKED" in k["note"] and "chroot" in k["note"]
    assert "chroot" in native_checks_unsupported_reason(k)


def test_kicad_error_on_stdout_with_zero_exit_is_still_blocked(tmp_path, monkeypatch):
    # Some wrappers print an error but exit 0. That is not a version string.
    bad = _script(tmp_path, "kicad-cli-9", "echo \"permission denied: cannot enter chroot\"\n")
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(bad))
    k = detect_toolchain()["kicad-cli"]
    assert k["available"] is False and k["version"] == "" and k["state"] == "BLOCKED"


def test_kicad_real_version_is_available(tmp_path, monkeypatch):
    good = _script(tmp_path, "kicad-cli-9", "if [ \"$1\" = version ]; then echo 9.0.3; exit 0; fi\nexit 2\n")
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(good))
    k = detect_toolchain()["kicad-cli"]
    assert k["available"] is True
    assert k["version"] == "9.0.3"
    assert k["state"] == "AVAILABLE"
    assert native_checks_unsupported_reason(k) == ""


def test_ngspice_failed_version_is_blocked(tmp_path, monkeypatch):
    bad = _script(tmp_path, "ngspice", "echo 'ngspice: cannot load shared library' >&2\nexit 2\n")
    monkeypatch.setenv("PCB_SENTINEL_NGSPICE", str(bad))
    n = detect_toolchain()["ngspice"]
    assert n["available"] is False
    assert n["state"] == "BLOCKED"
    assert n["version"] == ""
    assert "BLOCKED" in n["note"] and "cannot load" in n["note"]


def test_failed_kicad_version_makes_native_checks_blocked_with_reason(sample_zip, tmp_path, monkeypatch):
    bad = _script(tmp_path, "kicad-cli-9",
                  "echo \"chroot: cannot change root directory to '/opt/kc9': Operation not permitted\" >&2\nexit 1\n")
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(bad))
    ctx, source, manifest, cand = _load_sample_ctx(sample_zip, tmp_path)
    tc = detect_toolchain()
    checks, _ = execute_checks(ctx, "Standard", {"manufacturer": "generic-2layer"}, tc,
                               MANUFACTURER_PROFILES["generic-2layer"])
    by = {c.check_id: c for c in checks}
    for cid in ("native_erc", "native_drc"):
        assert by[cid].state == "BLOCKED"
        assert by[cid].metrics.get("tool_state") == "BLOCKED"
        explanation = by[cid].findings[0].explanation
        assert "BLOCKED" in explanation and "chroot" in explanation
