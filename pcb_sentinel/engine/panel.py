"""Panelization planner (F19): read-only preview of a multi-board panel.

The planner only computes geometry from the parsed board outline. It never edits the
uploaded board, Gerber or drill files. All numbers are previews of declared
constraints, not a fabrication approval.
"""
from __future__ import annotations

import math
from typing import Any

MAX_COUNT = 20
MAX_RAIL_MM = 20.0
MAX_GAP_MM = 20.0
MAX_PANEL_MM = 2000.0
DEFAULT_RAIL_MM = 5.0
DEFAULT_GAP_MM = 2.0
DEFAULT_FIDUCIAL_MM = 1.0
DEFAULT_TOOLING_MM = 3.2

STATE_PREVIEW = "PREVIEW"
STATE_BLOCKED = "BLOCKED"

DEFAULTS: dict[str, Any] = {
    "count_x": 1,
    "count_y": 1,
    "rail_mm": DEFAULT_RAIL_MM,
    "gap_mm": DEFAULT_GAP_MM,
    "max_panel_mm": None,
    "fiducials": True,
    "tooling_holes": True,
    "fiducial_diameter_mm": DEFAULT_FIDUCIAL_MM,
    "tooling_diameter_mm": DEFAULT_TOOLING_MM,
}


def _num(options: dict, key: str, warnings: list[str]) -> float | None:
    raw = options.get(key, DEFAULTS[key])
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ValueError(f"{key} must be a number")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if not math.isfinite(value):
        raise ValueError(f"{key} must be a finite number")
    return value


def _clamp(value: float, lo: float, hi: float, name: str, warnings: list[str]) -> float:
    if value < lo:
        raise ValueError(f"{name} must be at least {lo:g}")
    if value > hi:
        warnings.append(f"{name}={value:g} was clamped to the maximum {hi:g}.")
        return hi
    return value


def _count(options: dict, key: str, warnings: list[str]) -> int:
    raw = options.get(key, DEFAULTS[key])
    if isinstance(raw, bool):
        raise ValueError(f"{key} must be an integer")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be an integer")
    if not math.isfinite(value) or value != int(value):
        raise ValueError(f"{key} must be an integer")
    value = int(value)
    if value < 1:
        raise ValueError(f"{key} must be at least 1")
    if value > MAX_COUNT:
        warnings.append(f"{key}={value} was clamped to the maximum {MAX_COUNT}.")
        return MAX_COUNT
    return value


def _flag(options: dict, key: str) -> bool:
    raw = options.get(key, DEFAULTS[key])
    if isinstance(raw, str):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return bool(raw)


def plan_panel(board: dict | None, options: dict | None = None) -> dict:
    """Plan a panel around one board outline. Returns PREVIEW or BLOCKED (never a pass)."""
    options = dict(options or {})
    warnings: list[str] = []
    assumptions = [
        "Preview only: no board, Gerber or drill file is changed.",
        "Rails are placed on all four sides of the panel.",
        "Boards are translated only; rotation and mirrored placement are not added.",
        "Panel geometry is an estimate from the parsed board outline bounding box.",
        "This preview is not a fabrication approval.",
    ]

    count_x = _count(options, "count_x", warnings)
    count_y = _count(options, "count_y", warnings)
    rail_mm = _clamp(_num(options, "rail_mm", warnings) if options.get("rail_mm") is not None else DEFAULT_RAIL_MM,
                     0.0, MAX_RAIL_MM, "rail_mm", warnings)
    gap_mm = _clamp(_num(options, "gap_mm", warnings) if options.get("gap_mm") is not None else DEFAULT_GAP_MM,
                    0.0, MAX_GAP_MM, "gap_mm", warnings)
    max_raw = _num(options, "max_panel_mm", warnings)
    max_panel_mm = None
    if max_raw is not None:
        if max_raw <= 0:
            raise ValueError("max_panel_mm must be greater than 0")
        if max_raw > MAX_PANEL_MM:
            warnings.append(f"max_panel_mm={max_raw:g} was clamped to the maximum {MAX_PANEL_MM:g}.")
            max_raw = MAX_PANEL_MM
        max_panel_mm = max_raw
    fid_d = _clamp(_num(options, "fiducial_diameter_mm", warnings) if options.get("fiducial_diameter_mm") is not None else DEFAULT_FIDUCIAL_MM,
                   0.1, MAX_RAIL_MM, "fiducial_diameter_mm", warnings)
    tool_d = _clamp(_num(options, "tooling_diameter_mm", warnings) if options.get("tooling_diameter_mm") is not None else DEFAULT_TOOLING_MM,
                    0.1, MAX_RAIL_MM, "tooling_diameter_mm", warnings)
    fiducials_on = _flag(options, "fiducials")
    tooling_on = _flag(options, "tooling_holes")

    resolved = {
        "count_x": count_x, "count_y": count_y, "rail_mm": rail_mm, "gap_mm": gap_mm,
        "max_panel_mm": max_panel_mm, "fiducials": fiducials_on, "tooling_holes": tooling_on,
        "fiducial_diameter_mm": fid_d, "tooling_diameter_mm": tool_d,
    }

    bbox = (board or {}).get("outline_bbox") if isinstance(board, dict) else None
    if not bbox or len(bbox) != 4:
        return {
            "state": STATE_BLOCKED,
            "message": "Board outline is missing, so no panel can be planned. Add an Edge.Cuts outline and re-run verification.",
            "board": None, "panel": None, "placements": [], "fiducials": [], "tooling_holes": [],
            "utilization": None, "within_max_panel": None, "max_fit": None,
            "options": resolved, "warnings": warnings, "assumptions": assumptions,
        }
    try:
        xmin, ymin, xmax, ymax = (float(v) for v in bbox)
    except (TypeError, ValueError):
        raise ValueError("board outline_bbox must contain four numbers")
    if not all(math.isfinite(v) for v in (xmin, ymin, xmax, ymax)) or xmax <= xmin or ymax <= ymin:
        return {
            "state": STATE_BLOCKED,
            "message": "Board outline has no usable area (width or height is zero), so no panel can be planned.",
            "board": None, "panel": None, "placements": [], "fiducials": [], "tooling_holes": [],
            "utilization": None, "within_max_panel": None, "max_fit": None,
            "options": resolved, "warnings": warnings, "assumptions": assumptions,
        }

    bw, bh = xmax - xmin, ymax - ymin
    panel_w = round(2.0 * rail_mm + count_x * bw + (count_x - 1) * gap_mm, 4)
    panel_h = round(2.0 * rail_mm + count_y * bh + (count_y - 1) * gap_mm, 4)

    placements = []
    index = 0
    for row in range(count_y):
        for col in range(count_x):
            x = round(rail_mm + col * (bw + gap_mm), 4)
            y = round(rail_mm + row * (bh + gap_mm), 4)
            placements.append({
                "index": index, "row": row, "col": col,
                "x": x, "y": y, "width_mm": round(bw, 4), "height_mm": round(bh, 4),
                "offset_x": round(x - xmin, 4), "offset_y": round(y - ymin, 4),
            })
            index += 1

    fiducials = []
    if fiducials_on:
        if rail_mm > 0:
            if rail_mm < fid_d:
                warnings.append("Rail width is smaller than the fiducial diameter; fiducials will intrude into the board area.")
            cy = round(rail_mm / 2.0, 4)
            for label, fx in (("top-left", rail_mm / 2.0), ("top-center", panel_w / 2.0), ("top-right", panel_w - rail_mm / 2.0)):
                fiducials.append({"location": label, "x": round(fx, 4), "y": cy, "diameter_mm": fid_d})
        else:
            warnings.append("Fiducials need rails (rail_mm > 0); none were placed.")

    tooling_holes = []
    if tooling_on:
        if rail_mm > 0:
            if rail_mm < tool_d:
                warnings.append("Rail width is smaller than the tooling hole diameter; holes will intrude into the board area.")
            ty = round(panel_h - rail_mm / 2.0, 4)
            for label, tx in (("bottom-left", rail_mm / 2.0), ("bottom-right", panel_w - rail_mm / 2.0)):
                tooling_holes.append({"location": label, "x": round(tx, 4), "y": ty, "diameter_mm": tool_d})
        else:
            warnings.append("Tooling holes need rails (rail_mm > 0); none were placed.")

    within = None
    max_fit = None
    if max_panel_mm is not None:
        within = panel_w <= max_panel_mm and panel_h <= max_panel_mm
        if not within:
            warnings.append(
                f"Panel {panel_w:g} x {panel_h:g} mm exceeds the declared maximum of {max_panel_mm:g} mm."
            )
        fit_x = max(1, int((max_panel_mm - 2.0 * rail_mm + gap_mm) // (bw + gap_mm)))
        fit_y = max(1, int((max_panel_mm - 2.0 * rail_mm + gap_mm) // (bh + gap_mm)))
        max_fit = {"count_x": min(MAX_COUNT, fit_x), "count_y": min(MAX_COUNT, fit_y)}

    panel_area = panel_w * panel_h
    board_area = count_x * count_y * bw * bh
    utilization = round(board_area / panel_area, 4) if panel_area > 0 else None

    return {
        "state": STATE_PREVIEW,
        "message": "Panel preview computed from the parsed board outline. No files were changed.",
        "board": {"bbox": [xmin, ymin, xmax, ymax], "width_mm": round(bw, 4), "height_mm": round(bh, 4)},
        "panel": {
            "width_mm": panel_w, "height_mm": panel_h, "boards": count_x * count_y,
            "count_x": count_x, "count_y": count_y, "rail_mm": rail_mm, "gap_mm": gap_mm,
            "board_area_mm2": round(board_area, 2), "panel_area_mm2": round(panel_area, 2),
        },
        "placements": placements,
        "fiducials": fiducials,
        "tooling_holes": tooling_holes,
        "utilization": utilization,
        "within_max_panel": within,
        "max_fit": max_fit,
        "options": resolved,
        "warnings": warnings,
        "assumptions": assumptions,
    }
