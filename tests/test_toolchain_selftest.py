"""Safe toolchain smoke tests and local API exposure."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel import tools as tools_mod
from pcb_sentinel.api import main as api_main
from pcb_sentinel.engine.checks import simulation as simulation_mod


@pytest.fixture()
def client():
    return TestClient(api_main.app)


def _available_tools():
    return {
        "kicad-cli": {
            "available": True, "state": "AVAILABLE", "version": "10.0.9",
            "path": "C:/Program Files/KiCad/10.0/bin/kicad-cli.exe", "note": "",
        },
        "ngspice": {
            "available": True, "state": "AVAILABLE", "version": "ngspice-47",
            "path": "C:/Spice64/bin/ngspice.exe", "note": "",
        },
    }


def test_self_test_runs_kicad_cli_entries_and_requires_real_ngspice_waveform(monkeypatch):
    calls = []
    monkeypatch.setattr(tools_mod, "detect_toolchain", _available_tools)
    monkeypatch.setattr(tools_mod, "native_checks_unsupported_reason", lambda _tool: "")
    monkeypatch.setattr(
        tools_mod, "_run_cli_smoke",
        lambda path, args: calls.append((path, args)) or {
            "state": "PASS", "returncode": 0, "note": "CLI command accepted",
        },
        raising=False,
    )
    monkeypatch.setattr(
        simulation_mod, "_ngspice_circuit",
        lambda path, circuit, **kwargs: (
            True,
            {"time": [0.0, 1e-3], "signals": {"v(in)": [1.0, 1.0], "v(out)": [0.0, 0.99]}},
            "ngspice smoke log",
            "",
        ),
    )

    result = tools_mod.run_toolchain_self_test()

    assert result["overall_state"] == "PASS"
    assert result["tools"]["kicad-cli"]["checks"]["schematic_erc_cli"]["state"] == "PASS"
    assert result["tools"]["kicad-cli"]["checks"]["pcb_drc_cli"]["state"] == "PASS"
    assert result["tools"]["ngspice"]["simulation"]["waveform_points"] == 2
    assert calls == [
        ("C:/Program Files/KiCad/10.0/bin/kicad-cli.exe", ["sch", "erc", "--help"]),
        ("C:/Program Files/KiCad/10.0/bin/kicad-cli.exe", ["pcb", "drc", "--help"]),
    ]
    assert "do not validate an uploaded board" in result["scope_note"]


def test_self_test_probes_each_native_command_without_version_gate(monkeypatch):
    detected = _available_tools()
    detected["kicad-cli"]["version"] = "7.0.11"
    detected["ngspice"]["available"] = False
    detected["ngspice"]["state"] = "BLOCKED"
    detected["ngspice"]["note"] = "ngspice not found"
    calls = []
    monkeypatch.setattr(tools_mod, "detect_toolchain", lambda: detected)

    def smoke(_path, args):
        calls.append(args)
        if args[:2] == ["sch", "erc"]:
            return {"state": "BLOCKED", "returncode": 2, "note": "unknown command"}
        return {"state": "PASS", "returncode": 0, "note": "command accepted"}

    monkeypatch.setattr(tools_mod, "_run_cli_smoke", smoke, raising=False)
    result = tools_mod.run_toolchain_self_test()

    assert result["overall_state"] == "PARTIAL"
    assert result["tools"]["kicad-cli"]["available"] is True
    assert result["tools"]["kicad-cli"]["state"] == "PARTIAL"
    assert result["tools"]["kicad-cli"]["checks"]["schematic_erc_cli"]["state"] == "BLOCKED"
    assert result["tools"]["kicad-cli"]["checks"]["pcb_drc_cli"]["state"] == "PASS"
    assert calls == [["sch", "erc", "--help"], ["pcb", "drc", "--help"]]
    assert result["tools"]["ngspice"]["state"] == "BLOCKED"


def test_self_test_blocks_ngspice_when_no_waveform_is_returned(monkeypatch):
    detected = _available_tools()
    detected["kicad-cli"]["available"] = False
    detected["kicad-cli"]["state"] = "BLOCKED"
    detected["kicad-cli"]["note"] = "kicad-cli not found"
    monkeypatch.setattr(tools_mod, "detect_toolchain", lambda: detected)
    monkeypatch.setattr(
        simulation_mod, "_ngspice_circuit",
        lambda *_args, **_kwargs: (False, None, "timestep too small", "convergence"),
    )

    result = tools_mod.run_toolchain_self_test()

    assert result["overall_state"] == "BLOCKED"
    assert result["tools"]["ngspice"]["state"] == "BLOCKED"
    assert result["tools"]["ngspice"]["simulation"]["failure_kind"] == "convergence"
    assert "timestep too small" in result["tools"]["ngspice"]["note"]


def test_self_test_endpoint_returns_live_report(client, monkeypatch):
    expected = {"checked_at": "now", "overall_state": "PASS", "tools": {}, "scope_note": "smoke only"}
    monkeypatch.setattr(api_main, "run_toolchain_self_test", lambda: expected, raising=False)

    response = client.post("/api/toolchain/self-test", headers={"Origin": "http://testserver"})

    assert response.status_code == 200, response.text
    assert response.json() == expected


def test_self_test_endpoint_is_rate_limited(client, monkeypatch):
    from pcb_sentinel.security import HourlyLimit

    monkeypatch.setattr(api_main, "run_toolchain_self_test", lambda: {
        "checked_at": "now", "overall_state": "BLOCKED", "tools": {}, "scope_note": "smoke only",
    }, raising=False)
    monkeypatch.setattr(api_main, "TOOLCHAIN_SELF_TEST_LIMIT", HourlyLimit("PCB_SENTINEL_TEST_SELFTEST", 1), raising=False)

    headers = {"Origin": "http://testserver"}
    assert client.post("/api/toolchain/self-test", headers=headers).status_code == 200
    second = client.post("/api/toolchain/self-test", headers=headers)
    assert second.status_code == 429
    assert "Retry-After" in second.headers
