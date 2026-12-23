"""2D geometry helpers and spatial index for copper/clearance analysis."""
from __future__ import annotations

import math


def point_seg_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-15:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / l2
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _orient(ax, ay, bx, by, cx, cy) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def segments_intersect(a, b, c, d) -> bool:
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    o1 = _orient(ax, ay, bx, by, cx, cy)
    o2 = _orient(ax, ay, bx, by, dx, dy)
    o3 = _orient(cx, cy, dx, dy, ax, ay)
    o4 = _orient(cx, cy, dx, dy, bx, by)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return True
    eps = 1e-12

    def on(p, q, r):
        return min(p[0], q[0]) - eps <= r[0] <= max(p[0], q[0]) + eps and min(p[1], q[1]) - eps <= r[1] <= max(p[1], q[1]) + eps
    if abs(o1) < eps and on((ax, ay), (bx, by), (cx, cy)):
        return True
    if abs(o2) < eps and on((ax, ay), (bx, by), (dx, dy)):
        return True
    if abs(o3) < eps and on((cx, cy), (dx, dy), (ax, ay)):
        return True
    if abs(o4) < eps and on((cx, cy), (dx, dy), (bx, by)):
        return True
    return False


def seg_seg_dist(a, b, c, d) -> float:
    if segments_intersect(a, b, c, d):
        return 0.0
    return min(
        point_seg_dist(a[0], a[1], c[0], c[1], d[0], d[1]),
        point_seg_dist(b[0], b[1], c[0], c[1], d[0], d[1]),
        point_seg_dist(c[0], c[1], a[0], a[1], b[0], b[1]),
        point_seg_dist(d[0], d[1], a[0], a[1], b[0], b[1]),
    )


def point_in_poly(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def point_touches_poly(px: float, py: float, r: float, poly: list[tuple[float, float]], tol: float = 0.05) -> bool:
    """True when a round copper pad touches a filled polygon.

    A zone with thermal relief has a hole around the pad and connects through
    spokes, so the pad centre is outside the fill but a fill edge is within the
    pad radius.
    """
    if point_in_poly(px, py, poly):
        return True
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if point_seg_dist(px, py, a[0], a[1], b[0], b[1]) <= r + tol:
            return True
    return False


def poly_bbox(poly: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_overlap(a, b, margin: float = 0.0) -> bool:
    return not (a[2] + margin < b[0] or b[2] + margin < a[0] or a[3] + margin < b[1] or b[3] + margin < a[1])


def bbox_intersection(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


class SpatialIndex:
    def __init__(self, cell: float = 2.0):
        self.cell = cell
        self.grid: dict[tuple[int, int], list] = {}
        self.bboxes: dict = {}

    def _cells(self, bbox):
        x0 = int(math.floor(bbox[0] / self.cell))
        y0 = int(math.floor(bbox[1] / self.cell))
        x1 = int(math.floor(bbox[2] / self.cell))
        y1 = int(math.floor(bbox[3] / self.cell))
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                yield (cx, cy)

    def add(self, key, bbox) -> None:
        self.bboxes[key] = bbox
        for c in self._cells(bbox):
            self.grid.setdefault(c, []).append(key)

    def query(self, bbox) -> set:
        out = set()
        for c in self._cells(bbox):
            for k in self.grid.get(c, ()):
                out.add(k)
        return out


# ---------------- copper items ----------------
# item = {"kind": "circle"|"seg"|"rect", ...}

def item_bbox(it: dict) -> tuple[float, float, float, float]:
    k = it["kind"]
    if k == "circle":
        r = it["r"]
        return (it["cx"] - r, it["cy"] - r, it["cx"] + r, it["cy"] + r)
    if k == "seg":
        hw = it["hw"]
        return (min(it["x1"], it["x2"]) - hw, min(it["y1"], it["y2"]) - hw,
                max(it["x1"], it["x2"]) + hw, max(it["y1"], it["y2"]) + hw)
    if k == "rect":
        return (it["cx"] - it["w"] / 2, it["cy"] - it["h"] / 2, it["cx"] + it["w"] / 2, it["cy"] + it["h"] / 2)
    raise ValueError(k)


def _rect_edges(it):
    cx, cy, w, h = it["cx"], it["cy"], it["w"], it["h"]
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


def _point_rect_dist(px, py, it) -> float:
    dx = max(abs(px - it["cx"]) - it["w"] / 2, 0.0)
    dy = max(abs(py - it["cy"]) - it["h"] / 2, 0.0)
    return math.hypot(dx, dy)


def _rect_core(it) -> tuple[float, float, float, float]:
    """Inner rect of a rounded rectangle: the corner radius is subtracted from each side."""
    r = it.get("rr", 0.0) or 0.0
    return it["cx"], it["cy"], max(it["w"] - 2 * r, 0.0), max(it["h"] - 2 * r, 0.0)


def _seg_rounded_rect_dist(seg, cx, cy, w, h, rr) -> float:
    core = {"cx": cx, "cy": cy, "w": w, "h": h}
    if _point_rect_dist(seg["x1"], seg["y1"], core) <= 0 or _point_rect_dist(seg["x2"], seg["y2"], core) <= 0:
        return -seg["hw"] - rr
    d = min(seg_seg_dist((seg["x1"], seg["y1"]), (seg["x2"], seg["y2"]), e[0], e[1]) for e in _rect_edges(core))
    return d - seg["hw"] - rr


def item_distance(a: dict, b: dict) -> float:
    """Edge-to-edge gap between two copper items. Negative means overlap."""
    ka, kb = a["kind"], b["kind"]
    if ka == "rect" and kb != "rect":
        a, b = b, a
        ka, kb = kb, ka
    if ka == "seg" and kb == "circle":
        a, b = b, a
        ka, kb = kb, ka
    if ka == "circle" and kb == "circle":
        return math.hypot(a["cx"] - b["cx"], a["cy"] - b["cy"]) - a["r"] - b["r"]
    if ka == "circle" and kb == "seg":
        d = point_seg_dist(a["cx"], a["cy"], b["x1"], b["y1"], b["x2"], b["y2"])
        return d - a["r"] - b["hw"]
    if ka == "circle" and kb == "rect":
        cx, cy, w, h = _rect_core(b)
        return _point_rect_dist(a["cx"], a["cy"], {"cx": cx, "cy": cy, "w": w, "h": h}) - a["r"] - (b.get("rr", 0.0) or 0.0)
    if ka == "seg" and kb == "seg":
        d = seg_seg_dist((a["x1"], a["y1"]), (a["x2"], a["y2"]), (b["x1"], b["y1"]), (b["x2"], b["y2"]))
        return d - a["hw"] - b["hw"]
    if ka == "seg" and kb == "rect":
        cx, cy, w, h = _rect_core(b)
        return _seg_rounded_rect_dist(a, cx, cy, w, h, b.get("rr", 0.0) or 0.0)
    if ka == "rect" and kb == "rect":
        ax, ay, aw, ah = _rect_core(a)
        bx, by, bw, bh = _rect_core(b)
        dx = max(abs(ax - bx) - (aw + bw) / 2, 0.0)
        dy = max(abs(ay - by) - (ah + bh) / 2, 0.0)
        return math.hypot(dx, dy) - (a.get("rr", 0.0) or 0.0) - (b.get("rr", 0.0) or 0.0)
    raise ValueError((ka, kb))


def rect_pad_item(cx: float, cy: float, w: float, h: float, rot: float = 0.0, rratio: float = 0.0) -> dict:
    th = math.radians(rot)
    hx = abs(w / 2 * math.cos(th)) + abs(h / 2 * math.sin(th))
    hy = abs(w / 2 * math.sin(th)) + abs(h / 2 * math.cos(th))
    # KiCad roundrect: corner radius = ratio * smaller pad side, capped at half the side.
    rr = min(max(rratio, 0.0) * min(w, h), min(w, h) / 2.0) if rratio > 0 else 0.0
    return {"kind": "rect", "cx": cx, "cy": cy, "w": 2 * hx, "h": 2 * hy, "rr": rr}
