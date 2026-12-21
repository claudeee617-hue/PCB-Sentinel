"""Tests for F06/F09/F10/F17/F18/F20/F21/F22/F23/F30/F31/F32/F35/F36/F37/F39/F40/F41/F42/F43/F45/F46/F48."""
from __future__ import annotations

import json
import time
import zipfile

import pytest

from fastapi.testclient import TestClient

from pcb_sentinel.engine import toolkit as tk


def board_job():
    board = {
        "copper_layers": ["F.Cu", "B.Cu"], "thickness": 1.6,
        "outline_bbox": [0, 0, 20, 10],
        "tracks": [
            {"net": "A", "layer": "F.Cu", "pts": [[0, 0], [5, 0]], "width": 0.25},
            {"net": "A", "layer": "F.Cu", "pts": [[5, 0], [5, 5], [10, 5]], "width": 0.25},
            {"net": "GND", "layer": "B.Cu", "pts": [[0, 0], [10, 0]], "width": 0.5},
            {"net": "GND", "layer": "B.Cu", "pts": [[0, 0], [10, 0]], "width": 0.5},
        ],
        "vias": [{"x": 1, "y": 1, "net": "A"}],
        "pads": [
            {"ref": "R1", "number": "1", "x": 0, "y": 0, "net": "A", "layers": ["F.Cu"], "drill": 0},
            {"ref": "R1", "number": "2", "x": 10, "y": 5, "net": "A", "layers": ["F.Cu"], "drill": 0},
            {"ref": "R2", "number": "1", "x": 2, "y": 8, "net": "B", "layers": ["F.Cu"], "drill": 0.8},
            {"ref": "R2", "number": "2", "x": 4, "y": 8, "net": "GND", "layers": ["F.Cu"], "drill": 0.8},
            {"ref": "R3", "number": "1", "x": 6, "y": 8, "net": "B", "layers": ["F.Cu"], "drill": 0},
        ],
        "footprints": [
            {"ref": "R1", "value": "10k", "fp_name": "R_0603", "x": 1, "y": 1, "rot": 0, "side": "top", "courtyard": [0, 0, 2, 2], "models": [{"path": "r.wrl", "exists": True}]},
            {"ref": "R2", "value": "1k", "fp_name": "R_0805", "x": 3, "y": 8, "rot": 90, "side": "top", "courtyard": None, "models": []},
            {"ref": "D1", "value": "LED RED", "fp_name": "LED_0603", "x": 6, "y": 8, "rot": 0, "side": "bottom", "models": []},
        ],
        "zones": [{"net": "GND", "layers": ["B.Cu"]}],
        "nets": ["A", "B", "GND"],
    }
    sch = {
        "nets": {"A": ["R1.1", "R1.2"], "B": ["R2.1", "U1.1"], "GND": ["R2.2", "U1.1"]},
        "symbols": [
            {"ref": "R1", "value": "10k", "lib_id": "Device:R", "footprint": "R_0603", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}]},
            {"ref": "R2", "value": "1k", "lib_id": "Device:R", "footprint": "R_0805", "pins": [{"number": "1", "name": "1"}, {"number": "2", "name": "2"}]},
            {"ref": "U1", "value": "STM32", "lib_id": "MCU_STM32", "footprint": "QFN", "pins": [{"number": "1", "name": "PA0"}, {"number": "2", "name": "PA1"}]},
        ],
    }
    return {
        "id": "J-tk", "project_id": "P-1", "profile": "Deep", "gate": "HOLD", "status": "completed",
        "created_at": "2026-12-21T00:00:00Z", "checks": [
            {"check_id": "connectivity", "name": "Connectivity", "state": "FAIL", "message": "", "findings": [
                {"id": "F-1", "check_id": "connectivity", "title": "Unconnected pin R2.1", "state": "FAIL", "severity": "ERROR",
                 "category": "connectivity", "refs": {"ref": "R2", "pin": "1", "net": "B"}},
                {"id": "F-2", "check_id": "connectivity", "title": "Unrouted net B", "state": "FAIL", "severity": "ERROR",
                 "category": "connectivity", "refs": {"net": "B"}},
            ]},
            {"check_id": "gerber_vs_pcb", "name": "Gerber vs PCB", "state": "WARNING", "message": "", "findings": [
                {"id": "F-3", "check_id": "gerber_vs_pcb", "title": "Gerber extents differ", "state": "WARNING", "severity": "WARNING", "refs": {}}]},
        ],
        "ir_summary": {
            "board": board, "schematic": sch,
            "bom": [
                {"refs": ["R1"], "value": "10k", "footprint": "R_0603", "mpn": "RC0603", "qty": 1, "line": 1},
                {"refs": ["R2"], "value": "1k", "footprint": "R_0603", "mpn": "", "qty": 1, "line": 2},
                {"refs": ["R9"], "value": "10k", "footprint": "R_0603", "mpn": "RC0603-ALT", "qty": 1, "line": 3},
            ],
            "gerbers": [
                {"file": "top.gtl", "layer": "F.Cu", "ambiguous": False, "extents": [0, 0, 20, 10]},
                {"file": "bot.gbl", "layer": "B.Cu", "ambiguous": False, "extents": [0, 0, 18, 10]},
                {"file": "mystery.gbr", "layer": None, "ambiguous": True, "extents": None},
            ],
            "drills": [{"file": "d.drl", "tools": {"T1": 0.3, "T2": 0.8}, "hits": [
                {"x": 1, "y": 1, "d": 0.3, "tool": "T1"}, {"x": 2, "y": 8, "d": 0.8, "tool": "T2"}]}],
        },
    }


def test_routing_advisor_suggests_without_editing():
    j = board_job()
    before = json.dumps(j, sort_keys=True)
    r = tk.routing_advisor(j)
    assert r["state"] == "ANALYTICALLY_ESTIMATED" and r["advisory_only"]
    s = r["suggestions"][0]
    assert s["state"] == "CANDIDATE_ONLY" and len(s["candidates"]) == 2
    assert s["candidates"][0]["pts"][0] == [2.0, 8.0]
    assert json.dumps(j, sort_keys=True) == before
    assert tk.routing_advisor({"ir_summary": {}})["state"] == "BLOCKED"


def test_trace_optimizer_finds_detour_and_duplicate():
    r = tk.trace_optimizer(board_job())
    assert r["state"] == "ANALYTICALLY_ESTIMATED"
    assert any(s["net"] == "A" and s["possible_saving_mm"] > 0 for s in r["suggestions"])
    assert any(d["count"] == 2 and d["layer"] == "B.Cu" for d in r["duplicate_tracks"])
    assert tk.trace_optimizer({"ir_summary": {"board": {}}})["state"] == "BLOCKED"


def test_unrouted_recovery_groups_and_orders():
    r = tk.unrouted_recovery(board_job())
    assert r["state"] == "ANALYTICALLY_ESTIMATED" and r["groups"]
    assert "B" in r["suggested_order"] or "connectivity" in r["suggested_order"]
    assert tk.unrouted_recovery({"ir_summary": {}})["state"] == "BLOCKED"


def test_gerber_compare_and_drill_intelligence():
    g = tk.gerber_compare(board_job())
    assert g["state"] == "MISMATCH" and g["ambiguous_files"] == ["mystery.gbr"]
    assert any(s["file"] == "bot.gbl" for s in g["stale_or_mismatched_extents"])
    d = tk.drill_intelligence(board_job())
    assert d["hole_hits"] == 2 and d["pcb_vias"] == 1 and d["pcb_pad_holes"] == 2
    by_tool = {t["tool"]: t for t in d["tools"]}
    assert by_tool["T1"]["likely_class"] == "via" and by_tool["T2"]["likely_class"] == "component_or_mechanical"
    assert tk.gerber_compare({"ir_summary": {}})["state"] == "BLOCKED"
    assert tk.drill_intelligence({"ir_summary": {}})["state"] == "BLOCKED"


def test_assembly_component_risk_and_mcu_conflicts():
    a = tk.assembly_feasibility(board_job())
    assert a["footprints"] == 3 and a["with_3d_model"] == 1 and a["without_courtyard"] == ["R2", "D1"]
    assert a["not_tested"]  # polarity / 3D honesty
    c = tk.component_risk(board_job())
    kinds = {i["kind"] for i in c["indicators"]}
    assert "missing_mpn" in kinds and "inconsistent_footprint" in kinds and "ambiguous_identity" in kinds
    assert "not counterfeit claims" in c["message"]
    m = tk.mcu_pin_conflicts(board_job())
    assert m["mcus"][0]["ref"] == "U1"
    assert any(cf["pin"] == "U1.1" and set(cf["nets"]) == {"B", "GND"} for cf in m["conflicts"])
    assert any(p["pin"] == "2" for p in m["pins_without_net"])


def test_firmware_integration_and_traceability_are_honest():
    assert tk.firmware_integration(board_job(), None)["state"] == "BLOCKED"
    fw = tk.firmware_integration(board_job(), {"build_status": "pass", "version": "1.2.3", "artifacts": ["fw.bin"]})
    assert fw["state"] == "INTEGRATED_METADATA_ONLY" and fw["firmware"]["built_ok"] is True
    assert tk.hardware_firmware_trace(board_job(), None)["state"] == "BLOCKED"
    tr = tk.hardware_firmware_trace(board_job(), {"PA0": "B", "PA1": "NOPE"})
    assert tr["state"] == "GAPS_FOUND" and tr["gaps"][0]["firmware_net"] == "NOPE"


def test_stack_3d_exploded_signal_animation():
    s = tk.layer_stack(board_job())
    names = [l["name"] for l in s["layers"]]
    assert "F.Cu" in names and "B.Cu" in names and s["board_thickness_mm"] == 1.6
    c3 = tk.component_3d(board_job())
    assert c3["with_model"] == 1 and len(c3["components"]) == 3
    ex = tk.exploded_assembly(board_job())
    assert ex["state"] == "ILLUSTRATIVE_ONLY" and [i["ref"] for i in ex["items"]][0] == "D1"
    sa = tk.signal_animation(board_job(), "A")
    assert sa["state"] == "ILLUSTRATIVE_ONLY" and sa["illustrative_only"] and len(sa["path"]) >= 3
    assert tk.signal_animation(board_job(), "missing")["state"] == "NOT_FOUND"
    assert tk.signal_animation({"ir_summary": {}}, "A")["state"] == "BLOCKED"


def test_lifecycle_requires_source_and_alternatives_never_auto_substitute(tmp_path):
    with pytest.raises(ValueError):
        tk.lifecycle_set(tmp_path, "RC0603", "active", "")
    with pytest.raises(ValueError):
        tk.lifecycle_set(tmp_path, "RC0603", "bogus", "datasheet rev A")
    out = tk.lifecycle_set(tmp_path, "RC0603", "active", "datasheet rev A, 2026-12", "A")
    assert out["records"]["RC0603"]["status"] == "active"
    assert tk.lifecycle_list(tmp_path)["records"]["RC0603"]["source"].startswith("datasheet")
    alt = tk.alternatives({"mpn": "RC0603", "package": "0603", "footprint": "R_0603", "tolerance": "1%"},
                          [{"mpn": "RC0603-2", "package": "0603", "footprint": "R_0603", "tolerance": "5%"}])
    assert alt["state"] == "COMPARISON_ONLY" and alt["auto_substitute"] is False
    assert alt["candidates"][0]["compatible_fields"] is False
    assert any(d["field"] == "tolerance" for d in alt["candidates"][0]["differences"])
    assert tk.alternatives({"mpn": "x"}, None)["state"] == "BLOCKED"


def test_quote_prep_release_notes_assignments_audit(tmp_path):
    q = tk.quote_prep(board_job())
    assert q["state"] == "NEEDS_MPN" and q["missing_mpn"] == ["R2"]
    assert "mpn" in q["csv"].splitlines()[0] and "No prices are fetched" in q["message"]
    assert tk.quote_prep({"ir_summary": {}})["state"] == "BLOCKED"
    rows = tk.review_add(tmp_path, "J-1", "alice", "request_changes", "Fix R2")
    assert rows[0]["author"] == "alice" and rows[0]["verdict"] == "request_changes"
    with pytest.raises(ValueError):
        tk.review_add(tmp_path, "J-1", "", "approve")
    a = tk.assignment_set(tmp_path, "J-1", "F-1", "bob", "in_progress", "working")
    assert a["F-1"]["assignee"] == "bob"
    with pytest.raises(ValueError):
        tk.assignment_set(tmp_path, "J-1", "F-1", "bob", "bogus")
    log = tk.audit_list(tmp_path, "J-1")
    assert log["chain_valid"] and [e["action"] for e in log["entries"]] == ["review", "assignment"]
    # tamper detection
    p = tmp_path / "audit" / "J-1.jsonl"
    lines = p.read_text().splitlines()
    first = json.loads(lines[0]); first["actor"] = "mallory"; lines[0] = json.dumps(first); p.write_text("\n".join(lines) + "\n")
    assert tk.audit_list(tmp_path, "J-1")["chain_valid"] is False


def test_revision_timeline_and_voice():
    jobs = [{"id": "J-2", "status": "completed", "profile": "Quick", "gate": "HOLD", "created_at": "2026-02-01T00:00:00Z",
             "progress": {"finding_counts": {"FAIL": 3, "WARNING": 1}}},
            {"id": "J-1", "status": "completed", "profile": "Quick", "gate": "REVIEW REQUIRED", "created_at": "2026-01-01T00:00:00Z",
             "progress": {"finding_counts": {"FAIL": 1, "WARNING": 1}}}]
    t = tk.revision_timeline(jobs)
    assert [x["job_id"] for x in t["timeline"]] == ["J-1", "J-2"]
    assert t["timeline"][1]["delta_from_previous"]["FAIL"] == 2 and t["timeline"][1]["gate_changed"] is True
    v = tk.voice_command(board_job(), "search R2")
    assert v["state"] == "OK" and v["command"] == "search" and v["results"]


def test_api_toolkit_routes(sample_zip, no_external_tools, monkeypatch):
    from pcb_sentinel.api import main as api

    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "local")
    c = TestClient(api.app)
    with open(sample_zip, "rb") as fh:
        pid = c.post("/api/projects/import", files={"file": ("DemoBoard.zip", fh, "application/zip")}).json()["project"]["id"]
    jid = c.post(f"/api/projects/{pid}/jobs", json={"profile": "Deep"}).json()["job_id"]
    for _ in range(300):
        if c.get(f"/api/jobs/{jid}").json()["job"]["status"] == "completed":
            break
        time.sleep(0.1)
    for path in ("routing-advisor", "trace-optimizer", "unrouted-recovery", "gerber-compare", "drill-intelligence",
                 "assembly-feasibility", "component-risk", "mcu-pin-conflicts", "stack", "models3d", "exploded",
                 "signal-animation?net=GND", "quote-prep"):
        r = c.get(f"/api/jobs/{jid}/{path}")
        assert r.status_code == 200, (path, r.text)
    assert c.post(f"/api/jobs/{jid}/firmware", json={"firmware": None}).json()["firmware"]["state"] == "BLOCKED"
    assert c.post(f"/api/jobs/{jid}/firmware-trace", json={"pinmap": None}).json()["firmware_trace"]["state"] == "BLOCKED"
    assert c.get(f"/api/projects/{pid}/timeline").json()["timeline"]["timeline"]
    assert c.post(f"/api/jobs/{jid}/reviews", json={"author": "a", "verdict": "approve", "comment": "ok"}).status_code == 200
    assert c.post(f"/api/jobs/{jid}/assignments", json={"finding_id": "F-x", "assignee": "bob"}).status_code == 200
    assert len(c.get(f"/api/jobs/{jid}/reviews").json()["reviews"]) == 1
    assert c.get(f"/api/jobs/{jid}/assignments").json()["assignments"]["F-x"]["assignee"] == "bob"
    assert c.get(f"/api/jobs/{jid}/audit").json()["audit"]["chain_valid"] is True
    assert c.post("/api/lifecycle", json={"mpn": "X1", "status": "active", "source": "datasheet rev 1"}).status_code == 200
    assert "X1" in c.get("/api/lifecycle").json()["records"]
    assert c.post("/api/alternatives", json={"target": {"mpn": "a"}, "candidates": [{"mpn": "b"}]}).json()["alternatives"]["auto_substitute"] is False
    assert c.post(f"/api/jobs/{jid}/voice", json={"text": "Why is this HOLD?"}).json()["voice"]["state"] == "OK"
    rp = c.get(f"/api/jobs/{jid}/release-package")
    assert rp.status_code == 200 and rp.content[:2] == b"PK"
    import io
    with zipfile.ZipFile(io.BytesIO(rp.content)) as z:
        names = z.namelist()
        assert "release_info.json" in names and "documentation.md" in names and "passport.json" in names
        assert not any(n.endswith(".kicad_pcb") for n in names)
    assert c.get("/api/jobs/J-missing/stack").status_code == 404
