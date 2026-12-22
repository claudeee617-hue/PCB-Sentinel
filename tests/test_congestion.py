"""F07 routing congestion heatmap."""
import copy

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel.engine import congestion


def _board(tracks=None, vias=None, pads=None, bbox=(0.0, 0.0, 10.0, 10.0)):
    return {
        "outline_bbox": list(bbox),
        "tracks": tracks if tracks is not None else [
            {"pts": [[1.0, 1.0], [9.0, 1.0]], "width": 0.25, "layer": "F.Cu", "net": "VCC"},
        ],
        "vias": vias or [],
        "pads": pads or [],
    }


def test_heatmap_grid_density_and_hotspot():
    b = _board(
        tracks=[
            {"pts": [[0.5, 0.5], [4.5, 0.5]], "width": 0.25, "layer": "F.Cu"},
            {"pts": [[0.5, 0.5], [0.5, 4.5]], "width": 0.25, "layer": "B.Cu"},
            {"pts": [[6.0, 6.0], [8.0, 6.0]], "width": 0.25, "layer": "F.Cu"},
        ],
        vias=[{"x": 0.5, "y": 0.5, "size": 0.8, "drill": 0.4}],
        pads=[{"x": 6.1, "y": 6.1}, {"x": 6.2, "y": 6.2}],
    )
    before = copy.deepcopy(b)
    h = congestion.compute_heatmap(b, {"cell_mm": 2.0})
    assert h["state"] == "ANALYTICALLY_ESTIMATED"
    assert h["evidence_type"] == "analytically_estimated"
    g = h["grid"]
    assert (g["cols"], g["rows"], g["cell_mm"]) == (5, 5, 2.0)
    # cell (row 0, col 0) spans 0..2 mm: 1.5 mm horizontal + 1.5 mm vertical = 3 mm / 4 mm2 = 0.75
    assert g["values"][0][0] == 0.75
    # right-hand track near (7, 6) lands in row 3, col 3
    assert g["values"][3][3] == 0.5
    assert h["hotspots"][0]["row"] == 0 and h["hotspots"][0]["col"] == 0
    assert h["hotspots"][0]["vias"] == 1
    assert len(h["hotspots"]) == sum(1 for row in g["values"] for v in row if v > 0) <= congestion.TOP_N
    assert h["layers"] == ["B.Cu", "F.Cu"]
    assert b == before                                                     # input is not mutated
    assert h["max_density_mm_per_mm2"] == 0.75
    assert any("geometry estimate" in a for a in h["assumptions"])


def test_heatmap_missing_outline_or_tracks_is_blocked():
    for b in (None, {}, {"outline_bbox": None, "tracks": []},
              _board(tracks=[]), _board(bbox=(5, 5, 5, 10))):
        h = congestion.compute_heatmap(b)
        assert h["state"] == "BLOCKED" and h["grid"] is None and h["hotspots"] == []
        assert h["message"]


def test_heatmap_cell_limits_and_errors():
    b = _board(bbox=(0, 0, 100, 100))
    small = congestion.compute_heatmap(b, {"cell_mm": 0.01})
    assert small["grid"]["cell_mm"] == congestion.MIN_CELL_MM or small["grid"]["cell_mm"] >= congestion.MIN_CELL_MM
    assert any("clamped" in w for w in small["warnings"])
    assert small["grid"]["cols"] * small["grid"]["rows"] <= congestion.MAX_CELLS
    big = congestion.compute_heatmap(b, {"cell_mm": 99})
    assert big["grid"]["cell_mm"] == congestion.MAX_CELL_MM
    assert any("clamped" in w for w in big["warnings"])
    for bad in (0, -1, float("nan"), "x", True):
        with pytest.raises(ValueError):
            congestion.compute_heatmap(b, {"cell_mm": bad})


def test_api_congestion_route():
    from pcb_sentinel.api import main as api
    job_id = "J-CONGEST-TEST"
    api.STORE.save_job({"id": job_id, "project_id": "P-CONGEST", "profile": "Deep", "status": "completed",
                        "created_at": "2026-01-01T00:00:00Z", "checks": [],
                        "ir_summary": {"board": _board()}})
    c = TestClient(api.app)
    r = c.get(f"/api/jobs/{job_id}/congestion", params={"cell_mm": 2})
    assert r.status_code == 200
    body = r.json()["congestion"]
    assert body["state"] == "ANALYTICALLY_ESTIMATED" and body["grid"]["cols"] == 5
    assert c.get(f"/api/jobs/{job_id}/congestion", params={"cell_mm": 0}).status_code == 400
    assert c.get("/api/jobs/J-MISSING/congestion").status_code == 404
    api.STORE.save_job({"id": "J-CONGEST-EMPTY", "project_id": "P-CONGEST", "profile": "Deep", "status": "completed",
                        "created_at": "2026-01-01T00:00:00Z", "checks": [], "ir_summary": {"board": _board(tracks=[])}})
    blocked = c.get("/api/jobs/J-CONGEST-EMPTY/congestion").json()["congestion"]
    assert blocked["state"] == "BLOCKED" and blocked["grid"] is None
