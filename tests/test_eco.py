"""F38 ECO draft between two stored runs."""
from fastapi.testclient import TestClient

from pcb_sentinel.engine import eco


def _job(jid, gate, bom, placements, nets, titles=()):
    return {
        "id": jid, "gate": gate, "profile": "Deep", "coverage": {},
        "checks": [{"check_id": "c1", "name": "C1", "state": "FAIL" if titles else "PASS",
                    "findings": [{"id": f"F-{i:08x}", "check_id": "c1", "title": t, "state": "FAIL",
                                  "severity": "ERROR", "refs": {"net": "N"}} for i, t in enumerate(titles)]}],
        "ir_summary": {
            "board": {"nets": nets},
            "bom": bom,
            "placements": placements,
        },
    }


def test_eco_lists_bom_placement_net_and_verification_changes():
    a = _job("A", "REVIEW REQUIRED",
             [{"refs": ["R1", "R2"], "value": "10k", "footprint": "R_0603", "mpn": ""},
              {"refs": ["C1"], "value": "100n", "footprint": "C_0603", "mpn": ""}],
             [{"ref": "R1", "x": 10, "y": 10, "rot": 0, "side": "F"},
              {"ref": "C1", "x": 20, "y": 10, "rot": 0, "side": "F"}],
             ["VCC", "GND"])
    b = _job("B", "HOLD",
             [{"refs": ["R1"], "value": "10k", "footprint": "R_0603", "mpn": ""},
              {"refs": ["R2"], "value": "4k7", "footprint": "R_0603", "mpn": ""},
              {"refs": ["U1"], "value": "MCU", "footprint": "QFN-32", "mpn": "X1"}],
             [{"ref": "R1", "x": 10, "y": 12, "rot": 0, "side": "F"},
              {"ref": "R2", "x": 20, "y": 10, "rot": 0, "side": "F"}],
             ["VCC", "GND", "FILT"], titles=("New short on FILT",))
    e = eco.build_eco(a, b)
    assert e["state"] == "DRAFT" and "not an approved" in e["note"]
    # BOM: C1 removed, U1 added, R2 changed value
    assert [x["ref"] for x in e["bom_changes"]["added"]] == ["U1"]
    assert [x["ref"] for x in e["bom_changes"]["removed"]] == ["C1"]
    assert [x["ref"] for x in e["bom_changes"]["changed"]] == ["R2"]
    assert e["bom_changes"]["changed"][0]["fields"] == {"value": {"before": "10k", "after": "4k7"}}
    # Placement: C1 removed, R2 added, R1 moved
    assert [x["ref"] for x in e["placement_changes"]["moved"]] == ["R1"]
    assert [x["ref"] for x in e["placement_changes"]["added"]] == ["R2"]
    assert [x["ref"] for x in e["placement_changes"]["removed"]] == ["C1"]
    assert e["net_changes"] == {"added": ["FILT"], "removed": []}
    assert e["verification_changes"]["new_findings"][0]["title"] == "New short on FILT"
    assert e["gate_transition"]["direction"] == "worse"
    ids = [c["id"] for c in e["changes"]]
    assert ids == [f"ECO-{i:03d}" for i in range(1, len(ids) + 1)]
    assert any(c["type"] == "net" and c["object"] == "FILT" for c in e["changes"])
    assert e["summary"]["total_changes"] == len(e["changes"])


def test_eco_identical_runs_has_no_changes():
    a = _job("A", "SOFTWARE CHECKS PASSED", [], [], [])
    e = eco.build_eco(a, a)
    assert e["changes"] == [] and e["summary"]["total_changes"] == 0
    assert e["warnings"]  # no stored nets / empty IR present must be warned, not hidden


def test_eco_missing_ir_is_reported_not_invented():
    a = {"id": "A", "gate": "", "checks": []}
    b = {"id": "B", "gate": "", "checks": []}
    e = eco.build_eco(a, b)
    assert e["bom_changes"] == {"added": [], "removed": [], "changed": []}
    assert any("no stored IR summary" in w for w in e["warnings"])


def test_api_eco_route():
    from pcb_sentinel.api import main as api
    jobs = {
        "J-ECO-A": _job("J-ECO-A", "REVIEW REQUIRED", [{"refs": ["R1"], "value": "10k", "footprint": "R_0603", "mpn": ""}],
                        [{"ref": "R1", "x": 1, "y": 1, "rot": 0, "side": "F"}], ["GND"]),
        "J-ECO-B": _job("J-ECO-B", "REVIEW REQUIRED", [{"refs": ["R1"], "value": "22k", "footprint": "R_0603", "mpn": ""}],
                        [{"ref": "R1", "x": 1, "y": 1, "rot": 90, "side": "F"}], ["GND"]),
    }
    for j in jobs.values():
        j["project_id"] = "P-ECO"
        j["status"] = "completed"
        j["created_at"] = "2026-01-01T00:00:00Z"
        api.STORE.save_job(j)
    c = TestClient(api.app)
    r = c.get("/api/eco", params={"a": "J-ECO-A", "b": "J-ECO-B"})
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "DRAFT" and body["summary"]["bom_changes"] == 1
    assert body["placement_changes"]["moved"][0]["ref"] == "R1"
    assert c.get("/api/eco", params={"a": "J-ECO-A", "b": "missing"}).status_code == 404
    assert c.get("/api/eco", params={"a": "missing", "b": "J-ECO-B"}).status_code == 404
