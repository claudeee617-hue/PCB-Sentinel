"""Tests for simulation upgrades, P1 lab features and profile source citations."""
from __future__ import annotations

from fastapi.testclient import TestClient

from pcb_sentinel.engine import profiles as prof_mod
from pcb_sentinel.engine import specialists as sp
from pcb_sentinel.engine import toolkit as tk

from test_specialists import fake_job


def test_all_builtin_profiles_cite_source_and_date():
    for pid, profile in prof_mod.MANUFACTURER_PROFILES.items():
        assert str(profile.get("source", "")).strip(), pid
        assert "2026-12-20" in str(profile.get("source_date", "")), pid
        assert isinstance(profile.get("source_notes"), str) and profile["source_notes"], pid
        fs = profile.get("field_sources") or {}
        for key in ("min_track", "min_clearance", "min_drill", "min_annular", "max_layers"):
            assert key in fs and "2026-12-20" in fs[key], (pid, key)


def test_power_on_sequence_has_simulation_block_without_ngspice(no_external_tools):
    r = sp.power_on_sequence(fake_job(), [
        {"rail": "+5V", "voltage_v": 5, "delay_ms": 1, "ramp_ms": 2},
        {"rail": "OUT", "voltage_v": 3.3, "delay_ms": 2, "ramp_ms": 1},
    ])
    sim = r["simulation"]
    assert r["state"] == ("SIMULATED" if sim["source"] == "ngspice" else "ANALYTICALLY_ESTIMATED")
    assert sim["source"] in ("analytical_linear_ramp", "ngspice") and sim.get("waveforms")
    # The analytical ramp uses a fixed 101-point grid; ngspice picks its own adaptive time steps.
    if sim["source"] == "analytical_linear_ramp":
        assert len(sim["waveforms"]["time_ms"]) == 101
    else:
        assert len(sim["waveforms"]["time_ms"]) > 10
    assert len(sim["waveforms"]["rails"]) == 2
    if sim["source"] == "analytical_linear_ramp":
        assert r["state"] == "ANALYTICALLY_ESTIMATED"
    else:
        assert r["state"] == "SIMULATED"


def test_protocol_i2c_rise_time_simulation_and_spi_uart_not_tested():
    job = fake_job()
    # add resistor value symbols on SDA/SCL to fake_job schematic
    sch = job["ir_summary"]["schematic"]
    sch["symbols"] += [
        {"ref": "R5", "value": "4.7k", "lib_id": "Device:R", "pins": [{"number": "1"}, {"number": "2"}]},
        {"ref": "R6", "value": "4.7k", "lib_id": "Device:R", "pins": [{"number": "1"}, {"number": "2"}]},
    ]
    sch["nets"]["SDA"] = sch["nets"]["SDA"] + ["R5.1"]
    sch["nets"]["SCL"] = sch["nets"]["SCL"] + ["R6.1"]
    r = sp.protocol_audit(job, {"bus_capacitance_pf": 100, "i2c_speed_hz": 100000})
    i2c = r["buses"]["I2C"]
    sim = i2c["simulation"]
    assert len(sim) == 2
    row = sim[0]
    assert row["pullup_ohm"] == 4700 and row["analytical_rise_time_ns"] > 300
    assert row["rise_time_ns"] is not None and row["source"] in ("ngspice", "analytical_rc_rise_0.8473RC")
    assert row["waveforms"] and len(row["waveforms"]["time_us"]) == len(row["waveforms"]["v_bus"])
    assert "NOT_TESTED" in r["simulation"]["spi_uart_runtime"]
    # without capacitance the simulation is explicitly not tested
    r2 = sp.protocol_audit(job, {})
    assert r2["buses"]["I2C"]["simulation"][0]["state"] == "NOT_TESTED"


def test_boot_reset_simulates_rc_transient_and_honours_min_hold():
    job = fake_job()
    r = sp.boot_reset_analysis(job, {"vdd_v": 3.3, "min_reset_hold_ms": 0.001})
    nrst = next(n for n in r["nets"] if n["net"] == "NRST")
    sim = nrst["simulation"]
    # R3 has no symbol value in fake_job, so add values to test the transient path.
    assert sim is None or sim["tau_s"] > 0
    sch = job["ir_summary"]["schematic"]
    sch["symbols"] += [
        {"ref": "R3", "value": "10k", "lib_id": "Device:R", "pins": [{"number": "1"}, {"number": "2"}]},
        {"ref": "C2", "value": "100nF", "lib_id": "Device:C", "pins": [{"number": "1"}, {"number": "2"}]},
    ]
    r2 = sp.boot_reset_analysis(job, {"vdd_v": 3.3})
    n2 = next(n for n in r2["nets"] if n["net"] == "NRST")
    s2 = n2["simulation"]
    assert s2["tau_s"] == 0.001
    assert abs(s2["analytical_release_ms"] - 1.204) < 0.01
    assert s2["source"] in ("ngspice", "analytical_rc_reset_1.204RC")
    assert s2["waveforms"] and len(s2["waveforms"]["time_ms"]) == len(s2["waveforms"]["v_reset"])
    assert r2["simulation"]["reset_rc_transients"] >= 1


def test_thermal_transient_curve_is_generated_when_capacitance_supplied():
    job = fake_job()
    args = {"thermal_capacitance_j_per_k": 0.05, "transient_time_s": 10,
            "components": [{"ref": "U1", "power_w": 0.5, "theta_ja_c_per_w": 50, "ambient_c": 25, "max_junction_c": 125}]}
    r = sp.thermal_stress(job, args)
    row = r["components"][0]
    tr = row["transient"]
    assert r["transient_simulated"] == 1 and tr["source"] == "lumped_rc_analytical_transient"
    assert row["thermal_tau_s"] == 2.5
    assert tr["steady_state_c"] == 50.0 and tr["peak_c"] <= 50.0 and tr["peak_c"] > 25.0
    assert len(tr["time_s"]) == len(tr["junction_c"]) == 81
    # no capacitance -> transient explicitly not tested
    r2 = sp.thermal_stress(job, {"components": args["components"]})
    assert r2["transient_simulated"] == 0 and r2["components"][0]["transient"] is None


def test_diff_pair_propagation_delay_uses_declared_stackup():
    job = fake_job()
    opts = {**job["options"], "diff_pairs": {"USB": ["DP", "DN"]}, "diff_pair_skew_tolerance_mm": 4.0, "stackup": {"er": 4.0, "h_mm": 0.2}}
    r = sp.differential_pair_auditor({**job, "options": opts})
    pair = r["pairs"][0]
    assert pair["positive_delay_ps"] and pair["negative_delay_ps"]
    assert pair["skew_ps"] and pair["skew_ps"] > 0
    assert "er=4" in r["message"] and r["propagation_model"]


def test_net_explorer_returns_geometry_and_handles_missing():
    job = fake_job()
    empty = tk.net_explorer(job, "")
    assert empty["state"] == "NEEDS_NET" and "GND" in empty["available_nets"]
    r = tk.net_explorer(job, "GND")
    assert r["state"] == "OK"
    assert r["summary"]["pads"] == 1 and r["summary"]["tracks"] == 1 and r["summary"]["vias"] == 1
    assert r["summary"]["zones"] == 1 and "C1.2" in r["schematic_connections"]
    assert r["tracks"][0]["net"] == "GND"
    assert tk.net_explorer(job, "NOPE")["state"] == "NOT_FOUND"


def test_bom_assistant_local_checks_and_metadata_compare():
    job = fake_job()
    r = tk.bom_assistant(job, None)
    assert r["lines"][0]["refs"] == ["R1"] and r["lines"][0]["mpn"] == "RC0603"
    assert r["state"] == "OK" and r["lines"][0]["state"] == "OK"
    r2 = tk.bom_assistant(job, {"R1": {"pin_count": 3, "footprint": "R_0805", "datasheet_revision": "rev C", "page": 2}})
    checks = r2["lines"][0]["checks"][0]
    assert checks["datasheet_revision"] == "rev C" and checks["datasheet_page"] == 2
    fields = {f["field"]: f for f in checks["fields"]}
    assert fields["pin_count"]["state"] == "MISMATCH"  # 3 supplied vs 2 pads
    assert any(x["kind"] == "metadata_mismatch" for x in r2["issues"])
    assert tk.bom_assistant({"ir_summary": {}}, None)["state"] == "BLOCKED"


def test_component_3d_includes_board_and_bbox_for_viewer():
    job = fake_job()
    d = tk.component_3d(job)
    c = d["components"][0]
    assert c["ref"] == "R1" and c["pin_count"] == 2 and c["bbox_mm"] and c["height_mm"] > 0
    assert d["board"]["outline_bbox"] == [0, 0, 20, 10]


def test_lab_api_endpoints(sample_zip, no_external_tools):
    from pcb_sentinel.api import main as api
    c = TestClient(api.app)
    import time
    with open(sample_zip, "rb") as fh:
        pid = c.post("/api/projects/import", files={"file": ("DemoBoard.zip", fh, "application/zip")}).json()["project"]["id"]
    jid = c.post(f"/api/projects/{pid}/jobs", json={"profile": "Deep"}).json()["job_id"]
    for _ in range(300):
        if c.get(f"/api/jobs/{jid}").json()["job"]["status"] == "completed":
            break
        time.sleep(0.1)
    ne = c.get(f"/api/jobs/{jid}/net-explorer?net=GND")
    assert ne.status_code == 200 and ne.json()["net_explorer"]["state"] in ("OK", "NOT_FOUND")
    ba = c.get(f"/api/jobs/{jid}/bom-assistant")
    assert ba.status_code == 200 and "bom_assistant" in ba.json()
    bp = c.post(f"/api/jobs/{jid}/bom-assistant", json={"metadata": {"*": {"pin_count": 2}}})
    assert bp.status_code == 200 and bp.json()["bom_assistant"]["metadata_supplied"] == ["*"]
    m3 = c.get(f"/api/jobs/{jid}/models3d").json()["models3d"]
    assert "components" in m3 and "board" in m3
