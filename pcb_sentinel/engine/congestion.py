"""Routing congestion heatmap (F07): read-only grid density of routed copper.

The heatmap counts existing track centerline length per grid cell from the parsed board
IR. It is a geometry estimate, not a thermal or signal-integrity simulation.
"""
from __future__ import annotations

import math
from typing import Any

DEFAULT_CELL_MM = 2.0
MIN_CELL_MM = 0.5
MAX_CELL_MM = 10.0
MAX_CELLS = 4000
TOP_N = 10
STATE = "ANALYTICALLY_ESTIMATED"
EVIDENCE_TYPE = "analytically_estimated"


def _cell_mm(options: dict, warnings: list[str]) -> float:
    raw = options.get("cell_mm", DEFAULT_CELL_MM)
    if raw is None or raw == "":
        return DEFAULT_CELL_MM
    if isinstance(raw, bool):
        raise ValueError("cell_mm must be a number")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError("cell_mm must be a number")
    if not math.isfinite(value):
        raise ValueError("cell_mm must be a finite number")
    if value <= 0:
        raise ValueError("cell_mm must be greater than 0")
    if value < MIN_CELL_MM:
        warnings.append(f"cell_mm={value:g} was clamped to the minimum {MIN_CELL_MM:g}.")
        return MIN_CELL_MM
    if value > MAX_CELL_MM:
        warnings.append(f"cell_mm={value:g} was clamped to the maximum {MAX_CELL_MM:g}.")
        return MAX_CELL_MM
    return value


def compute_heatmap(board: dict | None, options: dict | None = None) -> dict:
    """Build a routing-congestion grid from one stored board IR summary."""
    options = dict(options or {})
    warnings: list[str] = []
    assumptions = [
        "Congestion is the track centerline length per grid cell, computed from the parsed board outline.",
        "Via and pad counts are reported separately and are not part of the density value.",
        "This is a geometry estimate, not a thermal, timing or signal-integrity simulation.",
        "Heatmap values are relative to the same board grid and cannot be compared across different cell sizes.",
    ]
    cell_mm = _cell_mm(options, warnings)

    bbox = (board or {}).get("outline_bbox") if isinstance(board, dict) else None
    if not bbox or len(bbox) != 4:
        return {
            "state": "BLOCKED", "evidence_type": EVIDENCE_TYPE,
            "message": "Board outline is missing, so no congestion grid can be built.",
            "grid": None, "hotspots": [], "layers": [], "warnings": warnings, "assumptions": assumptions,
        }
    try:
        xmin, ymin, xmax, ymax = (float(v) for v in bbox)
    except (TypeError, ValueError):
        raise ValueError("board outline_bbox must contain four numbers")
    if not all(math.isfinite(v) for v in (xmin, ymin, xmax, ymax)) or xmax <= xmin or ymax <= ymin:
        return {
            "state": "BLOCKED", "evidence_type": EVIDENCE_TYPE,
            "message": "Board outline has no usable area, so no congestion grid can be built.",
            "grid": None, "hotspots": [], "layers": [], "warnings": warnings, "assumptions": assumptions,
        }

    tracks = [t for t in ((board or {}).get("tracks") or []) if isinstance(t, dict)]
    if not tracks:
        return {
            "state": "BLOCKED", "evidence_type": EVIDENCE_TYPE,
            "message": "No routed tracks are present in the board IR, so there is no routing congestion to estimate.",
            "grid": None, "hotspots": [], "layers": [], "warnings": warnings, "assumptions": assumptions,
        }

    bw, bh = xmax - xmin, ymax - ymin
    cols = max(1, math.ceil(bw / cell_mm))
    rows = max(1, math.ceil(bh / cell_mm))
    if cols * rows > MAX_CELLS:
        original_cell = cell_mm
        while cols * rows > MAX_CELLS:
            cell_mm *= 1.05
            cols = max(1, math.ceil(bw / cell_mm))
            rows = max(1, math.ceil(bh / cell_mm))
        warnings.append(f"cell_mm was increased from {original_cell:g} to {cell_mm:.3g} to keep the grid at or below {MAX_CELLS} cells.")

    density = [[0.0] * cols for _ in range(rows)]
    vias = [[0] * cols for _ in range(rows)]
    pads = [[0] * cols for _ in range(rows)]
    layers_seen: set[str] = set()

    def cell_of(x: float, y: float) -> tuple[int, int]:
        c = min(cols - 1, max(0, int((x - xmin) / cell_mm)))
        r = min(rows - 1, max(0, int((y - ymin) / cell_mm)))
        return r, c

    for t in tracks:
        pts = t.get("pts") or []
        if len(pts) < 2:
            continue
        layer = str(t.get("layer") or "")
        if layer:
            layers_seen.add(layer)
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            try:
                x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
            except (TypeError, ValueError):
                continue
            length = math.hypot(x2 - x1, y2 - y1)
            if length <= 0:
                continue
            # sample along the segment so long tracks spread across the cells they cross
            steps = max(1, int(math.ceil(length / (cell_mm * 0.25))))
            piece = length / steps
            for i in range(steps):
                f = (i + 0.5) / steps
                r, c = cell_of(x1 + (x2 - x1) * f, y1 + (y2 - y1) * f)
                density[r][c] += piece

    for v in (board or {}).get("vias") or []:
        if isinstance(v, dict) and v.get("x") is not None and v.get("y") is not None:
            try:
                r, c = cell_of(float(v["x"]), float(v["y"]))
            except (TypeError, ValueError):
                continue
            vias[r][c] += 1
    for p in (board or {}).get("pads") or []:
        if isinstance(p, dict) and p.get("x") is not None and p.get("y") is not None:
            try:
                r, c = cell_of(float(p["x"]), float(p["y"]))
            except (TypeError, ValueError):
                continue
            pads[r][c] += 1

    cell_area = cell_mm * cell_mm
    values = [[round(v / cell_area, 3) for v in row] for row in density]
    nonzero = [v for row in values for v in row if v > 0]
    if not nonzero:
        return {
            "state": "BLOCKED", "evidence_type": EVIDENCE_TYPE,
            "message": "No track geometry could be placed on the board grid, so no congestion estimate is available.",
            "grid": None, "hotspots": [], "layers": [], "warnings": warnings, "assumptions": assumptions,
        }

    hotspots = []
    for r in range(rows):
        for c in range(cols):
            if values[r][c] <= 0:
                continue
            hotspots.append({
                "x_mm": round(xmin + (c + 0.5) * cell_mm, 3),
                "y_mm": round(ymin + (r + 0.5) * cell_mm, 3),
                "row": r, "col": c,
                "density_mm_per_mm2": values[r][c],
                "vias": vias[r][c], "pads": pads[r][c],
            })
    hotspots.sort(key=lambda h: (-h["density_mm_per_mm2"], h["row"], h["col"]))

    return {
        "state": STATE,
        "evidence_type": EVIDENCE_TYPE,
        "message": "Routing density estimated from existing track geometry. Read-only preview; no file was changed.",
        "grid": {
            "cols": cols, "rows": rows, "cell_mm": round(cell_mm, 4),
            "origin": [round(xmin, 4), round(ymin, 4)],
            "width_mm": round(bw, 4), "height_mm": round(bh, 4),
            "values": values,
        },
        "hotspots": hotspots[:TOP_N],
        "max_density_mm_per_mm2": max(nonzero),
        "mean_density_mm_per_mm2": round(sum(nonzero) / (cols * rows), 4),
        "layers": sorted(layers_seen),
        "warnings": warnings,
        "assumptions": assumptions,
    }
