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


def test_windows_tool_candidates_prefer_kicad_10_and_include_ngspice_install_locations(tmp_path):
    from pcb_sentinel.tools import windows_tool_candidates

    pf = tmp_path / "Program Files"
    pfx86 = tmp_path / "Program Files (x86)"
    local = tmp_path / "Local"
    env = {
        "ProgramFiles": str(pf),
        "ProgramFiles(x86)": str(pfx86),
        "ProgramW6432": str(pf),
        "LOCALAPPDATA": str(local),
        "SystemDrive": "C:",
    }
    kicad = windows_tool_candidates("kicad-cli", env)
    assert kicad[0] == str(pf / "KiCad" / "10.0" / "bin" / "kicad-cli.exe")
    assert kicad.index(str(pf / "KiCad" / "10.0" / "bin" / "kicad-cli.exe")) < kicad.index(
        str(pf / "KiCad" / "9.0" / "bin" / "kicad-cli.exe")
    )

    ngspice = windows_tool_candidates("ngspice", env)
    assert str(pf / "KiCad" / "10.0" / "bin" / "ngspice.exe") in ngspice
    assert str(local / "PCB-Sentinel" / "tools" / "ngspice-47" / "Spice64" / "bin" / "ngspice.exe") in ngspice
    assert any(p.lower().endswith(r"spice64\bin\ngspice.exe".lower()) for p in ngspice)


def test_windows_detection_finds_kicad_10_and_ngspice_without_path(tmp_path, monkeypatch):
    from pcb_sentinel import tools as tools_mod

    kicad = tmp_path / "Program Files" / "KiCad" / "10.0" / "bin" / "kicad-cli.exe"
    ngspice = tmp_path / "Local" / "PCB-Sentinel" / "tools" / "ngspice-47" / "Spice64" / "bin" / "ngspice.exe"
    kicad.parent.mkdir(parents=True)
    ngspice.parent.mkdir(parents=True)
    kicad.write_text('#!/bin/sh\n[ "$1" = "version" ] && echo "10.0.9"\n', encoding="utf-8")
    ngspice.write_text('#!/bin/sh\necho "ngspice-47"\n', encoding="utf-8")
    kicad.chmod(0o755)
    ngspice.chmod(0o755)

    monkeypatch.setattr(tools_mod, "_is_windows", lambda: True)
    monkeypatch.setattr(tools_mod, "windows_tool_candidates", lambda name, environ=None: [str(kicad)] if name == "kicad-cli" else [str(ngspice)])
    monkeypatch.setattr(tools_mod.shutil, "which", lambda _name: None)
    monkeypatch.delenv("PCB_SENTINEL_KICAD_CLI", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)

    detected = tools_mod.detect_toolchain()
    assert detected["kicad-cli"]["available"] is True
    assert detected["kicad-cli"]["version"] == "10.0.9"
    assert detected["ngspice"]["available"] is True
    assert "ngspice-47" in detected["ngspice"]["version"]


def test_windows_explicit_override_wins_and_broken_override_stays_blocked(tmp_path, monkeypatch):
    from pcb_sentinel import tools as tools_mod

    explicit = _script(tmp_path, "chosen-kicad-cli.exe", 'echo "10.0.5"\n')
    auto = _script(tmp_path, "auto-kicad-cli.exe", 'echo "10.0.9"\n')
    monkeypatch.setattr(tools_mod, "_is_windows", lambda: True)
    monkeypatch.setattr(tools_mod, "windows_tool_candidates", lambda _name, environ=None: [str(auto)])
    monkeypatch.setattr(tools_mod.shutil, "which", lambda _name: None)
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(explicit))
    assert tools_mod.detect_toolchain()["kicad-cli"]["version"] == "10.0.5"

    unsupported = _script(tmp_path, "unsupported-kicad-cli.exe", 'echo "9.0.3"\n')
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(unsupported))
    rejected = tools_mod.detect_toolchain()["kicad-cli"]
    assert rejected["state"] == "BLOCKED" and rejected["available"] is False
    assert "10.0.0 through 10.0.9" in rejected["note"]

    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(tmp_path / "missing.exe"))
    result = tools_mod.detect_toolchain()["kicad-cli"]
    assert result["state"] == "BLOCKED" and result["available"] is False


def test_windows_standard_kicad_10_precedes_older_path_entry(tmp_path, monkeypatch):
    from pcb_sentinel import tools as tools_mod

    kicad10 = _script(tmp_path, "kicad-10.exe", 'echo "10.0.9"\n')
    kicad9 = _script(tmp_path, "kicad-9.exe", 'echo "9.0.3"\n')
    monkeypatch.setattr(tools_mod, "_is_windows", lambda: True)
    monkeypatch.setattr(
        tools_mod, "windows_tool_candidates",
        lambda name, environ=None: [str(kicad10)] if name == "kicad-cli" else [],
    )
    monkeypatch.setattr(tools_mod.shutil, "which", lambda name: str(kicad9) if name == "kicad-cli" else None)
    monkeypatch.delenv("PCB_SENTINEL_KICAD_CLI", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)

    assert tools_mod.detect_toolchain()["kicad-cli"]["version"] == "10.0.9"

def test_windows_requires_kicad_10_0_0_through_10_0_9(tmp_path, monkeypatch):
    from pcb_sentinel import tools as tools_mod

    monkeypatch.setattr(tools_mod, "_is_windows", lambda: True)
    monkeypatch.setattr(tools_mod.shutil, "which", lambda _name: None)
    monkeypatch.delenv("PCB_SENTINEL_KICAD_CLI", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)

    for version in ("9.0.3", "10.1.0", "10.0.10", "11.0.0"):
        candidate = _script(tmp_path, "kicad-" + version.replace(".", "-") + ".exe", f'echo "{version}"\n')
        monkeypatch.setattr(tools_mod, "windows_tool_candidates", lambda _name, environ=None, path=str(candidate): [path])
        detected = tools_mod.detect_toolchain()["kicad-cli"]
        assert detected["available"] is False
        assert detected["state"] == "BLOCKED"
        assert detected["version"] == version
        assert "10.0.0 through 10.0.9" in detected["note"]


def test_windows_accepts_every_kicad_10_0_patch_from_zero_through_nine(tmp_path, monkeypatch):
    from pcb_sentinel import tools as tools_mod

    monkeypatch.setattr(tools_mod, "_is_windows", lambda: True)
    monkeypatch.setattr(tools_mod.shutil, "which", lambda _name: None)
    monkeypatch.delenv("PCB_SENTINEL_KICAD_CLI", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)

    for patch in range(10):
        version = f"10.0.{patch}"
        candidate = _script(tmp_path, "kicad-" + version.replace(".", "-") + ".exe", f'echo "{version}"\n')
        monkeypatch.setattr(tools_mod, "windows_tool_candidates", lambda _name, environ=None, path=str(candidate): [path])
        detected = tools_mod.detect_toolchain()["kicad-cli"]
        assert detected["available"] is True
        assert detected["state"] == "AVAILABLE"
        assert detected["version"] == version

