"""KiCad schematic (.kicad_sch) parser and netlist connectivity builder."""
from __future__ import annotations

import math
import os
from pathlib import Path

from ..ir import SchLabel, SchPin, SchSymbol, SchWire, Schematic
from ..sexpr import SExprError, find, find_all, fnum, parse_sexpr


def _pin_defs(lib_pin_map: dict, lib_symbols) -> None:
    if lib_symbols is None:
        return
    for ls in find_all(lib_symbols, "symbol"):
        name = ls[1]
        is_power = find(ls, "power") is not None
        pins = []
        for sub in find_all(ls, "symbol"):
            subname = sub[1]
            unit = 0
            parts = subname.rsplit("_", 2)
            if len(parts) == 3:
                try:
                    unit = int(parts[1])
                except ValueError:
                    unit = 0
            for p in find_all(sub, "pin"):
                etype = p[1] if len(p) > 1 else "passive"
                at = find(p, "at")
                px, py = (fnum(at[1]), fnum(at[2])) if at and len(at) >= 3 else (0.0, 0.0)
                num_node = find(p, "number")
                name_node = find(p, "name")
                num = str(num_node[1]) if num_node and len(num_node) > 1 else ""
                pname = str(name_node[1]) if name_node and len(name_node) > 1 else ""
                hidden = any(isinstance(c, str) and c == "hide" for c in p) or find(p, "hide") is not None
                pins.append({
                    "number": num, "name": pname, "etype": etype,
                    "x": px, "y": py, "unit": unit, "hidden": hidden,
                })
        lib_pin_map[name] = {"pins": pins, "is_power": is_power}


def _transform(px: float, py: float, rot: float, mirror: str) -> tuple[float, float]:
    if mirror == "y":
        px = -px
    if mirror == "x":
        py = -py
    bx, by = px, -py
    th = math.radians(rot)
    x = bx * math.cos(th) + by * math.sin(th)
    y = -bx * math.sin(th) + by * math.cos(th)
    return x, y


def _prop(sym_node, name: str) -> str:
    for p in find_all(sym_node, "property"):
        if len(p) >= 3 and p[1] == name:
            return str(p[2])
    return ""


def _parse_sheet_file(path: Path, source_dir: Path, acc: dict, visited: set):
    rel = path.relative_to(source_dir).as_posix() if path.is_relative_to(source_dir) else path.name
    if rel in visited:
        return
    visited.add(rel)
    text = path.read_text(encoding="utf-8", errors="replace")
    root = parse_sexpr(text)
    if root[0] != "kicad_sch":
        acc["errors"].append(f"{rel}: not a KiCad schematic")
        return
    if not acc["version"]:
        acc["version"] = str(find(root, "version")[1]) if find(root, "version") else ""
    acc["files"].append(rel)
    lib_pin_map = acc["lib_pins"]
    _pin_defs(lib_pin_map, find(root, "lib_symbols"))

    for node in root:
        if not isinstance(node, list) or not node:
            continue
        tag = node[0]
        if tag == "symbol":
            lib_id = ""
            ln = find(node, "lib_id")
            if ln and len(ln) > 1:
                lib_id = ln[1]
            at = find(node, "at")
            sx, sy, srot = (fnum(at[1]), fnum(at[2]), fnum(at[3]) if len(at) > 3 else 0.0) if at else (0.0, 0.0, 0.0)
            unit_node = find(node, "unit")
            unit = int(fnum(unit_node[1], 1)) if unit_node else 1
            mirror_node = find(node, "mirror")
            mirror = str(mirror_node[1]) if mirror_node and len(mirror_node) > 1 else ""
            ref = _prop(node, "Reference")
            value = _prop(node, "Value")
            footprint = _prop(node, "Footprint")
            fields = {}
            for p in find_all(node, "property"):
                if len(p) >= 3:
                    fields[str(p[1])] = str(p[2])
            libinfo = lib_pin_map.get(lib_id, {"pins": [], "is_power": False})
            is_power = bool(libinfo.get("is_power")) or ref.startswith("#PWR") or ref.startswith("#FLG")
            in_bom = True
            on_board = True
            dnp = False
            for key, target in (("in_bom", "in_bom"), ("on_board", "on_board"), ("dnp", "dnp")):
                n = find(node, key)
                if n and len(n) > 1:
                    val = str(n[1]).lower() == "yes"
                    if key == "in_bom":
                        in_bom = val
                    elif key == "on_board":
                        on_board = val
                    else:
                        dnp = val
            sym = SchSymbol(
                ref=ref or f"__unnamed_{node.line}", value=value, footprint=footprint, lib_id=lib_id,
                x=sx, y=sy, rot=srot, unit=unit, mirror=mirror, in_bom=in_bom, on_board=on_board,
                dnp=dnp, is_power=is_power, power_net=(value if is_power else ""), fields=fields,
                line=node.line, source_file=rel,
            )
            for pd in libinfo["pins"]:
                if pd["unit"] not in (0, unit):
                    continue
                dx, dy = _transform(pd["x"], pd["y"], srot, mirror)
                sym.pins.append(SchPin(
                    ref=ref, number=pd["number"], name=pd["name"], etype=pd["etype"],
                    x=sx + dx, y=sy + dy, unit=unit, hidden=pd["hidden"], line=node.line,
                ))
            acc["symbols"].append(sym)
        elif tag == "wire":
            pts = find(node, "pts")
            if pts:
                xys = find_all(pts, "xy")
                if len(xys) >= 2:
                    acc["wires"].append(SchWire(
                        fnum(xys[0][1]), fnum(xys[0][2]), fnum(xys[1][1]), fnum(xys[1][2]),
                        source_file=rel, line=node.line,
                    ))
        elif tag in ("label", "global_label", "hierarchical_label"):
            at = find(node, "at")
            if at and len(node) > 1:
                acc["labels"].append(SchLabel(
                    text=str(node[1]), x=fnum(at[1]), y=fnum(at[2]), kind=tag,
                    source_file=rel, line=node.line,
                ))
        elif tag == "junction":
            at = find(node, "at")
            if at:
                acc["junctions"].append((fnum(at[1]), fnum(at[2])))
        elif tag == "no_connect":
            at = find(node, "at")
            if at:
                acc["no_connects"].append((fnum(at[1]), fnum(at[2])))
        elif tag == "sheet":
            sheetfile = ""
            for p in find_all(node, "property"):
                if len(p) >= 3 and p[1] == "Sheetfile":
                    sheetfile = str(p[2])
            if sheetfile:
                acc["hierarchy_sheets"].append(sheetfile)
                sub = source_dir / Path(os.path.dirname(rel)) / sheetfile
                if sub.exists():
                    _parse_sheet_file(sub, source_dir, acc, visited)
                else:
                    acc["errors"].append(f"Hierarchical sheet file missing: {sheetfile}")


class _UF:
    def __init__(self):
        self.p = {}

    def add(self, a):
        if a not in self.p:
            self.p[a] = a

    def find(self, a):
        self.add(a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def _pt(x: float, y: float) -> tuple[float, float]:
    return (round(x, 3), round(y, 3))


def _point_on_seg(px, py, x1, y1, x2, y2, tol=0.02) -> bool:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return (px - x1) ** 2 + (py - y1) ** 2 <= tol * tol
    t = ((px - x1) * dx + (py - y1) * dy) / l2
    if t < -0.001 or t > 1.001:
        return False
    cx, cy = x1 + t * dx, y1 + t * dy
    return (px - cx) ** 2 + (py - cy) ** 2 <= tol * tol


def _build_connectivity(sch: Schematic) -> None:
    uf = _UF()
    # node payloads
    labels_at: dict[tuple, list[SchLabel]] = {}
    pins_at: dict[tuple, list[SchPin]] = {}
    # wires
    for w in sch.wires:
        a, b = _pt(w.x1, w.y1), _pt(w.x2, w.y2)
        uf.union(a, b)
    # special points
    special_pts: list[tuple[float, float]] = []
    for sym in sch.symbols:
        for pin in sym.pins:
            k = _pt(pin.x, pin.y)
            special_pts.append((pin.x, pin.y))
            if sym.is_power:
                # PWR_FLAG only marks a net as driven; it does not name the net.
                if (sym.power_net or sym.value or "").replace("_", "").upper() == "PWRFLAG":
                    continue
                # power pin acts as a global net label named by power_net/value
                lbl = SchLabel(text=sym.power_net or sym.value or "PWR", x=pin.x, y=pin.y,
                               kind="global_label", source_file=sym.source_file, line=sym.line)
                labels_at.setdefault(k, []).append(lbl)
            else:
                pins_at.setdefault(k, []).append(pin)
    for lbl in sch.labels:
        k = _pt(lbl.x, lbl.y)
        labels_at.setdefault(k, []).append(lbl)
        special_pts.append((lbl.x, lbl.y))
    for j in sch.junctions:
        special_pts.append(j)
    # union special points with wires they touch (endpoint or interior)
    wire_endpoints = set()
    for w in sch.wires:
        wire_endpoints.add(_pt(w.x1, w.y1))
        wire_endpoints.add(_pt(w.x2, w.y2))
    for px, py in special_pts:
        k = _pt(px, py)
        uf.add(k)
        for w in sch.wires:
            if _point_on_seg(px, py, w.x1, w.y1, w.x2, w.y2):
                uf.union(k, _pt(w.x1, w.y1))
    # wire endpoint touching interior of another wire (T junction)
    for w in sch.wires:
        for ex, ey in ((w.x1, w.y1), (w.x2, w.y2)):
            for o in sch.wires:
                if o is w:
                    continue
                if _point_on_seg(ex, ey, o.x1, o.y1, o.x2, o.y2):
                    uf.union(_pt(ex, ey), _pt(o.x1, o.y1))
    # union labels by scope: global/hier/power across all sheets; local per sheet
    name_anchor: dict[tuple, tuple] = {}
    for k, lbls in labels_at.items():
        for lbl in lbls:
            if lbl.kind in ("global_label", "hierarchical_label"):
                key = ("global", lbl.text)
            else:
                key = ("local", lbl.source_file, lbl.text)
            if key in name_anchor:
                uf.union(k, name_anchor[key])
            else:
                name_anchor[key] = k

    # Group components
    comps: dict[tuple, dict] = {}
    for k, pins in pins_at.items():
        r = uf.find(k)
        c = comps.setdefault(r, {"pins": [], "labels": []})
        c["pins"].extend(pins)
    for k, lbls in labels_at.items():
        r = uf.find(k)
        c = comps.setdefault(r, {"pins": [], "labels": []})
        c["labels"].extend(lbls)

    # no-connect markers
    {_pt(x, y) for x, y in sch.no_connects}
    # map no-connect to component root
    nc_roots = set()
    for nx, ny in sch.no_connects:
        for w in sch.wires:
            if _point_on_seg(nx, ny, w.x1, w.y1, w.x2, w.y2):
                nc_roots.add(uf.find(_pt(w.x1, w.y1)))
        nc_roots.add(uf.find(_pt(nx, ny)))

    # Assign net names
    used: set[str] = set()
    conflict_roots = set()
    for root, comp in comps.items():
        labels = comp["labels"]
        pins = comp["pins"]
        if not pins and not labels:
            continue
        priority = {"global_label": 0, "hierarchical_label": 1, "label": 2}
        sorted_labels = sorted(labels, key=lambda l: priority.get(l.kind, 3))
        text_names = []
        for l in sorted_labels:
            if l.text not in text_names:
                text_names.append(l.text)
        if len(text_names) > 1:
            conflict_roots.add(root)
        if text_names:
            name = text_names[0]
        elif pins:
            p = sorted(pins, key=lambda p: (p.ref, p.number))[0]
            name = f"Net-({p.ref}-Pad{p.number})"
        else:
            continue
        used.add(name)
    # aliases: append suffix if same label name appears in separate components with auto names? Labels already merged.
    for root, comp in comps.items():
        labels = comp["labels"]
        pins = comp["pins"]
        if not pins and not labels:
            continue
        priority = {"global_label": 0, "hierarchical_label": 1, "label": 2}
        sorted_labels = sorted(labels, key=lambda l: priority.get(l.kind, 3))
        text_names = []
        for l in sorted_labels:
            if l.text not in text_names:
                text_names.append(l.text)
        if text_names:
            name = text_names[0]
        elif pins:
            p = sorted(pins, key=lambda p: (p.ref, p.number))[0]
            name = f"Net-({p.ref}-Pad{p.number})"
        else:
            continue
        for pin in pins:
            sch.pin_to_net[(pin.ref, pin.number)] = name
            lst = sch.nets.setdefault(name, [])
            if (pin.ref, pin.number) not in lst:
                lst.append((pin.ref, pin.number))
        # A no-connect marker means the pin is intentionally unconnected: not a finding.
        if len(pins) == 0 and labels:
            pass
    # Unconnected: pins whose component has no other pins AND no labels AND no no_connect
    for root, comp in comps.items():
        pins = comp["pins"]
        labels = comp["labels"]
        if len(pins) == 1 and not labels and root not in nc_roots:
            p = pins[0]
            if (p.ref, p.number) not in sch.unconnected_pins:
                sch.unconnected_pins.append((p.ref, p.number))
    # single pin nets (skip pins that carry an intentional no-connect marker)
    nc_pins = {(p.ref, p.number) for r in nc_roots if len(comps.get(r, {}).get("pins", [])) == 1
               for p in comps[r]["pins"]}
    for name, plist in sch.nets.items():
        if len(plist) == 1 and not all(pin in nc_pins for pin in plist):
            sch.single_pin_nets.append(name)
    # sort net pin lists
    for name in sch.nets:
        sch.nets[name] = sorted(set(sch.nets[name]))
    sch.pin_to_net = {k: v for k, v in sch.pin_to_net.items()}
    sch.__dict__["label_conflicts"] = [
        {
            "root": str(r),
            "labels": sorted({l.text for l in comps[r]["labels"]}),
            "pins": sorted(f"{p.ref}.{p.number}" for p in comps[r]["pins"]),
        }
        for r in conflict_roots
    ]


def parse_schematic(path: Path, source_dir: Path | None = None) -> Schematic:
    path = Path(path)
    source_dir = Path(source_dir) if source_dir else path.parent
    acc = {
        "version": "", "files": [], "symbols": [], "wires": [], "labels": [],
        "junctions": [], "no_connects": [], "errors": [], "hierarchy_sheets": [], "lib_pins": {},
    }
    try:
        _parse_sheet_file(path, source_dir, acc, set())
    except SExprError as e:
        acc["errors"].append(f"S-expression parse error: {e}")
    sch = Schematic(
        file=path.name if path.is_relative_to(source_dir) is False else path.relative_to(source_dir).as_posix(),
        version=acc["version"],
        source_files=acc["files"],
        symbols=acc["symbols"],
        wires=acc["wires"],
        labels=acc["labels"],
        junctions=acc["junctions"],
        no_connects=acc["no_connects"],
        hierarchy_sheets=acc["hierarchy_sheets"],
        parse_errors=acc["errors"],
    )
    if acc["symbols"]:
        _build_connectivity(sch)
    return sch
