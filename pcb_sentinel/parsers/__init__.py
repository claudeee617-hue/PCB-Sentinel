"""Project loader: parses all discovered artifacts into the canonical IR."""
from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from ..ir import (
    Board, BomLine, DrillFile, GerberLayer, NetClass, PlacementRow, Schematic,
)
from .assembly import parse_bom_csv, parse_placement_csv
from .drill import parse_drill
from .gerber import parse_gerber
from .kicad_pcb import parse_pcb
from .kicad_sch import parse_schematic
from .models3d import resolve_models


@dataclass
class ProjectContext:
    project_id: str = ""
    source_dir: Path = Path(".")
    candidate: dict = field(default_factory=dict)
    manifest: list[dict] = field(default_factory=list)
    project_dir: str = ""
    pro_data: dict = field(default_factory=dict)
    schematic: Schematic | None = None
    board: Board | None = None
    netclasses: dict[str, NetClass] = field(default_factory=dict)
    netclass_map: dict[str, NetClass] = field(default_factory=dict)
    gerbers: list[GerberLayer] = field(default_factory=list)
    drills: list[DrillFile] = field(default_factory=list)
    boms: list[BomLine] = field(default_factory=list)
    bom_files: list[str] = field(default_factory=list)
    placements: list[PlacementRow] = field(default_factory=list)
    placement_files: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    spice_models: dict[str, str] = field(default_factory=dict)
    # artifact hashes of the design files that were parsed
    design_hashes: dict[str, str] = field(default_factory=dict)


def _load_netclasses(pro_data: dict) -> tuple[dict[str, NetClass], list[dict]]:
    classes: dict[str, NetClass] = {}
    patterns: list[dict] = []
    ns = pro_data.get("net_settings", {}) if isinstance(pro_data, dict) else {}
    raw_classes = ns.get("classes") if isinstance(ns, dict) else None
    if isinstance(raw_classes, list):
        for c in raw_classes:
            if not isinstance(c, dict):
                continue
            name = str(c.get("name", "Default"))
            nc = NetClass(
                name=name,
                clearance=float(c.get("clearance", 0.2) or 0.2),
                track_width=float(c.get("track_width", 0.25) or 0.25),
                via_diameter=float(c.get("via_diameter", 0.8) or 0.8),
                via_drill=float(c.get("via_drill", 0.4) or 0.4),
                diff_pair_width=float(c.get("diff_pair_width", 0.2) or 0.2),
                diff_pair_gap=float(c.get("diff_pair_gap", 0.25) or 0.25),
            )
            classes[name] = nc
    if not classes:
        classes["Default"] = NetClass(name="Default")
    if isinstance(ns, dict):
        pats = ns.get("netclass_patterns")
        if isinstance(pats, list):
            patterns = [p for p in pats if isinstance(p, dict)]
    return classes, patterns


def _assign_netclass(net_name: str, classes: dict[str, NetClass], patterns: list[dict], assignments: dict) -> NetClass:
    default = classes.get("Default") or next(iter(classes.values()))
    if net_name in assignments:
        assigned = assignments[net_name]
        # KiCad 8/9 store a list of class names per net; older files store one name.
        names = assigned if isinstance(assigned, (list, tuple)) else [assigned]
        for cname in names:
            cls = classes.get(str(cname))
            if cls:
                return cls
    for p in patterns:
        pat = str(p.get("pattern", ""))
        cls_name = str(p.get("netclass", "Default"))
        if pat and fnmatch.fnmatch(net_name, pat):
            cls = classes.get(cls_name)
            if cls:
                return cls
    return default


def _in_scope(rel_path: str, project_dir: str) -> bool:
    if not project_dir or project_dir == ".":
        return True
    return rel_path == project_dir or rel_path.startswith(project_dir.rstrip("/") + "/")


def load_project(source_dir: Path, manifest: list[dict], candidate: dict, project_id: str = "") -> ProjectContext:
    source_dir = Path(source_dir)
    ctx = ProjectContext(project_id=project_id, source_dir=source_dir, candidate=candidate,
                         manifest=manifest, project_dir=candidate.get("root", ".") or ".")
    if ctx.project_dir == ".":
        ctx.project_dir = ""
    files = candidate.get("files", {})
    by_path = {m["path"]: m for m in manifest}

    pro_path = files.get("project")
    if pro_path and pro_path in by_path:
        try:
            ctx.pro_data = json.loads((source_dir / pro_path).read_text(encoding="utf-8"))
        except Exception as e:
            ctx.errors.append(f"Project settings parse error: {e}")
            ctx.pro_data = {}
        ctx.design_hashes[pro_path] = by_path[pro_path]["sha256"]

    sch_path = files.get("schematic")
    if sch_path and sch_path in by_path:
        sch = parse_schematic(source_dir / sch_path, source_dir)
        ctx.schematic = sch
        for sf in sch.source_files:
            if sf in by_path:
                ctx.design_hashes[sf] = by_path[sf]["sha256"]
        for e in sch.parse_errors:
            ctx.errors.append(f"Schematic: {e}")

    pcb_path = files.get("pcb")
    if pcb_path and pcb_path in by_path:
        board = parse_pcb(source_dir / pcb_path)
        ctx.board = board
        ctx.design_hashes[pcb_path] = by_path[pcb_path]["sha256"]
        for e in board.parse_errors:
            ctx.errors.append(f"PCB: {e}")

    # net classes
    classes, patterns = _load_netclasses(ctx.pro_data)
    ns = ctx.pro_data.get("net_settings", {}) if isinstance(ctx.pro_data, dict) else {}
    assignments = ns.get("netclass_assignments") if isinstance(ns, dict) else {}
    if not isinstance(assignments, dict):
        assignments = {}
    ctx.netclasses = classes
    if ctx.board:
        net_names = set(ctx.board.nets.values()) | {p.net_name for f in ctx.board.footprints for p in f.pads if p.net_name}
        for n in net_names:
            if n:
                ctx.netclass_map[n] = _assign_netclass(n, classes, patterns, assignments)

    # 3D models
    if ctx.board:
        resolve_models(ctx.board, source_dir, manifest)

    # Manufacturing + assembly artifacts within project scope
    def scan_artifacts(scope: str) -> None:
        for m in manifest:
            if not _in_scope(m["path"], scope):
                continue
            t = m["type"]
            p = source_dir / m["path"]
            if t == "gerber":
                gl = parse_gerber(p, m.get("layer", ""), m.get("ambiguous_layer", False))
                if not gl.layer and m.get("layer"):
                    gl.layer = m["layer"]
                ctx.gerbers.append(gl)
            elif t == "excellon_drill":
                d = parse_drill(p, m.get("plating", ""))
                ctx.drills.append(d)
            elif t == "bom":
                if ctx.boms:
                    continue  # use the first BOM only; extra copies repeat the same refs
                try:
                    lines = parse_bom_csv(p)
                    if lines:
                        ctx.boms.extend(lines)
                        ctx.bom_files.append(m["path"])
                except Exception as e:
                    ctx.errors.append(f"BOM parse error in {m['path']}: {e}")
            elif t == "placement":
                if ctx.placements:
                    continue  # use the first placement file only
                try:
                    rows = parse_placement_csv(p)
                    if rows:
                        ctx.placements.extend(rows)
                        ctx.placement_files.append(m["path"])
                except Exception as e:
                    ctx.errors.append(f"Placement parse error in {m['path']}: {e}")
            elif t == "spice_model":
                try:
                    ctx.spice_models[m["path"]] = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    pass

    scan_artifacts(ctx.project_dir)
    # A ZIP often keeps the KiCad files in project/ and puts the exports in a
    # sibling folder (exports/, reports/). If the project folder has no
    # manufacturing or assembly files at all, look once in the parent folder.
    if not (ctx.gerbers or ctx.drills or ctx.boms or ctx.placements) and ctx.project_dir:
        parent = os.path.dirname(ctx.project_dir.rstrip("/"))
        other_roots = {os.path.dirname(m["path"]) for m in manifest if m["type"] == "kicad_project_settings"}
        if other_roots <= {ctx.project_dir}:
            scan_artifacts(parent)
    return ctx
