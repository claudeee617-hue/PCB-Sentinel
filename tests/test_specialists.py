"""Tests for the remaining specialist analyses, release-package dedupe and UI-facing API data."""
from __future__ import annotations

import io
import time
import zipfile

from fastapi.testclient import TestClient

from pcb_sentinel import __version__
from pcb_sentinel.engine import insights, release, specialists as sp, toolkit
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES


def fake_job():
    board = {
        "copper_layers": ["F.Cu", "B.Cu"], "thickness": 1.6, "outline_bbox": [0, 0, 20, 10],
        "tracks": [
            {"net": "+5V", "layer": "F.Cu", "pts": [[0, 0], [10, 0]], "width": 0.5},
            {"net": "OUT", "layer": "F.Cu", "pts": [[10, 0], [10, 5]], "width": 0.25},
            {"net": "GND", "layer": "B.Cu", "pts": [[0, 0], [10, 0]], "width": 0.5},
            {"net": "DP", "layer": "F.Cu", "pts": [[0, 1], [8, 1]], "width": 0.2},
            {"net": "DN", "layer": "F.Cu", "pts": [[0, 2], [5, 2]], "width": 0.2},
        ],
        "vias": [
            {"x": 1, "y": 1, "net": "GND", "diameter": 0.6, "drill": 0.3, "kind": "through"},
            {"x": 2, "y": 2, "net": "+5V", "diameter": 0.5, "drill": 0.5, "kind": "through"},
        ],
        "pads": [
            {"ref": "R1", "number": "1", "x": 0, "y": 0, "net": "+5V", "layers": ["F.Cu"], "drill": 0},
            {"ref": "R1", "number": "2", "x": 10, "y": 5, "net": "OUT", "layers": ["F.Cu"], "drill": 0},
            {"ref": "C1", "number": "1", "x": 10, "y": 5, "net": "OUT", "layers": ["F.Cu"], "drill": 0},
            {"ref": "C1", "number": "2", "x": 12, "y": 8, "net": "GND", "layers": ["F.Cu"], "drill": 0},
        ],
        "footprints": [{"ref": "R1", "value": "10k", "fp_name": "R_0603", "x": 1, "y": 1, "layer": "F.Cu"}],
        "zones": [{"net": "GND", "layers": ["B.Cu"]}],
        "nets": ["+5V", "OUT", "GND", "DP", "DN", "SDA", "SCL", "NRST", "BOOT0"],
    }
    sch = {
        "nets": {
            "+5V": ["R1.1"], "OUT": ["R1.2", "C1.1"], "GND": ["C1.2", "R2.2", "U1.1"],
            "DP": ["U1.2", "J1.1"], "DN": ["U1.3", "J1.2"],
            "SDA": ["U1.4", "U2.1"], "SCL": ["U1.5", "U2.2"],
            "NRST": ["U1.6", "R3.1", "C2.1"], "BOOT0": ["U1.7", "R4.1"],
        },
        "symbols": [
            {"ref": "R1", "value": "10k", "lib_id": "Device:R", "footprint": "R_0603", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}]},
            {"ref": "C1", "value": "100nF", "lib_id": "Device:C", "footprint": "C_0603", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}]},
            {"ref": "R2", "value": "1k", "lib_id": "Device:R", "footprint": "R_0603", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}]},
            {"ref": "U1", "value": "STM32", "lib_id": "MCU_STM32", "footprint": "QFN", "pins": [{"number": "1", "name": "PA0"}]},
        ],
    }
    return {
        "id": "J-sp", "project_id": "P-1", "profile": "Deep", "gate": "HOLD", "status": "completed",
        "created_at": "2026-12-21T00:00:00Z", "version": __version__,
        "options": {"manufacturer": "generic-2layer", "supply_voltage_v": 5.0, "copper_thickness_mm": 0.035,
                    "net_currents": {"+5V": 0.5, "GND": 0.2}},
        "coverage": {"rule_coverage": 0.5}, "repair_txns": [], "repair_plan": [],
        "checks": [
            {"check_id": "connectivity", "name": "Connectivity", "state": "FAIL", "message": "", "findings": [
                {"id": "F-1", "check_id": "connectivity", "title": "Unconnected pin U1.2", "state": "FAIL", "severity": "ERROR",
                 "category": "connectivity", "refs": {"ref": "U1", "pin": "2", "net": "DP"}},
            ]},
            {"check_id": "native_drc", "name": "DRC", "state": "BLOCKED", "message": "kicad-cli missing", "findings": []},
        ],
        "ir_summary": {"board": board, "schematic": sch,
                       "bom": [{"refs": ["R1"], "value": "10k", "footprint": "R_0603", "mpn": "RC0603", "qty": 1, "line": 1}]},
    }


def test_net_classification_and_criticality_are_evidence_based():
    r = sp.net_classification(fake_job())
    assert r["state"] == "ANALYTICALLY_ESTIMATED"
    by = {n["net"]: n for n in r["nets"]}
    assert "power" in by["+5V"]["categories"] and "ground" in by["GND"]["categories"]
    assert "differential" in by["DP"]["categories"]
    assert by["DP"]["evidence"]
    crit = sp.net_criticality(fake_job(), {"classification": 2.0})
    assert crit["weights"]["classification"] == 2.0
    assert crit["formula"] and "not a failure probability" in crit["message"]
    assert sp.net_classification({"ir_summary": {}})["state"] == "BLOCKED"


def test_copper_resistance_and_via_reliability_are_honest():
    job = fake_job()
    # options.copper_thickness_mm and options.net_currents are declared in fake_job
    assert sp.copper_resistance(job, {})["state"] == "ANALYTICALLY_ESTIMATED"
    no_t = {**job, "options": {k: v for k, v in job["options"].items() if k != "copper_thickness_mm"}}
    assert sp.copper_resistance(no_t, {})["state"] == "LIMITED" and sp.copper_resistance(no_t, {})["tested"] is False
    r = sp.copper_resistance(job, {"copper_thickness_mm": 0.035, "net_currents": {"+5V": 0.5}})
    assert r["state"] == "ANALYTICALLY_ESTIMATED"
    p5 = next(n for n in r["nets"] if n["net"] == "+5V")
    assert p5["resistance_ohm"] > 0 and p5["voltage_drop_v"] > 0
    v = sp.via_reliability(job)
    assert v["state"] == "REVIEW"
    assert any("annular" in " ".join(x.get("issues", [])) for x in v["vias"])
    assert "Plating quality" in " ".join(v["assumptions"])
    assert sp.via_reliability({"ir_summary": {}})["state"] == "BLOCKED"


def test_return_path_and_diff_pair_need_declared_inputs():
    job = fake_job()
    assert sp.return_path_analyzer(job)["state"] == "NOT_TESTED"
    ret = sp.return_path_analyzer({**job, "options": {**job["options"], "high_speed_nets": ["DP"]}})
    assert ret["state"] == "ANALYTICALLY_ESTIMATED" and ret["nets"][0]["geometry_facts"]["layers_used"] == ["F.Cu"]
    assert sp.differential_pair_auditor(job)["state"] == "NOT_TESTED"
    d = sp.differential_pair_auditor({**job, "options": {**job["options"], "diff_pairs": {"USB": ["DP", "DN"]}, "diff_pair_skew_tolerance_mm": 0.5}})
    assert d["state"] == "ANALYTICALLY_ESTIMATED"
    pair = d["pairs"][0]
    assert pair["state"] == "REVIEW" and pair["skew_mm"] == 3.0


def test_testbench_generator_is_safe_and_blocked_without_topology():
    assert sp.testbench_generator({"ir_summary": {}})["state"] == "BLOCKED"
    t = sp.testbench_generator(fake_job())
    assert t["state"] == "ANALYTICALLY_ESTIMATED" and t["testbenches"]
    netlist = t["testbenches"][0]["netlist"]
    for bad in (".control", ".include", ".lib", ".inc"):
        assert bad not in netlist.lower()
    assert netlist.strip().endswith(".end") and ".tran" in netlist
    # divider-only schematic
    sch = {"nets": {"+5V": ["R1.1"], "MID": ["R1.2", "R2.1"], "GND": ["R2.2"]},
           "symbols": [
               {"ref": "R1", "value": "10k", "pins": [{"number": "1"}, {"number": "2"}]},
               {"ref": "R2", "value": "10k", "pins": [{"number": "1"}, {"number": "2"}]}]}
    div = sp.testbench_generator({"ir_summary": {"schematic": sch}, "options": {"supply_voltage_v": 5}})
    assert div["state"] == "ANALYTICALLY_ESTIMATED" and div["testbenches"][0]["type"] == "divider"
    assert div["testbenches"][0]["parameters"]["vout_v"] == 2.5


def test_monte_carlo_and_worst_case_require_declared_inputs():
    job = fake_job()
    assert sp.monte_carlo(job, {})["state"] == "BLOCKED"
    spec = {"samples": 40, "seed": 7, "distributions": {
        "R": {"nominal": 10000, "tolerance": 500, "distribution": "uniform"},
        "C": {"nominal": 1e-7, "tolerance": 1e-8, "distribution": "uniform"}}}
    a, b = sp.monte_carlo(job, spec), sp.monte_carlo(job, spec)
    assert a["state"] == "ANALYTICALLY_ESTIMATED" and a["seed"] == 7 and a["failures"] == 0
    assert a["results"] == b["results"]                      # deterministic seed
    assert a["results"]["min"] < a["results"]["mean"] < a["results"]["max"]
    assert sp.worst_case_analysis(job, {})["state"] == "BLOCKED"
    wc = sp.worst_case_analysis(job, {"supply": {"min": 4.5, "max": 5.5}, "components": {"R_tolerance": 0.01, "C_tolerance": 0.1}})
    assert wc["state"] == "ANALYTICALLY_ESTIMATED" and len(wc["corners"]) == 2


def test_stress_and_datasheet_inputs_are_validated(no_external_tools):
    job = fake_job()
    assert sp.thermal_stress(job, {})["state"] == "BLOCKED"
    th = sp.thermal_stress(job, {"components": [{"ref": "U1", "power_w": 0.5, "theta_ja_c_per_w": 50, "ambient_c": 25, "max_junction_c": 40}]})
    assert th["state"] == "REVIEW" and th["components"][0]["estimated_junction_c"] == 50.0
    assert sp.derating_dashboard(job, None)["state"] == "BLOCKED"
    dr = sp.derating_dashboard(job, {"components": [{"ref": "C1", "parameter": "voltage", "stress": 5.5, "rated": 6.3, "absolute_max": 10, "unit": "V", "datasheet_revision": "rev A", "page": 3}]})
    assert dr["rows"][0]["state"] == "WARNING" and dr["rows"][0]["datasheet_revision"] == "rev A"
    assert sp.footprint_datasheet_compare(job, None)["state"] == "BLOCKED"
    fp = sp.footprint_datasheet_compare(job, {"R1": {"pin_count": 3, "pitch_mm": 10.0}})
    assert fp["footprints"][0]["state"] == "REVIEW"
    assert any(d["field"] == "pin_count" for d in fp["footprints"][0]["differences"])
    assert sp.power_on_sequence(job, None)["state"] == "BLOCKED"
    seq = sp.power_on_sequence(job, [{"rail": "+5V", "voltage_v": 5, "delay_ms": 1, "ramp_ms": 2}])
    # State depends on whether ngspice is installed: SIMULATED with it, ANALYTICALLY_ESTIMATED without.
    assert seq["state"] == ("SIMULATED" if seq["simulation"]["source"] == "ngspice" else "ANALYTICALLY_ESTIMATED")
    assert seq["total_duration_ms"] == 3.0


def test_root_cause_protocol_boot_and_power_heatmap():
    job = fake_job()
    rc = sp.root_cause_analysis(job)
    assert rc["state"] == "SUGGESTION_ONLY" and rc["clusters"]
    assert "never confirmed" in rc["note"].lower()
    pa = sp.protocol_audit(job, {})
    assert "I2C" in pa["buses"] and pa["runtime_tested"] is False
    assert any(f["kind"] == "missing_pullup" for f in pa["findings"])
    br = sp.boot_reset_analysis(job, None)
    assert br["state"] == "ANALYTICALLY_ESTIMATED"
    nrst = next(n for n in br["nets"] if n["net"] == "NRST")
    assert nrst["has_resistor"] and nrst["has_capacitor"]
    ph = sp.power_heatmap({**job, "options": {k: v for k, v in job["options"].items() if k != "net_currents"}}, 2.0)
    assert ph["state"] == "LIMITED" and ph["method"] == "qualitative_power_net_density"
    ph2 = sp.power_heatmap(job, 2.0)
    assert ph2["state"] == "ANALYTICALLY_ESTIMATED" and ph2["method"] == "declared_current_weighted"
    assert ph2["hotspots"]


def test_regression_verification_and_no_baseline():
    job = fake_job()
    assert sp.regression_verification(job, None)["state"] == "BLOCKED"
    base = fake_job()
    base["checks"][0]["findings"] = []                       # previously clean -> new finding is a regression
    r = sp.regression_verification(job, base, [{"name": "known-bad", "expect_regression": True, "expect_gate": "HOLD"}])
    assert r["state"] == "REGRESSION_FOUND" and r["regression"] is True
    assert r["fixture_checks"][0]["ok"] is True
    bad_fx = sp.regression_verification(job, base, [{"name": "mismatch", "expect_gate": "SOFTWARE CHECKS PASSED"}])
    assert bad_fx["state"] == "REGRESSION_FOUND" and bad_fx["fixture_checks"][0]["ok"] is False


def test_release_package_reuses_insights_and_has_no_source(tmp_path):
    job = fake_job()
    job["repair_txns"] = [{"id": "T-1", "status": "applied", "diff": "--- a\n+++ b\n"}]
    out = tmp_path / "release.zip"
    release.build_release_package(job, {"id": "P-1", "name": "Demo"}, tmp_path, tmp_path / "report", out)
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert {"release_info.json", "documentation.md", "passport.json", "benchmark.json",
                "findings.json", "config.json", "reviews.json", "audit.json", "hashes.json", "repairs.patch"} <= names
        assert z.read("documentation.md").decode() == insights.generate_documentation(job, {"id": "P-1", "name": "Demo"})
        passport = __import__("json").loads(z.read("passport.json"))
        assert passport["version"] == __version__
        bench = __import__("json").loads(z.read("benchmark.json"))
        assert bench["metrics"]["findings_total"] == 1
        assert "+++ b" in z.read("repairs.patch").decode()
        assert not any(n.endswith((".kicad_pcb", ".kicad_sch")) for n in names)


def test_hardcoded_choices_can_be_overridden():
    job = fake_job()
    assert job["ir_summary"]["schematic"]["symbols"][3]["value"] == "STM32"
    # MCU keyword override: no keyword matches -> no MCU identified
    no_mcu = toolkit.mcu_pin_conflicts({**job, "options": {**job["options"], "mcu_keywords": ["NOPE"]}})
    assert no_mcu["mcus"] == [] and no_mcu["mcu_keywords"] == ["NOPE"]
    # Routing advisor uses the first board copper layer instead of a hardcoded F.Cu
    ra = toolkit.routing_advisor({"ir_summary": {"board": {**job["ir_summary"]["board"], "copper_layers": ["In1.Cu", "B.Cu"]}},
                                 "checks": job["checks"]}, {})
    assert ra["state"] in ("ANALYTICALLY_ESTIMATED", "NO_CANDIDATES")
    # Drill classification threshold is editable
    d2 = toolkit.drill_intelligence({"ir_summary": {"drills": [{"file": "d.drl", "tools": {"T1": 0.6}, "hits": [{"tool": "T1", "d": 0.6}]}],
                                                        "board": {"vias": [], "pads": []}}}, via_max_diameter_mm=0.7)
    assert d2["tools"][0]["likely_class"] == "via" and d2["via_max_diameter_mm"] == 0.7


def test_api_specialist_insights_and_release(sample_zip, no_external_tools, monkeypatch):
    from pcb_sentinel.api import main as api
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "local")
    c = TestClient(api.app)
    prof = c.get("/api/profiles").json()
    assert prof["default_profile"] in prof["profiles"] and prof["default_manufacturer"] in prof["manufacturers"]
    mp = c.get("/api/manufacturer-profiles").json()
    assert "generic-2layer" in mp["built_in"]
    assert c.post("/api/manufacturer-profiles", json={"name": "generic-2layer", "profile": {}}).status_code == 400
    with open(sample_zip, "rb") as fh:
        pid = c.post("/api/projects/import", files={"file": ("DemoBoard.zip", fh, "application/zip")}).json()["project"]["id"]
    jid = c.post(f"/api/projects/{pid}/jobs", json={"profile": "Deep"}).json()["job_id"]
    for _ in range(300):
        if c.get(f"/api/jobs/{jid}").json()["job"]["status"] == "completed":
            break
        time.sleep(0.1)
    for path in ("net-classification", "net-criticality", "via-reliability", "return-path", "differential-pairs",
                 "testbench-generator", "root-cause", "power-heatmap", "search?q=GND", "review", "documentation?format=json",
                 "benchmark", "passport", "release-package"):
        r = c.get(f"/api/jobs/{jid}/{path}")
        assert r.status_code == 200, (path, r.text[:200])
    for path, body in (("copper-resistance", {"copper_thickness_mm": 0.035}), ("monte-carlo", {}),
                       ("worst-case", {}), ("power-on-sequence", {}), ("thermal-stress", {}),
                       ("footprint-datasheet", {}), ("derating", {}), ("protocol-audit", {}),
                       ("boot-reset", {}), ("regression-verification", {"baseline_job_id": jid})):
        r = c.post(f"/api/jobs/{jid}/{path}", json=body)
        assert r.status_code == 200, (path, r.text[:200])
    assert c.get(f"/api/jobs/J-missing/net-classification").status_code == 404
    doc = c.get(f"/api/jobs/{jid}/documentation?format=json").json()
    assert doc["markdown"].startswith("# PCB Sentinel design review")
