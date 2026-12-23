"""Canonical Circuit/PCB Intermediate Representation (IR)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Re-export result states, severities and evidence types for check modules
from .models import (  # noqa: F401
    PASS, FAIL, WARNING, BLOCKED, NOT_RUN, UNSUPPORTED, INCONCLUSIVE, NOT_APPLICABLE,
    RESULT_STATES, NON_PASS_STATES, CRITICAL, ERROR, INFO, SEVERITY_ORDER,
    SIMULATED, ANALYTICALLY_ESTIMATED, STATIC_GEOMETRY, PHYSICALLY_MEASURED,
    Finding, CheckResult, Job, Stage, ToolInfo,
)


# ---------------- Schematic ----------------

@dataclass
class SchPin:
    ref: str
    number: str
    name: str = ""
    etype: str = "passive"  # KiCad electrical type: input, output, bidirectional, tri_state, passive, free, unspecified, power_in, power_out, open_collector, open_emitter, no_connect
    x: float = 0.0
    y: float = 0.0
    unit: int = 1
    hidden: bool = False
    line: int | None = None


@dataclass
class SchSymbol:
    ref: str
    value: str = ""
    footprint: str = ""
    lib_id: str = ""
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    unit: int = 1
    mirror: str = ""
    in_bom: bool = True
    on_board: bool = True
    dnp: bool = False
    is_power: bool = False
    power_net: str = ""
    fields: dict = field(default_factory=dict)
    pins: list[SchPin] = field(default_factory=list)
    line: int | None = None
    source_file: str = ""


@dataclass
class SchLabel:
    text: str
    x: float
    y: float
    kind: str = "label"  # label | global_label | hierarchical_label
    source_file: str = ""
    line: int | None = None


@dataclass
class SchWire:
    x1: float
    y1: float
    x2: float
    y2: float
    source_file: str = ""
    line: int | None = None


@dataclass
class Schematic:
    file: str = ""
    version: str = ""
    source_files: list[str] = field(default_factory=list)
    symbols: list[SchSymbol] = field(default_factory=list)
    wires: list[SchWire] = field(default_factory=list)
    labels: list[SchLabel] = field(default_factory=list)
    junctions: list[tuple[float, float]] = field(default_factory=list)
    no_connects: list[tuple[float, float]] = field(default_factory=list)
    # connectivity results
    nets: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # net name -> [(ref, pin)]
    pin_to_net: dict[tuple[str, str], str] = field(default_factory=dict)
    unconnected_pins: list[tuple[str, str]] = field(default_factory=list)
    single_pin_nets: list[str] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)
    hierarchy_sheets: list[str] = field(default_factory=list)

    def refs(self) -> dict[str, SchSymbol]:
        return {s.ref: s for s in self.symbols if not s.is_power}


# ---------------- PCB ----------------

@dataclass
class Pad:
    ref: str
    number: str
    shape: str = "rect"
    ptype: str = "smd"  # smd | thru_hole | np_thru_hole | connect
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    rot: float = 0.0
    layers: list[str] = field(default_factory=list)
    drill: float = 0.0
    drill_w: float = 0.0  # oval/slot drill size along pad width (0 = round drill)
    drill_h: float = 0.0  # oval/slot drill size along pad height (0 = round drill)
    net_id: int = 0
    net_name: str = ""
    line: int | None = None
    mask_margin: float | None = None  # per-pad solder_mask_margin (mm), None if not stated
    rratio: float = 0.0  # roundrect corner ratio; radius = rratio * min(w, h)
    chamfer_ratio: float = 0.0  # chamfered corner size = chamfer_ratio * min(w, h)
    chamfer: list[str] = field(default_factory=list)  # top_left, top_right, bottom_left, bottom_right

    def is_copper(self) -> bool:
        return self.ptype != "np_thru_hole"

    def radius(self) -> float:
        return max(self.w, self.h) / 2.0


@dataclass
class ModelRef:
    path: str
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    rotate: tuple[float, float, float] = (0.0, 0.0, 0.0)
    resolved: str = ""
    exists: bool = False
    bbox_min: tuple[float, float, float] | None = None
    bbox_max: tuple[float, float, float] | None = None
    error: str = ""


@dataclass
class Footprint:
    ref: str
    value: str = ""
    fp_name: str = ""
    lib_id: str = ""
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    layer: str = "F.Cu"
    attrs: list[str] = field(default_factory=list)
    pads: list[Pad] = field(default_factory=list)
    models: list[ModelRef] = field(default_factory=list)
    courtyard: tuple[float, float, float, float] | None = None  # xmin,ymin,xmax,ymax
    line: int | None = None
    source_file: str = ""

    @property
    def side(self) -> str:
        return "B" if self.layer == "B.Cu" else "F"


@dataclass
class Track:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    layer: str
    net_id: int
    net_name: str = ""
    kind: str = "segment"  # segment | arc
    pts: list[tuple[float, float]] = field(default_factory=list)
    line: int | None = None
    source_file: str = ""
    uuid: str = ""

    def __post_init__(self):
        if not self.pts:
            self.pts = [(self.x1, self.y1), (self.x2, self.y2)]

    def length(self) -> float:
        tot = 0.0
        for a, b in zip(self.pts, self.pts[1:]):
            tot += ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
        return tot


@dataclass
class Via:
    x: float
    y: float
    size: float
    drill: float
    layers: list[str] = field(default_factory=list)
    net_id: int = 0
    net_name: str = ""
    kind: str = "through"  # through | blind | micro
    line: int | None = None
    source_file: str = ""
    tenting: str = ""  # raw (tenting ...) tokens, e.g. "none" or "front back"; "" if not stated (tented by default)
    uuid: str = ""


@dataclass
class Zone:
    net_id: int = 0
    net_name: str = ""
    layers: list[str] = field(default_factory=list)
    polygon: list[tuple[float, float]] = field(default_factory=list)  # outline
    filled: dict[str, list[list[tuple[float, float]]]] = field(default_factory=dict)  # layer -> list of polygons
    keepout: bool = False
    line: int | None = None
    source_file: str = ""


@dataclass
class Edge:
    kind: str  # line | arc | circle | poly
    pts: list[tuple[float, float]] = field(default_factory=list)  # polyline approximation
    width: float = 0.05
    layer: str = "Edge.Cuts"
    line: int | None = None


@dataclass
class SilkItem:
    """Silkscreen graphic (line/arc/rect/circle/poly) as a polyline with a stroke width."""
    layer: str  # F.Silkscreen | B.Silkscreen
    pts: list[tuple[float, float]] = field(default_factory=list)
    width: float = 0.0  # 0 means unknown/not stated in the file
    ref: str = ""  # owning footprint reference, "" for board-level graphics
    kind: str = "line"
    line: int | None = None


@dataclass
class SilkText:
    """Silkscreen text (reference, value, user or board text). Bounding boxes are estimated, not glyph outlines."""
    layer: str  # F.Silkscreen | B.Silkscreen
    text: str
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    height: float = 1.0
    width: float = 0.0  # stroke thickness, 0 means unknown/not stated
    ref: str = ""
    kind: str = "user"  # reference | value | user | board
    line: int | None = None


@dataclass
class Board:
    file: str = ""
    version: str = ""
    thickness: float = 1.6
    copper_layers: list[str] = field(default_factory=list)  # ordered F.Cu .. B.Cu
    layers: list[str] = field(default_factory=list)
    nets: dict[int, str] = field(default_factory=dict)
    footprints: list[Footprint] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    net_classes: dict[str, dict] = field(default_factory=dict)
    parse_errors: list[str] = field(default_factory=list)
    texts: list[dict] = field(default_factory=list)
    silk: list[SilkItem] = field(default_factory=list)
    silk_texts: list[SilkText] = field(default_factory=list)
    mask_margin: float | None = None  # setup pad_to_mask_clearance (mm), None if not stated

    def refs(self) -> dict[str, Footprint]:
        return {f.ref: f for f in self.footprints}

    def pads_by_net(self) -> dict[str, list[Pad]]:
        out: dict[str, list[Pad]] = {}
        for f in self.footprints:
            for p in f.pads:
                if p.net_name:
                    out.setdefault(p.net_name, []).append(p)
        return out

    def outline_bbox(self) -> tuple[float, float, float, float] | None:
        xs = [x for e in self.edges for x, _ in e.pts]
        ys = [y for e in self.edges for _, y in e.pts]
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))


# ---------------- Manufacturing / assembly ----------------

@dataclass
class GerberFeature:
    kind: str  # draw | flash | region
    pts: list[tuple[float, float]] = field(default_factory=list)
    width: float = 0.0  # for draws
    shape: str = "C"  # C, R, O, P, macro
    w: float = 0.0
    h: float = 0.0
    polarity: str = "D"  # D dark | C clear


@dataclass
class GerberLayer:
    file: str = ""
    layer: str = ""  # canonical layer or ""
    ambiguous: bool = False
    units: str = "mm"
    features: list[GerberFeature] = field(default_factory=list)
    apertures: dict = field(default_factory=dict)
    extents: tuple[float, float, float, float] | None = None
    x2_function: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    line_count: int = 0

    def is_copper(self) -> bool:
        return self.layer.endswith(".Cu")

    def stats(self) -> dict:
        draws = [f for f in self.features if f.kind == "draw"]
        flashes = [f for f in self.features if f.kind == "flash"]
        regions = [f for f in self.features if f.kind == "region"]
        length = sum(
            sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(f.pts, f.pts[1:]))
            for f in draws
        )
        return {
            "draws": len(draws), "flashes": len(flashes), "regions": len(regions),
            "draw_length_mm": round(length, 3),
            "extents": list(self.extents) if self.extents else None,
            "apertures": len(self.apertures),
        }


@dataclass
class DrillHit:
    x: float
    y: float
    diameter: float
    tool: str = ""
    plated: str = "ambiguous"


@dataclass
class DrillSlot:
    x1: float
    y1: float
    x2: float
    y2: float
    diameter: float
    tool: str = ""
    plated: str = "ambiguous"


@dataclass
class DrillFile:
    file: str = ""
    units: str = "mm"
    format: str = "3:3"
    plating: str = "ambiguous"  # PTH | NPTH | ambiguous
    tools: dict[str, float] = field(default_factory=dict)  # tool code -> diameter mm
    tool_plating: dict[str, str] = field(default_factory=dict)  # tool code -> PTH | NPTH
    hits: list[DrillHit] = field(default_factory=list)
    slots: list[DrillSlot] = field(default_factory=list)
    extents: tuple[float, float, float, float] | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    plating_source: str = ""


@dataclass
class BomLine:
    refs: list[str]
    value: str = ""
    footprint: str = ""
    mpn: str = ""
    qty: float = 0.0
    raw: dict = field(default_factory=dict)
    line: int | None = None


@dataclass
class PlacementRow:
    ref: str
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    side: str = "F"  # F | B
    line: int | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class NetClass:
    name: str
    clearance: float = 0.2
    track_width: float = 0.25
    via_diameter: float = 0.8
    via_drill: float = 0.4
    diff_pair_width: float = 0.2
    diff_pair_gap: float = 0.25
    nets: list[str] = field(default_factory=list)
