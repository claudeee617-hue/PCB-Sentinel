"""KiCad PCB (.kicad_pcb) parser."""
from __future__ import annotations

import math
import re
from pathlib import Path

from ..ir import Board, Edge, Footprint, ModelRef, Pad, SilkItem, SilkText, Track, Via, Zone
from ..sexpr import SExprError, find, find_all, fnum, parse_sexpr


def _xy(node) -> tuple[float, float]:
    return (fnum(node[1]) if len(node) > 1 else 0.0, fnum(node[2]) if len(node) > 2 else 0.0)


def _xyz(node) -> tuple[float, float, float]:
    if node is None:
        return (0.0, 0.0, 0.0)
    xyz = find(node, "xyz")
    if xyz and len(xyz) >= 4:
        return (fnum(xyz[1]), fnum(xyz[2]), fnum(xyz[3]))
    return (fnum(node[1]) if len(node) > 1 else 0.0, fnum(node[2]) if len(node) > 2 else 0.0,
            fnum(node[3]) if len(node) > 3 else 0.0)


def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    th = math.radians(deg)
    return (x * math.cos(th) + y * math.sin(th), -x * math.sin(th) + y * math.cos(th))


def _arc_points(s, m, e, n: int = 12) -> list[tuple[float, float]]:
    """Approximate a 3-point arc with a polyline."""
    x1, y1 = s
    x2, y2 = m
    x3, y3 = e
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [s, e]
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / d
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1 = math.atan2(y1 - uy, x1 - ux)
    am = math.atan2(y2 - uy, x2 - ux)
    a3 = math.atan2(y3 - uy, x3 - ux)

    def norm(a):
        while a < 0:
            a += 2 * math.pi
        while a >= 2 * math.pi:
            a -= 2 * math.pi
        return a
    d13 = norm(a3 - a1)
    d1m = norm(am - a1)
    # choose sweep direction that passes through the mid point
    if d1m <= d13:
        sweep = d13
    else:
        sweep = d13 - 2 * math.pi
    pts = []
    for i in range(n + 1):
        a = a1 + sweep * i / n
        pts.append((ux + r * math.cos(a), uy + r * math.sin(a)))
    pts[0] = s
    pts[-1] = e
    return pts


def _expand_layers(tokens: list[str], copper: list[str]) -> list[str]:
    out: list[str] = []
    for t in tokens:
        if not isinstance(t, str):
            continue
        if t == "*.Cu":
            out.extend(copper)
        elif t == "*.Mask":
            out.extend(["F.Mask", "B.Mask"])
        elif t == "F&B.Cu":
            out.extend(["F.Cu", "B.Cu"])
        elif t in ("*.SilkS", "*.Silkscreen"):
            out.extend(["F.Silkscreen", "B.Silkscreen"])
        elif t == "*.Paste":
            out.extend(["F.Paste", "B.Paste"])
        else:
            out.append(t)
    # normalize legacy names
    norm = []
    for l in out:
        l = {"F.SilkS": "F.Silkscreen", "B.SilkS": "B.Silkscreen"}.get(l, l)
        if l not in norm:
            norm.append(l)
    return norm


_SILK_NAMES = {"F.SilkS": "F.Silkscreen", "B.SilkS": "B.Silkscreen",
               "F.Silkscreen": "F.Silkscreen", "B.Silkscreen": "B.Silkscreen"}


def _stroke_width(node) -> float:
    """Stroke width from (stroke (width x)) (KiCad 7+) or legacy (width x); 0.0 if absent."""
    st = find(node, "stroke")
    wn = find(st, "width") if st else find(node, "width")
    if wn and len(wn) > 1 and isinstance(wn[1], str) and _is_num(wn[1]):
        return fnum(wn[1])
    return 0.0


def _fp_prop(node, key: str) -> str:
    for p in find_all(node, "property"):
        if len(p) >= 3 and p[1] == key:
            return str(p[2])
    for t in find_all(node, "fp_text"):
        if len(t) >= 3 and t[1] == key.lower():
            return str(t[2])
    return ""


def _parse_silk_text(node, layer_name: str, text: str, kind: str, ref: str, fp: "Footprint | None") -> SilkText | None:
    sly = _SILK_NAMES.get(layer_name)
    if not sly or not text:
        return None
    effects = find(node, "effects")
    # hidden text is not printed, so it is not checked
    if find(node, "hide") is not None:
        return None
    if effects and any(isinstance(t, str) and t == "hide" for t in effects):
        return None
    at = find(node, "at")
    lx = fnum(at[1]) if at and len(at) > 1 else 0.0
    ly = fnum(at[2]) if at and len(at) > 2 else 0.0
    lrot = fnum(at[3]) if at and len(at) > 3 else 0.0
    font = find(effects, "font") if effects else None
    size = find(font, "size") if font else None
    h = fnum(size[1]) if size and len(size) > 1 else 1.0
    th = find(font, "thickness") if font else None
    width = fnum(th[1]) if th and len(th) > 1 and isinstance(th[1], str) and _is_num(th[1]) else 0.0
    if fp is not None:
        dx, dy = _rot(lx, ly, fp.rot)
        x, y, rot = fp.x + dx, fp.y + dy, fp.rot + lrot
    else:
        x, y, rot = lx, ly, lrot
    return SilkText(layer=sly, text=text, x=x, y=y, rot=rot, height=h, width=width,
                    ref=ref, kind=kind, line=node.line)


def _parse_model(node, fp_file: str) -> ModelRef:
    path = str(node[1]) if len(node) > 1 else ""
    offset = _xyz(find(node, "offset"))
    scale = _xyz(find(node, "scale"))
    if scale == (0.0, 0.0, 0.0):
        scale = (1.0, 1.0, 1.0)
    rotate = _xyz(find(node, "rotate"))
    return ModelRef(path=path, offset=offset, scale=scale, rotate=rotate)


def parse_pcb(path: Path) -> Board:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    board = Board(file=path.name)
    try:
        root = parse_sexpr(text)
    except SExprError as e:
        board.parse_errors.append(f"S-expression parse error: {e}")
        return board
    if not root or root[0] != "kicad_pcb":
        board.parse_errors.append("Not a KiCad PCB file")
        return board
    v = find(root, "version")
    board.version = str(v[1]) if v else ""
    gen = find(root, "general")
    if gen:
        th = find(gen, "thickness")
        if th:
            board.thickness = fnum(th[1], 1.6)
    setup = find(root, "setup")
    if setup:
        mm = find(setup, "pad_to_mask_clearance")
        if mm and len(mm) > 1 and isinstance(mm[1], str) and _is_num(mm[1]):
            board.mask_margin = fnum(mm[1])
    layers_node = find(root, "layers")
    if layers_node:
        layer_defs = []
        for item in layers_node:
            if isinstance(item, list) and len(item) >= 3:
                try:
                    idx = int(item[0])
                except (TypeError, ValueError):
                    continue
                layer_defs.append((idx, str(item[1]), str(item[2])))
        layer_defs.sort(key=lambda t: t[0])
        board.layers = [name for _, name, _ in layer_defs]
        # Layer ids in the file are not stack order (B.Cu keeps a low id), so
        # build the copper stack explicitly: F.Cu, inner layers, B.Cu.
        cu_names = [name for _, name, ltype in layer_defs if name.endswith(".Cu") and ltype not in ("user",)]
        inner = [n for n in cu_names if n not in ("F.Cu", "B.Cu")]
        inner.sort(key=lambda n: (int(m.group(1)) if (m := re.search(r"In(\d+)\.Cu$", n)) else 999, n))
        board.copper_layers = (["F.Cu"] if "F.Cu" in cu_names else []) + inner + (["B.Cu"] if "B.Cu" in cu_names else [])
    if not board.copper_layers:
        board.copper_layers = ["F.Cu", "B.Cu"]

    for n in find_all(root, "net"):
        if len(n) >= 2:
            try:
                nid = int(n[0 + 1]) if False else int(n[1])
            except (TypeError, ValueError):
                continue
            name = str(n[2]) if len(n) > 2 else ""
            board.nets[nid] = name

    copper = board.copper_layers

    def net_name(nid: int, fallback: str = "") -> str:
        if fallback:
            return fallback
        return board.nets.get(nid, "")

    # KiCad 9/10 (pcb version 2025xxxx and later) can write a net reference as
    # (net "name") with no numeric id, and there is no top-level net table.
    # Assign an id per name so the rest of the code keeps one code path.
    name_ids: dict[str, int] = {v: k for k, v in board.nets.items() if v}

    def net_ref(node) -> tuple[int, str]:
        nn = find(node, "net")
        if not nn or len(nn) < 2:
            return 0, ""
        vals = [a for a in nn[1:] if isinstance(a, str)]
        if not vals:
            return 0, ""
        if _is_num(vals[0]):
            nid = int(fnum(vals[0]))
            name = vals[1] if len(vals) > 1 else board.nets.get(nid, "")
            if name:
                board.nets[nid] = name
                name_ids.setdefault(name, nid)
            return nid, name
        name = vals[0]
        nid = name_ids.get(name)
        if nid is None:
            nid = max(list(board.nets) + [0]) + 1
            name_ids[name] = nid
        board.nets[nid] = name
        return nid, name

    for node in root:
        if not isinstance(node, list) or not node:
            continue
        tag = node[0]
        if tag == "footprint" or tag == "module":
            fp = Footprint(ref="", fp_name=str(node[1]) if len(node) > 1 else "", lib_id=str(node[1]) if len(node) > 1 else "",
                           line=node.line, source_file=board.file)
            at = find(node, "at")
            if at:
                fp.x = fnum(at[1])
                fp.y = fnum(at[2])
                fp.rot = fnum(at[3]) if len(at) > 3 else 0.0
            fp.layer = str(find(node, "layer")[1]) if find(node, "layer") else "F.Cu"
            fp.ref = _fp_prop(node, "Reference")
            fp.value = _fp_prop(node, "Value")
            # silkscreen text items: KiCad 8+ uses (property ...), KiCad 6/7 uses (fp_text ...)
            for sub in node:
                if not isinstance(sub, list) or not sub:
                    continue
                if sub[0] == "property" and len(sub) >= 3:
                    key = str(sub[1])
                    ln = find(sub, "layer")
                    t = _parse_silk_text(sub, str(ln[1]) if ln else "", str(sub[2]),
                                         key.lower() if key.lower() in ("reference", "value") else "user", fp.ref, fp)
                    if t:
                        board.silk_texts.append(t)
                elif sub[0] == "fp_text" and len(sub) >= 3:
                    kind = str(sub[1]).lower()
                    ln = find(sub, "layer")
                    t = _parse_silk_text(sub, str(ln[1]) if ln else "", str(sub[2]),
                                         kind if kind in ("reference", "value") else "user", fp.ref, fp)
                    if t:
                        board.silk_texts.append(t)
            attrs = find(node, "attr")
            if attrs:
                fp.attrs = [str(a) for a in attrs[1:] if isinstance(a, str)]
            # courtyard bbox
            cxs: list[float] = []
            cys: list[float] = []
            for sub in node:
                if not isinstance(sub, list) or not sub:
                    continue
                st = sub[0]
                if st == "pad":
                    pad = Pad(ref=fp.ref, number=str(sub[1]) if len(sub) > 1 else "",
                              ptype=str(sub[2]) if len(sub) > 2 else "smd",
                              shape=str(sub[3]) if len(sub) > 3 else "rect", line=sub.line)
                    pat = find(sub, "at")
                    px, py, pang = 0.0, 0.0, 0.0
                    if pat:
                        px, py = fnum(pat[1]), fnum(pat[2])
                        pang = fnum(pat[3]) if len(pat) > 3 else 0.0
                    dx, dy = _rot(px, py, fp.rot)
                    pad.x = fp.x + dx
                    pad.y = fp.y + dy
                    # KiCad writes the pad angle in board coordinates (it already includes
                    # the footprint rotation), so it must not be added again.
                    pad.rot = pang % 360.0
                    rratio = find(sub, "roundrect_rratio")
                    if rratio and len(rratio) > 1 and isinstance(rratio[1], str) and _is_num(rratio[1]):
                        pad.rratio = fnum(rratio[1])
                    cratio = find(sub, "chamfer_ratio")
                    if cratio and len(cratio) > 1 and isinstance(cratio[1], str) and _is_num(cratio[1]):
                        pad.chamfer_ratio = fnum(cratio[1])
                    chamfer = find(sub, "chamfer")
                    if chamfer:
                        pad.chamfer = [str(c).lower() for c in chamfer[1:] if isinstance(c, str)]
                    size = find(sub, "size")
                    if size:
                        pad.w = fnum(size[1])
                        pad.h = fnum(size[2]) if len(size) > 2 else pad.w
                    drill = find(sub, "drill")
                    if drill:
                        nums = [fnum(x) for x in drill[1:] if isinstance(x, str) and _is_num(x)]
                        if nums:
                            pad.drill = max(nums)
                            # Slots: (drill oval 0.3 0.7) is an oval hole, not a round one.
                            if len(nums) >= 2:
                                pad.drill_w, pad.drill_h = nums[0], nums[1]
                            else:
                                pad.drill_w = pad.drill_h = nums[0]
                    lnode = find(sub, "layers")
                    if lnode:
                        pad.layers = _expand_layers(list(lnode[1:]), copper)
                    mmn = find(sub, "solder_mask_margin")
                    if mmn and len(mmn) > 1 and isinstance(mmn[1], str) and _is_num(mmn[1]):
                        pad.mask_margin = fnum(mmn[1])
                    pad.net_id, pad.net_name = net_ref(sub)
                    fp.pads.append(pad)
                elif st in ("fp_line", "fp_rect", "fp_arc", "fp_poly", "fp_circle"):
                    lnode = find(sub, "layer")
                    ly = str(lnode[1]) if lnode else ""
                    pts: list[tuple[float, float]] = []
                    if st in ("fp_line", "fp_rect"):
                        sn, en = find(sub, "start"), find(sub, "end")
                        if sn and en:
                            a = _xy(sn)
                            b = _xy(en)
                            if st == "fp_rect":
                                pts = [a, (b[0], a[1]), b, (a[0], b[1]), a]
                            else:
                                pts = [a, b]
                    elif st == "fp_arc":
                        sn, mn, en = find(sub, "start"), find(sub, "mid"), find(sub, "end")
                        if sn and mn and en:
                            pts = _arc_points(_xy(sn), _xy(mn), _xy(en))
                    elif st == "fp_poly":
                        pnode = find(sub, "pts")
                        if pnode:
                            pts = [_xy(p) for p in find_all(pnode, "xy")]
                    elif st == "fp_circle":
                        cn, en = find(sub, "center"), find(sub, "end")
                        if cn and en:
                            cx, cy = _xy(cn)
                            ex, ey = _xy(en)
                            r = math.hypot(ex - cx, ey - cy)
                            pts = [(cx + r * math.cos(2 * math.pi * i / 16), cy + r * math.sin(2 * math.pi * i / 16)) for i in range(17)]
                    abspts = []
                    for ax, ay in pts:
                        ddx, ddy = _rot(ax, ay, fp.rot)
                        abspts.append((fp.x + ddx, fp.y + ddy))
                    if ly.startswith("F.CrtYd") or ly.startswith("B.CrtYd"):
                        for ax, ay in abspts:
                            cxs.append(ax)
                            cys.append(ay)
                    if ly == "Edge.Cuts" and len(abspts) >= 2:
                        board.edges.append(Edge(kind="line" if st != "fp_poly" else "poly", pts=abspts, line=sub.line))
                    sly = _SILK_NAMES.get(ly)
                    if sly and len(abspts) >= 2:
                        board.silk.append(SilkItem(layer=sly, pts=abspts, width=_stroke_width(sub),
                                                   ref=fp.ref, kind=st.replace("fp_", ""), line=sub.line))
                elif st == "model":
                    fp.models.append(_parse_model(sub, fp.ref))
            if cxs:
                fp.courtyard = (min(cxs), min(cys), max(cxs), max(cys))
            elif fp.pads:
                xs = [p.x - p.w / 2 for p in fp.pads] + [p.x + p.w / 2 for p in fp.pads]
                ys = [p.y - p.h / 2 for p in fp.pads] + [p.y + p.h / 2 for p in fp.pads]
                fp.courtyard = (min(xs), min(ys), max(xs), max(ys))
            board.footprints.append(fp)
        elif tag == "segment":
            sn, en = find(node, "start"), find(node, "end")
            if not sn or not en:
                continue
            x1, y1 = _xy(sn)
            x2, y2 = _xy(en)
            wnode = find(node, "width")
            ln = find(node, "layer")
            nid, nname = net_ref(node)
            tn = find(node, "tstamp") or find(node, "uuid")
            board.tracks.append(Track(
                x1=x1, y1=y1, x2=x2, y2=y2, width=fnum(wnode[1]) if wnode else 0.0,
                layer=str(ln[1]) if ln else "F.Cu", net_id=nid, net_name=nname,
                kind="segment", line=node.line, source_file=board.file, uuid=str(tn[1]) if tn else "",
            ))
        elif tag == "arc":
            sn, mn, en = find(node, "start"), find(node, "mid"), find(node, "end")
            if not (sn and mn and en):
                continue
            pts = _arc_points(_xy(sn), _xy(mn), _xy(en))
            wnode = find(node, "width")
            ln = find(node, "layer")
            nid, nname = net_ref(node)
            tn = find(node, "tstamp") or find(node, "uuid")
            board.tracks.append(Track(
                x1=pts[0][0], y1=pts[0][1], x2=pts[-1][0], y2=pts[-1][1],
                width=fnum(wnode[1]) if wnode else 0.0, layer=str(ln[1]) if ln else "F.Cu",
                net_id=nid, net_name=nname, kind="arc", pts=pts,
                line=node.line, source_file=board.file, uuid=str(tn[1]) if tn else "",
            ))
        elif tag == "via":
            at = find(node, "at")
            if not at:
                continue
            x, y = _xy(at)
            size = find(node, "size")
            drill = find(node, "drill")
            nid, nname = net_ref(node)
            ln = find(node, "layers")
            vl = [str(x) for x in ln[1:] if isinstance(x, str)] if ln else ["F.Cu", "B.Cu"]
            tn = find(node, "tstamp") or find(node, "uuid")
            kind = "through"
            try:
                i1 = copper.index(vl[0])
                i2 = copper.index(vl[-1])
                if not (i1 == 0 and i2 == len(copper) - 1):
                    kind = "blind"
            except (ValueError, IndexError):
                pass
            tents = find(node, "tenting")
            tenting = " ".join(str(t).lower() for t in tents[1:] if isinstance(t, str)) if tents else ""
            board.vias.append(Via(
                x=x, y=y, size=fnum(size[1]) if size else 0.6, drill=fnum(drill[1]) if drill else 0.3,
                layers=vl, net_id=nid, net_name=nname, kind=kind,
                line=node.line, source_file=board.file, uuid=str(tn[1]) if tn else "", tenting=tenting,
            ))
        elif tag == "zone":
            z = Zone(line=node.line, source_file=board.file)
            z.net_id, z.net_name = net_ref(node)
            nnm = find(node, "net_name")
            if nnm:
                z.net_name = str(nnm[1])
            layer = find(node, "layer")
            layers = find(node, "layers")
            if layer:
                z.layers = [str(layer[1])]
            elif layers:
                z.layers = _expand_layers(list(layers[1:]), copper)
            if find(node, "keepout") is not None:
                z.keepout = True
            poly = find(node, "polygon")
            if poly:
                pnode = find(poly, "pts")
                if pnode:
                    z.polygon = [_xy(p) for p in find_all(pnode, "xy")]
            for fpnode in find_all(node, "filled_polygon"):
                fl = find(fpnode, "layer")
                fly = str(fl[1]) if fl else (z.layers[0] if z.layers else "F.Cu")
                pnode = find(fpnode, "pts")
                if pnode:
                    pts = [_xy(p) for p in find_all(pnode, "xy")]
                    if pts:
                        z.filled.setdefault(fly, []).append(pts)
            board.zones.append(z)
        elif tag in ("gr_line", "gr_rect", "gr_arc", "gr_poly", "gr_circle"):
            ln = find(node, "layer")
            ly = str(ln[1]) if ln else ""
            if ly != "Edge.Cuts" and ly not in _SILK_NAMES:
                continue
            pts: list[tuple[float, float]] = []
            if tag in ("gr_line", "gr_rect"):
                sn, en = find(node, "start"), find(node, "end")
                if sn and en:
                    a, b = _xy(sn), _xy(en)
                    pts = [a, (b[0], a[1]), b, (a[0], b[1]), a] if tag == "gr_rect" else [a, b]
            elif tag == "gr_arc":
                sn, mn, en = find(node, "start"), find(node, "mid"), find(node, "end")
                if sn and mn and en:
                    pts = _arc_points(_xy(sn), _xy(mn), _xy(en))
            elif tag == "gr_poly":
                pnode = find(node, "pts")
                if pnode:
                    pts = [_xy(p) for p in find_all(pnode, "xy")]
                    if pts:
                        pts.append(pts[0])
            elif tag == "gr_circle":
                cn, en = find(node, "center"), find(node, "end")
                if cn and en:
                    cx, cy = _xy(cn)
                    ex, ey = _xy(en)
                    r = math.hypot(ex - cx, ey - cy)
                    pts = [(cx + r * math.cos(2 * math.pi * i / 24), cy + r * math.sin(2 * math.pi * i / 24)) for i in range(25)]
            if len(pts) >= 2 and ly == "Edge.Cuts":
                board.edges.append(Edge(kind=tag.replace("gr_", ""), pts=pts, line=node.line))
            elif len(pts) >= 2:
                board.silk.append(SilkItem(layer=_SILK_NAMES[ly], pts=pts, width=_stroke_width(node),
                                           kind=tag.replace("gr_", ""), line=node.line))
        elif tag == "gr_text":
            at = find(node, "at")
            if at:
                board.texts.append({"text": str(node[1]) if len(node) > 1 else "", "x": fnum(at[1]), "y": fnum(at[2]), "line": node.line})
                ln = find(node, "layer")
                t = _parse_silk_text(node, str(ln[1]) if ln else "", str(node[1]) if len(node) > 1 else "",
                                     "board", "", None)
                if t:
                    board.silk_texts.append(t)
    # fallback net name resolution from pad nets for unnamed nets
    for f in board.footprints:
        for p in f.pads:
            if not p.net_name and p.net_id in board.nets:
                p.net_name = board.nets[p.net_id]
    for t in board.tracks:
        if not t.net_name:
            t.net_name = board.nets.get(t.net_id, "")
    for v in board.vias:
        if not v.net_name:
            v.net_name = board.nets.get(v.net_id, "")
    return board


def _is_num(s: str) -> bool:
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False
