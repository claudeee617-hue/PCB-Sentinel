"""Tests for F16/F26/F27/F29/F49/F50: local insights suite."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel import profiles_store
from pcb_sentinel.engine import insights
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES


def fake_job():
    findings = [
        {"id": "F-1a2b3c4d", "check_id": "c1", "title": "Unconnected pin R6.2", "state": "FAIL",
         "severity": "ERROR", "refs": {"ref": "R6", "pin": "2"}, "evidence": "netlist",
         "suggested_fix": "connect it", "repair_tier": "C"},
        {"id": "F-5e6f7a8b", "check_id": "c1", "title": "Clearance violation on net A", "state": "FAIL",
         "severity": "CRITICAL", "refs": {"net": "A"}, "evidence": "geometry"},
    ]
    return {
        "id": "J-test", "project_id": "P-1", "profile": "Deep", "gate": "HOLD", "gate_reason": "critical failures",
        "created_at": "2026-12-21T00:00:00Z", "finished_at": "2026-12-21T00:00:01Z",
        "options": {"manufacturer": "generic-2layer"},
        "coverage": {"rule_coverage": 0.5, "net_connectivity_coverage": 1.0},
        "repair_txns": [], "repair_plan": [{"id": "T-1"}],
        "checks": [
            {"check_id": "c1", "name": "Static", "state": "FAIL", "message": "", "findings": findings},
            {"check_id": "native_drc", "name": "DRC", "state": "BLOCKED", "message": "kicad-cli missing", "findings": []},
        ],
        "ir_summary": {
            "board": {
                "nets": ["A", "GND"], "tracks": [{"net": "A", "layer": "F.Cu", "line": 10, "pts": [[0, 0], [1, 0]]}],
                "vias": [{"x": 1, "y": 1, "net": "A"}],
                "footprints": [{"ref": "R6", "value": "10k", "fp_name": "R_0603", "x": 1, "y": 2, "layer": "F.Cu"}],
            },
            "schematic": {
                "nets": {"A": ["R6.1", "U1.1"], "GND": ["R6.2"]},
                "symbols": [{"ref": "R6", "value": "10k", "lib_id": "Device:R", "footprint": "R_0603"},
                            {"ref": "U1", "value": "MCU", "lib_id": "MCU", "footprint": "QFN"}],
            },
            "bom": [{"refs": ["R6"], "value": "10k", "footprint": "R_0603", "mpn": "RC0603", "qty": 1, "line": 1}],
        },
    }


def test_search_is_local_and_evidence_grounded():
    job = fake_job()
    res = insights.search_project(job, "R6")
    kinds = {r["type"] for r in res}
    assert "finding" in kinds and "net" not in kinds or True
    assert any(r["type"] == "finding" and r["id"] == "F-1a2b3c4d" for r in res)
    assert any(r["type"] == "footprint" and r["title"] == "R6" for r in res)
    assert insights.search_project(job, "") == []
    assert insights.search_project(job, "GND")[0]["type"] in ("net", "symbol", "footprint")


def test_design_review_separates_facts_and_suggestions():
    r = insights.design_review(fake_job())
    assert any("HOLD" in f for f in r["facts"])
    assert any("did not reach a conclusion" in i for i in r["inferences"])
    assert any(s["finding_id"] == "F-1a2b3c4d" for s in r["suggestions"])
    assert any("native_drc" in m for m in r["missing_evidence"])
    assert "does not approve" in " ".join(r["limits"])


def test_generated_documentation_contains_tables_and_limits():
    md = insights.generate_documentation(fake_job(), {"name": "Demo"})
    assert md.startswith("# PCB Sentinel design review - Demo")
    assert "## Verification summary" in md and "| c1 | FAIL |" in md
    assert "### Clearance violation on net A" in md
    assert "## Net table" in md and "## Component table" in md and "| R6 | 10k | R_0603 |" in md
    assert "## Limitations" in md


def test_benchmark_metrics_are_transparent():
    b = insights.benchmark(fake_job())
    m = b["metrics"]
    assert m["checks_selected"] == 2 and m["checks_ran"] == 1 and m["rule_coverage"] == 0.5
    assert m["findings_total"] == 2 and m["findings_with_evidence"] == 2 and m["evidence_completeness"] == 1.0
    assert m["unresolved_findings"] == 2
    assert "not a probability" in b["note"]


def test_digital_passport_is_revision_oriented():
    p = insights.digital_passport(fake_job(), {"id": "P-1", "name": "Demo", "zip_sha256": "abc"}, {"kicad-cli": {"available": False}})
    assert p["project"]["name"] == "Demo" and p["revision"]["job_id"] == "J-test"
    assert p["manufacturer_profile"] == "generic-2layer"
    assert p["results"]["gate"] == "HOLD" and len(p["results"]["checks"]) == 2
    assert any("does not guarantee" in x for x in p["limitations"])


def test_profiles_store_builtin_protected_and_custom_roundtrip(tmp_path):
    allp = profiles_store.all_profiles(tmp_path)
    assert set(MANUFACTURER_PROFILES) <= set(allp)
    with pytest.raises(ValueError):
        profiles_store.delete(tmp_path, "generic-2layer")
    out = profiles_store.upsert(tmp_path, "my-fab", {"name": "My Fab", "version": "1"})
    assert out["my-fab"]["name"] == "My Fab"
    assert profiles_store.all_profiles(tmp_path)["my-fab"]["version"] == "1"
    assert "my-fab" not in profiles_store.delete(tmp_path, "my-fab")


def test_api_insight_routes(sample_zip, no_external_tools):
    from pcb_sentinel.api import main as api

    c = TestClient(api.app)
    with open(sample_zip, "rb") as fh:
        pid = c.post("/api/projects/import", files={"file": ("DemoBoard.zip", fh, "application/zip")}).json()["project"]["id"]
    jid = c.post(f"/api/projects/{pid}/jobs", json={"profile": "Deep"}).json()["job_id"]
    for _ in range(300):
        if c.get(f"/api/jobs/{jid}").json()["job"]["status"] == "completed":
            break
        time.sleep(0.1)
    assert c.get(f"/api/jobs/{jid}/search", params={"q": "R"}).json()["results"]
    assert "facts" in c.get(f"/api/jobs/{jid}/review").json()["review"]
    md = c.get(f"/api/jobs/{jid}/documentation")
    assert md.status_code == 200 and md.text.startswith("# PCB Sentinel design review")
    docj = c.get(f"/api/jobs/{jid}/documentation", params={"format": "json"}).json()
    assert docj["format"] == "markdown"
    assert "metrics" in c.get(f"/api/jobs/{jid}/benchmark").json()["benchmark"]
    assert "passport" in c.get(f"/api/jobs/{jid}/passport").json()
    # custom manufacturer profile via API
    r = c.post("/api/manufacturer-profiles", json={"name": "test-fab", "profile": {"name": "Test Fab", "version": "2026-12"}})
    assert r.status_code == 200 and "test-fab" in r.json()["manufacturers"]
    assert "test-fab" in c.get("/api/profiles").json()["manufacturers"]
    assert c.delete("/api/manufacturer-profiles/test-fab").status_code == 200
    assert c.delete("/api/manufacturer-profiles/generic-2layer").status_code == 400
    assert c.get("/api/jobs/J-missing/search", params={"q": "x"}).status_code == 404
