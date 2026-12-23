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


# Geometric tolerance for limit comparisons, in mm. KiCad stores coordinates with
# several decimals, so a 0.200 mm rule and 0.1999 mm measured gap are the same value.
MM_TOL = 0.001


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
# A "rect" item may carry "rot" (degrees, KiCad convention) and "rr" (corner
# radius). Rotated rectangles are kept as real rectangles: their corners are
# not filled out to the axis-aligned bounding box, which would add phantom
# copper and cause false clearance/mask findings.

def _item_rot(it: dict) -> float:
    rot = float(it.get("rot", 0.0) or 0.0) % 360.0
    if abs(rot - 360.0) < 1e-9 or abs(rot) < 1e-9:
        return 0.0
    return rot


def _rot_xy(lx: float, ly: float, rot: float) -> tuple[float, float]:
    th = math.radians(rot)
    return (lx * math.cos(th) + ly * math.sin(th), -lx * math.sin(th) + ly * math.cos(th))


def _axis_aligned_wh(w: float, h: float, rot: float) -> tuple[float, float]:
    """Width/height of the same rectangle when rot is a multiple of 90 degrees."""
    r = rot % 180.0
    return (h, w) if abs(r - 90.0) < 1e-9 else (w, h)


def rect_corners(it: dict, inset: float = 0.0) -> list[tuple[float, float]]:
    """Corner points of a (possibly rotated) rectangle, inset on every side."""
    w = max(it["w"] - 2 * inset, 0.0)
    h = max(it["h"] - 2 * inset, 0.0)
    rot = _item_rot(it)
    hx, hy = w / 2.0, h / 2.0
    out = []
    for lx, ly in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)):
        dx, dy = _rot_xy(lx, ly, rot) if rot else (lx, ly)
        out.append((it["cx"] + dx, it["cy"] + dy))
    return out


def item_bbox(it: dict) -> tuple[float, float, float, float]:
    k = it["kind"]
    if k == "circle":
        r = it["r"]
        return (it["cx"] - r, it["cy"] - r, it["cx"] + r, it["cy"] + r)
    if k == "seg":
        hw = it["hw"]
        return (min(it["x1"], it["x2"]) - hw, min(it["y1"], it["y2"]) - hw,
                max(it["x1"], it["x2"]) + hw, max(it["y1"], it["y2"]) + hw)
    if k == "poly":
        return poly_bbox(it["pts"])
    if k == "rect":
        if _item_rot(it):
            xs = [p[0] for p in rect_corners(it)]
            ys = [p[1] for p in rect_corners(it)]
            return (min(xs), min(ys), max(xs), max(ys))
        return (it["cx"] - it["w"] / 2, it["cy"] - it["h"] / 2, it["cx"] + it["w"] / 2, it["cy"] + it["h"] / 2)
    raise ValueError(k)


def item_corners(it: dict) -> list[tuple[float, float]]:
    """Corners of an item (a circle is returned as its bounding square)."""
    if it["kind"] == "poly":
        return list(it["pts"])
    if it["kind"] == "rect":
        return rect_corners(it)
    if it["kind"] == "circle":
        r = it["r"]
        return [(it["cx"] - r, it["cy"] - r), (it["cx"] + r, it["cy"] - r),
                (it["cx"] + r, it["cy"] + r), (it["cx"] - r, it["cy"] + r)]
    return [(it["x1"], it["y1"]), (it["x2"], it["y2"])]


def item_outline_points(it: dict) -> list[tuple[float, float]]:
    """Points on the real copper boundary of an item (rounded corners included).

    A roundrect pad with a large corner radius has no copper at its bounding-box
    corners, so those corners must not be used for overlap tests.
    """
    k = it["kind"]
    if k == "poly":
        return list(it["pts"])
    if k == "circle":
        cx, cy, r = it["cx"], it["cy"], it["r"]
        if r <= 0:
            return [(cx, cy)]
        pts = []
        for i in range(8):
            th = math.radians(45.0 * i)
            pts.append((cx + r * math.cos(th), cy + r * math.sin(th)))
        return pts
    if k == "seg":
        return [(it["x1"], it["y1"]), (it["x2"], it["y2"])]
    w, h = it["w"], it["h"]
    rr = min(max(it.get("rr", 0.0) or 0.0, 0.0), min(w, h) / 2.0)
    if rr <= 1e-9:
        return rect_corners(it)
    rot = _item_rot(it)
    hx, hy = w / 2.0 - rr, h / 2.0 - rr
    out: list[tuple[float, float]] = []
    corners = ((hx, -hy, -90.0), (hx, hy, 0.0), (-hx, hy, 90.0), (-hx, -hy, 180.0))
    for lx, ly, a0 in corners:
        for i in range(4):
            th = math.radians(a0 + 22.5 * i)
            px, py = lx + rr * math.cos(th), ly + rr * math.sin(th)
            dx, dy = _rot_xy(px, py, rot) if rot else (px, py)
            out.append((it["cx"] + dx, it["cy"] + dy))
    return out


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


def _poly_edges(poly: list[tuple[float, float]]):
    return list(zip(poly, poly[1:] + poly[:1]))


def poly_poly_dist(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Edge-to-edge distance between two simple polygons (0 when they overlap)."""
    if point_in_poly(a[0][0], a[0][1], b) or point_in_poly(b[0][0], b[0][1], a):
        return 0.0
    best = float("inf")
    for pa, pb in _poly_edges(a):
        for qa, qb in _poly_edges(b):
            d = seg_seg_dist(pa, pb, qa, qb)
            if d < best:
                best = d
                if best <= 0.0:
                    return 0.0
    return best


def point_poly_dist(px: float, py: float, poly: list[tuple[float, float]]) -> float:
    if point_in_poly(px, py, poly):
        return 0.0
    return min(point_seg_dist(px, py, a[0], a[1], b[0], b[1]) for a, b in _poly_edges(poly))


def _core_poly(it: dict) -> list[tuple[float, float]]:
    return rect_corners(it, inset=it.get("rr", 0.0) or 0.0)


def _item_poly(it: dict, inset_rr: bool = True) -> list[tuple[float, float]]:
    """Outline of any non-circle item as a polygon (roundrect corners become the core)."""
    k = it["kind"]
    if k == "poly":
        return list(it["pts"])
    if k == "rect":
        return _core_poly(it) if inset_rr else rect_corners(it)
    if k == "seg":
        hw = it["hw"]
        x1, y1, x2, y2 = it["x1"], it["y1"], it["x2"], it["y2"]
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * hw, dx / ln * hw
        return [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]
    r = it["r"]
    return [(it["cx"] - r, it["cy"] - r), (it["cx"] + r, it["cy"] - r),
            (it["cx"] + r, it["cy"] + r), (it["cx"] - r, it["cy"] + r)]


def item_distance(a: dict, b: dict) -> float:
    """Edge-to-edge gap between two copper items. Negative means overlap."""
    ka, kb = a["kind"], b["kind"]
    if ka == "poly" or kb == "poly":
        other = b if ka == "poly" else a
        poly = a["pts"] if ka == "poly" else b["pts"]
        if other["kind"] == "poly":
            return poly_poly_dist(poly, other["pts"])
        if other["kind"] == "circle":
            return point_poly_dist(other["cx"], other["cy"], poly) - other["r"]
        if other["kind"] == "seg":
            if point_in_poly(other["x1"], other["y1"], poly) or point_in_poly(other["x2"], other["y2"], poly):
                return -other["hw"]
            d = min(seg_seg_dist((other["x1"], other["y1"]), (other["x2"], other["y2"]), e[0], e[1])
                    for e in _poly_edges(poly))
            return d - other["hw"]
        rr = other.get("rr", 0.0) or 0.0
        return poly_poly_dist(poly, _core_poly(other)) - rr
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
        rr = b.get("rr", 0.0) or 0.0
        if _item_rot(b):
            return point_poly_dist(a["cx"], a["cy"], _core_poly(b)) - a["r"] - rr
        cx, cy, w, h = _rect_core(b)
        return _point_rect_dist(a["cx"], a["cy"], {"cx": cx, "cy": cy, "w": w, "h": h}) - a["r"] - rr
    if ka == "seg" and kb == "seg":
        d = seg_seg_dist((a["x1"], a["y1"]), (a["x2"], a["y2"]), (b["x1"], b["y1"]), (b["x2"], b["y2"]))
        return d - a["hw"] - b["hw"]
    if ka == "seg" and kb == "rect":
        rr = b.get("rr", 0.0) or 0.0
        if _item_rot(b):
            core = _core_poly(b)
            d = 0.0
            if point_in_poly(a["x1"], a["y1"], core) or point_in_poly(a["x2"], a["y2"], core):
                d = 0.0
            else:
                d = min(seg_seg_dist((a["x1"], a["y1"]), (a["x2"], a["y2"]), e[0], e[1]) for e in _poly_edges(core))
            return d - a["hw"] - rr
        cx, cy, w, h = _rect_core(b)
        return _seg_rounded_rect_dist(a, cx, cy, w, h, rr)
    if ka == "rect" and kb == "rect":
        rr_a = a.get("rr", 0.0) or 0.0
        rr_b = b.get("rr", 0.0) or 0.0
        if _item_rot(a) or _item_rot(b):
            return poly_poly_dist(_core_poly(a), _core_poly(b)) - rr_a - rr_b
        ax, ay, aw, ah = _rect_core(a)
        bx, by, bw, bh = _rect_core(b)
        dx = max(abs(ax - bx) - (aw + bw) / 2, 0.0)
        dy = max(abs(ay - by) - (ah + bh) / 2, 0.0)
        return math.hypot(dx, dy) - rr_a - rr_b
    raise ValueError((ka, kb))


def chamfered_pad_item(cx: float, cy: float, w: float, h: float, rot: float = 0.0,
                       chamfer: list[str] | None = None, size: float = 0.0) -> dict:
    """Pad copper of a rect/roundrect pad with chamfered corners.

    KiCad cuts a chamfer (``chamfer_ratio`` x the shorter side) off the named
    corners, so those corners hold no copper and must not be treated as a sharp
    rectangle.
    """
    corners = set(chamfer or ())
    c = max(0.0, min(size, min(w, h) / 2.0))
    hx, hy = w / 2.0, h / 2.0
    rot = float(rot or 0.0) % 360.0
    local: list[tuple[float, float]] = []
    if "top_left" in corners and c > 0:
        local += [(-hx, -hy + c), (-hx + c, -hy)]
    else:
        local.append((-hx, -hy))
    if "top_right" in corners and c > 0:
        local += [(hx - c, -hy), (hx, -hy + c)]
    else:
        local.append((hx, -hy))
    if "bottom_right" in corners and c > 0:
        local += [(hx, hy - c), (hx - c, hy)]
    else:
        local.append((hx, hy))
    if "bottom_left" in corners and c > 0:
        local += [(-hx + c, hy), (-hx, hy - c)]
    else:
        local.append((-hx, hy))
    pts = []
    for lx, ly in local:
        dx, dy = _rot_xy(lx, ly, rot) if rot else (lx, ly)
        pts.append((cx + dx, cy + dy))
    return {"kind": "poly", "pts": pts, "cx": cx, "cy": cy}


def rect_pad_item(cx: float, cy: float, w: float, h: float, rot: float = 0.0, rratio: float = 0.0) -> dict:
    # KiCad roundrect: corner radius = ratio * smaller pad side, capped at half the side.
    rr = min(max(rratio, 0.0) * min(w, h), min(w, h) / 2.0) if rratio > 0 else 0.0
    rot = float(rot or 0.0) % 360.0
    if abs(rot % 180.0 - 90.0) < 1e-9:
        w, h = h, w
        rot = 0.0
    return {"kind": "rect", "cx": cx, "cy": cy, "w": w, "h": h, "rr": rr, "rot": rot}


def oval_pad_item(cx: float, cy: float, w: float, h: float, rot: float = 0.0) -> dict:
    """Stadium-shaped (oval) pad: a rectangle with a fully rounded shorter side."""
    return rect_pad_item(cx, cy, w, h, rot, rratio=0.5)


def pad_copper_item(p) -> dict:
    """Copper shape of a parsed pad (circle, stadium oval, rect, roundrect or polygon)."""
    if getattr(p, "chamfer", None) and getattr(p, "chamfer_ratio", 0.0) > 0:
        return chamfered_pad_item(p.x, p.y, p.w, p.h, p.rot, p.chamfer,
                                  p.chamfer_ratio * min(p.w, p.h))
    if p.shape == "circle" or (p.shape == "oval" and abs(p.w - p.h) < 1e-6):
        return {"kind": "circle", "cx": p.x, "cy": p.y, "r": p.w / 2.0}
    if p.shape == "oval":
        return oval_pad_item(p.x, p.y, p.w, p.h, p.rot)
    return rect_pad_item(p.x, p.y, p.w, p.h, p.rot, p.rratio)
