"""F19 panelization planner: geometry, limits, BLOCKED state and read-only API."""
import copy

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel.engine import panel


BOARD = {"outline_bbox": [0.0, 0.0, 50.0, 30.0], "outline": [{"kind": "line", "pts": [[0, 0], [50, 0]]}]}


def test_panel_geometry_and_placements():
    board_before = copy.deepcopy(BOARD)
    p = panel.plan_panel(BOARD, {"count_x": 2, "count_y": 2, "rail_mm": 5, "gap_mm": 2})
    assert p["state"] == "PREVIEW"
    # 2*5 + 2*50 + 1*2 = 112; 2*5 + 2*30 + 1*2 = 72
    assert p["panel"]["width_mm"] == 112.0 and p["panel"]["height_mm"] == 72.0
    assert len(p["placements"]) == 4 and [x["index"] for x in p["placements"]] == [0, 1, 2, 3]
    first, last = p["placements"][0], p["placements"][-1]
    assert (first["x"], first["y"]) == (5.0, 5.0) and (first["offset_x"], first["offset_y"]) == (5.0, 5.0)
    assert (last["x"], last["y"]) == (57.0, 37.0) and (last["offset_x"], last["offset_y"]) == (57.0, 37.0)
    assert p["utilization"] == round((4 * 50 * 30) / (112 * 72), 4)
    assert p["within_max_panel"] is None and p["max_fit"] is None
    assert BOARD == board_before                         # original board data is not modified
    assert any("Preview only" in a for a in p["assumptions"])


def test_panel_scales_original_board_coordinates():
    p = panel.plan_panel({"outline_bbox": [-10.0, 20.0, 40.0, 50.0]}, {"count_x": 2, "count_y": 1, "rail_mm": 0, "gap_mm": 1})
    assert p["panel"]["width_mm"] == 101.0 and p["panel"]["height_mm"] == 30.0
    second = p["placements"][1]
    assert second["x"] == 51.0
    assert second["offset_x"] == 61.0 and second["offset_y"] == -20.0   # maps original bbox into the cell


def test_panel_missing_or_empty_outline_is_blocked():
    for board in (None, {}, {"outline_bbox": None}, {"outline_bbox": [10, 10, 10, 20]}):
        p = panel.plan_panel(board, {"count_x": 2, "count_y": 2})
        assert p["state"] == "BLOCKED" and p["placements"] == [] and p["panel"] is None
        assert p["message"]


def test_panel_max_size_warning_and_fit():
    p = panel.plan_panel(BOARD, {"count_x": 4, "count_y": 2, "rail_mm": 5, "gap_mm": 2, "max_panel_mm": 200})
    assert p["within_max_panel"] is False
    assert any("exceeds" in w for w in p["warnings"])
    # fit: floor((200 - 10 + 2) / (50 + 2)) = 3, floor(192 / 32) = 6
    assert p["max_fit"] == {"count_x": 3, "count_y": 6}
    ok = panel.plan_panel(BOARD, {"count_x": 2, "count_y": 2, "rail_mm": 5, "gap_mm": 2, "max_panel_mm": 200})
    assert ok["within_max_panel"] is True and not any("exceeds" in w for w in ok["warnings"])


def test_panel_clamps_and_rejects_bad_values():
    p = panel.plan_panel(BOARD, {"count_x": 999, "count_y": 1, "rail_mm": 99, "gap_mm": 99})
    assert p["options"]["count_x"] == panel.MAX_COUNT
    assert p["options"]["rail_mm"] == panel.MAX_RAIL_MM and p["options"]["gap_mm"] == panel.MAX_GAP_MM
    assert any("clamped" in w for w in p["warnings"])
    for bad in ({"count_x": 0}, {"count_y": -2}, {"count_x": 1.5}, {"count_x": "two"},
                {"rail_mm": -1}, {"gap_mm": float("nan")}, {"max_panel_mm": 0}):
        with pytest.raises(ValueError):
            panel.plan_panel(BOARD, bad)


def test_panel_fiducials_and_tooling():
    p = panel.plan_panel(BOARD, {"count_x": 1, "count_y": 1, "rail_mm": 5, "gap_mm": 2})
    assert [f["location"] for f in p["fiducials"]] == ["top-left", "top-center", "top-right"]
    assert all(f["y"] == 2.5 and f["diameter_mm"] == 1.0 for f in p["fiducials"])
    assert [t["location"] for t in p["tooling_holes"]] == ["bottom-left", "bottom-right"]
    assert all(t["y"] == 37.5 and t["diameter_mm"] == 3.2 for t in p["tooling_holes"])
    no_rails = panel.plan_panel(BOARD, {"rail_mm": 0, "gap_mm": 0})
    assert no_rails["fiducials"] == [] and no_rails["tooling_holes"] == []
    assert any("need rails" in w for w in no_rails["warnings"])
    off = panel.plan_panel(BOARD, {"fiducials": False, "tooling_holes": False})
    assert off["fiducials"] == [] and off["tooling_holes"] == []
    small = panel.plan_panel(BOARD, {"rail_mm": 2, "tooling_diameter_mm": 3.2})
    assert any("smaller than the tooling hole diameter" in w for w in small["warnings"])


def test_api_panelization_route():
    from pcb_sentinel.api import main as api
    job_id = "J-PANEL-TEST"
    api.STORE.save_job({"id": job_id, "project_id": "P-PANEL", "profile": "Deep", "status": "completed",
                        "created_at": "2026-01-01T00:00:00Z", "checks": [],
                        "ir_summary": {"board": BOARD}})
    c = TestClient(api.app)
    r = c.get(f"/api/jobs/{job_id}/panelization", params={"count_x": 2, "count_y": 2, "rail_mm": 5, "gap_mm": 2})
    assert r.status_code == 200
    body = r.json()["panelization"]
    assert body["state"] == "PREVIEW" and body["panel"]["boards"] == 4
    assert c.get(f"/api/jobs/{job_id}/panelization", params={"count_x": 0}).status_code == 400
    assert c.get(f"/api/jobs/{job_id}/panelization", params={"count_x": 100}).json()["panelization"]["options"]["count_x"] == panel.MAX_COUNT
    assert c.get(f"/api/jobs/{job_id}/panelization", params={"rail_mm": -1}).status_code == 400
    assert c.get("/api/jobs/J-MISSING/panelization").status_code == 404
    api.STORE.save_job({"id": "J-PANEL-NOOUTLINE", "project_id": "P-PANEL", "profile": "Deep", "status": "completed",
                        "created_at": "2026-01-01T00:00:00Z", "checks": [], "ir_summary": {"board": {}}})
    blocked = c.get("/api/jobs/J-PANEL-NOOUTLINE/panelization").json()["panelization"]
    assert blocked["state"] == "BLOCKED" and blocked["panel"] is None
