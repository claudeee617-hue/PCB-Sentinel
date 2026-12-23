"""Check framework: context, base class, registry, shared copper index."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ...ir import (
    FAIL, PASS, WARNING, BLOCKED, INCONCLUSIVE, CheckResult, Finding,
)
from ...parsers import ProjectContext
from ..geometry import SpatialIndex, item_bbox, rect_pad_item
from ..route_graph import RouteGraph


@dataclass
class CheckContext:
    project: ProjectContext
    profile: str = "Standard"
    options: dict = field(default_factory=dict)
    toolchain: dict = field(default_factory=dict)
    manufacturer: dict = field(default_factory=dict)
    progress_cb: Callable[[int, int], None] = lambda done, total: None
    cancel_cb: Callable[[], bool] = lambda: False
    cache: dict = field(default_factory=dict)

    @property
    def board(self):
        return self.project.board

    @property
    def sch(self):
        return self.project.schematic

    def route_graph(self) -> RouteGraph:
        if "route_graph" not in self.cache:
            self.cache["route_graph"] = RouteGraph.build(self.board) if self.board else RouteGraph()
        return self.cache["route_graph"]

    def copper(self) -> dict:
        """Build copper items + spatial index per layer (cached)."""
        if "copper" in self.cache:
            return self.cache["copper"]
        board = self.board
        items: list[dict] = []
        index = SpatialIndex(cell=2.0)
        copper_layers = list(board.copper_layers) if board else []
        layer_idx = {l: i for i, l in enumerate(copper_layers)}

        def via_layers(v):
            if len(v.layers) >= 2 and v.layers[0] in layer_idx and v.layers[-1] in layer_idx:
                a, b = sorted((layer_idx[v.layers[0]], layer_idx[v.layers[-1]]))
                return copper_layers[a:b + 1]
            return copper_layers

        def pad_layers(p):
            if p.ptype in ("thru_hole", "np_thru_hole"):
                return copper_layers
            return [l for l in p.layers if l in layer_idx]

        if board:
            for ti, t in enumerate(board.tracks):
                for k in range(len(t.pts) - 1):
                    a, b = t.pts[k], t.pts[k + 1]
                    it = {
                        "kind": "seg", "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                        "hw": t.width / 2.0, "net": t.net_name or f"__nonet_track_{ti}_{k}",
                        "layer": t.layer, "width": t.width,
                        "ref": {"type": "track", "index": ti, "line": t.line,
                                "x": (a[0] + b[0]) / 2, "y": (a[1] + b[1]) / 2, "layer": t.layer,
                                "net": t.net_name, "width": t.width},
                    }
                    items.append(it)
            for vi, v in enumerate(board.vias):
                for layer in via_layers(v):
                    it = {
                        "kind": "circle", "cx": v.x, "cy": v.y, "r": v.size / 2.0,
                        "net": v.net_name or f"__nonet_via_{vi}", "layer": layer,
                        "ref": {"type": "via", "index": vi, "line": v.line, "x": v.x, "y": v.y,
                                "layer": layer, "net": v.net_name},
                    }
                    items.append(it)
            for fp in board.footprints:
                for pi, p in enumerate(fp.pads):
                    if not p.is_copper():
                        continue
                    net = p.net_name or f"__nonet_pad_{fp.ref}_{p.number}_{pi}"
                    for layer in pad_layers(p):
                        if p.shape == "circle" or (p.shape == "oval" and abs(p.w - p.h) < 1e-6):
                            it = {"kind": "circle", "cx": p.x, "cy": p.y, "r": p.w / 2.0}
                        else:
                            it = rect_pad_item(p.x, p.y, p.w, p.h, p.rot, p.rratio)
                        it.update({
                            "net": net, "layer": layer,
                            "ref": {"type": "pad", "ref": fp.ref, "number": p.number, "x": p.x, "y": p.y,
                                    "layer": layer, "net": p.net_name, "line": p.line},
                        })
                        items.append(it)
        for i, it in enumerate(items):
            it["id"] = i
            index.add(i, item_bbox(it))
        data = {"items": items, "index": index, "layers": copper_layers}
        self.cache["copper"] = data
        return data


class Check:
    id: str = ""
    name: str = ""
    category: str = "general"
    description: str = ""
    profiles: tuple = ("Quick", "Standard", "Deep", "High-Speed", "Manufacturing")
    critical: bool = False
    evidence_type: str = "static_geometry"

    def plan_units(self, ctx: CheckContext) -> int:
        return 1

    def run(self, ctx: CheckContext) -> CheckResult:
        raise NotImplementedError

    def result(self, state: str, findings: list[Finding] | None = None, message: str = "",
               metrics: dict | None = None, units: int = 1, artifacts: list[str] | None = None) -> CheckResult:
        return CheckResult(
            check_id=self.id, name=self.name, state=state, category=self.category,
            message=message, findings=findings or [], metrics=metrics or {},
            planned_units=max(1, units), completed_units=max(1, units),
            artifacts=artifacts or [], evidence_type=self.evidence_type,
        )


def aggregate_state(findings: list[Finding], default: str = PASS) -> str:
    states = {f.state for f in findings}
    if FAIL in states:
        return FAIL
    if BLOCKED in states:
        return BLOCKED
    if INCONCLUSIVE in states:
        return INCONCLUSIVE
    if WARNING in states:
        return WARNING
    return default


def finding(check_id: str, title: str, **kw) -> Finding:
    return Finding(check_id=check_id, title=title, **kw)


def netclass_for(ctx: CheckContext, net: str):
    nc = ctx.project.netclass_map.get(net)
    if nc is None:
        nc = ctx.project.netclasses.get("Default")
    return nc


def required_clearance(ctx: CheckContext, net_a: str, net_b: str) -> float:
    a = netclass_for(ctx, net_a)
    b = netclass_for(ctx, net_b)
    ca = a.clearance if a else 0.2
    cb = b.clearance if b else 0.2
    return max(ca, cb, ctx.manufacturer.get("min_clearance", 0.0))


def run_tool(cmd: list[str], timeout: float = 120.0) -> tuple[int, str, str]:
    import subprocess
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return -9, "", "timeout"
    except Exception as e:
        return -1, "", str(e)


REGISTRY: dict[str, Check] = {}


def register(cls):
    inst = cls()
    REGISTRY[inst.id] = inst
    return cls
