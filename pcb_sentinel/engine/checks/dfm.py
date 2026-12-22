"""Silkscreen and solder-mask DFM checks (static geometry, no external tools).

Covered: silkscreen line/text stroke width, silkscreen over exposed pads / NPTH holes
(including text boxes), solder-mask web between mask openings (pads with per-pad
solder_mask_margin overrides, and non-tented vias), and mask openings over other-net
copper (tracks and zone fills).

Limits (documented in README): glyphs are approximated by per-character boxes,
pad shapes are approximated by a circle or bounding rectangle, and opening-to-copper
bridging only looks at tracks and filled zones on the same side.
"""
from __future__ import annotations

import math

from ...ir import FAIL, PASS, WARNING, NOT_APPLICABLE, ERROR, SilkText
from ...models import Finding
from ..geometry import SpatialIndex, item_bbox, item_distance, rect_pad_item, point_in_poly, poly_bbox
from .base import Check, aggregate_state, finding, register

MAX_FINDINGS = 100
DEFAULT_SILK_PAD_MARGIN = 0.0  # extra keep-off distance from the mask opening, mm
TEXT_ADVANCE = 0.8  # estimated glyph advance / cap height for the KiCad stroke font
DEFAULT_MIN_TEXT_HEIGHT = 0.8  # mm; generic rule of thumb, override with options["min_silk_text_height_mm"]


def _rot_pt(x: float, y: float, deg: float) -> tuple[float, float]:
    th = math.radians(deg)
    return (x * math.cos(th) + y * math.sin(th), -x * math.sin(th) + y * math.cos(th))


def _margin(ctx, pad=None) -> float:
    """Mask expansion per side: option > per-pad override > board setup > 0 (KiCad default)."""
    opt = ctx.options.get("mask_margin_mm")
    if opt is not None:
        return float(opt)
    if pad is not None and getattr(pad, "mask_margin", None) is not None:
        return float(pad.mask_margin)
    mm = getattr(ctx.board, "mask_margin", None)
    return float(mm) if mm is not None else 0.0


def _pad_item(p) -> dict:
    # Non-square ovals/roundrects are treated as their bounding rect (documented approximation).
    if p.shape == "circle" or (p.shape == "oval" and abs(p.w - p.h) < 1e-6):
        return {"kind": "circle", "cx": p.x, "cy": p.y, "r": p.w / 2.0}
    return rect_pad_item(p.x, p.y, p.w, p.h, p.rot)


def _text_cells(t: SilkText) -> list[list[tuple[float, float]]]:
    """Approximate a silkscreen text as one rectangle per non-space character."""
    h = t.height or 1.0
    adv = TEXT_ADVANCE * h
    n = len(t.text)
    if n == 0:
        return []
    x0 = -n * adv / 2.0
    hw, hh = adv / 2.0, h / 2.0
    cells: list[list[tuple[float, float]]] = []
    for i, ch in enumerate(t.text):
        if ch.isspace():
            continue
        cx = x0 + (i + 0.5) * adv
        box = [(cx - hw, -hh), (cx + hw, -hh), (cx + hw, hh), (cx - hw, hh), (cx - hw, -hh)]
        pts = []
        for lx, ly in box:
            dx, dy = _rot_pt(lx, ly, t.rot)
            pts.append((t.x + dx, t.y + dy))
        cells.append(pts)
    return cells


def _via_open_on(v, side: str) -> bool:
    """True when the via has a solder-mask opening on this side. Vias without (tenting ...) are tented."""
    if not v.tenting:
        return False
    toks = set(v.tenting.split())
    if v.kind != "through":
        first = str(v.layers[0]) if v.layers else ""
        last = str(v.layers[-1]) if v.layers else ""
        if side == "F" and not first.startswith("F.Cu"):
            return False
        if side == "B" and not last.startswith("B.Cu"):
            return False
    if "none" in toks:
        return True
    return ("front" if side == "F" else "back") not in toks


def _openings(ctx, side: str, mask_only_pads: bool = True) -> list[dict]:
    """Mask openings on one board side: pads (with mask layer open) and non-tented vias."""
    b = ctx.board
    mask = f"{side}.Mask"
    out: list[dict] = []
    for fp in b.footprints:
        for p in fp.pads:
            if p.ptype == "np_thru_hole" or mask not in p.layers or p.w <= 0 or p.h <= 0:
                continue
            out.append({"label": f"{fp.ref}.{p.number}", "item": _pad_item(p), "margin": _margin(ctx, p),
                        "net": p.net_name, "kind": "pad", "line": p.line, "ref": fp.ref, "pad": p})
    for v in b.vias:
        if v.size <= 0 or not _via_open_on(v, side):
            continue
        lab = "via@" + "(" + f"{v.x:.2f}".rstrip("0").rstrip(".") + "," + f"{v.y:.2f}".rstrip("0").rstrip(".") + ")"
        out.append({"label": lab, "item": {"kind": "circle", "cx": v.x, "cy": v.y, "r": v.size / 2.0},
                    "margin": _margin(ctx), "net": v.net_name, "kind": "via", "line": v.line, "ref": "", "pad": None})
    return out


def _opening_points(it: dict) -> list[tuple[float, float]]:
    if it["kind"] == "circle":
        return [(it["cx"], it["cy"])]
    cx, cy, w, h = it["cx"], it["cy"], it["w"], it["h"]
    return [(cx, cy), (cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


@register
class SilkWidthCheck(Check):
    id = "silk_width"
    name = "Silkscreen line and text width"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.silk) + len(getattr(ctx.board, "silk_texts", []))) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        texts = getattr(b, "silk_texts", [])
        if not b.silk and not texts:
            return self.result(NOT_APPLICABLE, [], "No silkscreen graphics or text found")
        req = ctx.manufacturer.get("min_silk_width", 0.15)
        findings: list[Finding] = []
        unknown = 0
        total = 0
        for it in b.silk:
            if it.width <= 0:
                unknown += 1
                continue
            if it.width < req - 1e-6:
                total += 1
                if len(findings) >= MAX_FINDINGS:
                    continue
                x, y = it.pts[0]
                owner = f" on {it.ref}" if it.ref else ""
                findings.append(finding(
                    self.id, f"Silkscreen line {it.width:.3f} mm below {req:.3f} mm minimum{owner}",
                    state=WARNING, severity=WARNING, category="manufacturing",
                    explanation=f"{it.kind} on {it.layer}{owner} is stroked at {it.width:.3f} mm.",
                    why_it_matters="Lines thinner than the fab minimum may print faint, break up or be dropped.",
                    refs={"x": x, "y": y, "layer": it.layer, "ref": it.ref},
                    observed=round(it.width, 4), expected=req, unit="mm",
                    evidence="stroke width from the .kicad_pcb graphic",
                    suggested_fix=f"Increase the stroke width to at least {req:.3f} mm.",
                    repair_tier="B", repair_action=f"fix_silk_width:{it.line}:{req:.4f}:line",
                    confidence="high", artifact="pcb", source_file=b.file, source_line=it.line))
        texts_checked = 0
        min_h = float(ctx.options.get("min_silk_text_height_mm", DEFAULT_MIN_TEXT_HEIGHT))
        short = 0
        for t in texts:
            if t.height < min_h - 1e-6:
                short += 1
                if len(findings) < MAX_FINDINGS:
                    owner = f" on {t.ref}" if t.ref else ""
                    label = t.text if len(t.text) <= 24 else t.text[:23] + "…"
                    findings.append(finding(
                        self.id, f"Silkscreen text height {t.height:g} mm below {min_h:g} mm minimum{owner}",
                        state=WARNING, severity=WARNING, category="manufacturing",
                        explanation=f"{t.kind} text '{label}' on {t.layer}{owner} is {t.height:g} mm tall.",
                        why_it_matters="Very small silkscreen text is hard to read and may fill in at the fab.",
                        refs={"x": t.x, "y": t.y, "layer": t.layer, "ref": t.ref, "text": t.text},
                        observed=round(t.height, 4), expected=min_h, unit="mm",
                        evidence=f"font size from the .kicad_pcb; {min_h:g} mm is a general rule of thumb, not a verified fab limit",
                        suggested_fix="Enlarge the text if space allows, or hide it.",
                        repair_tier="B", confidence="medium", artifact="pcb", source_file=b.file, source_line=t.line))
            if t.width <= 0:
                unknown += 1
                continue
            texts_checked += 1
            if t.width < req - 1e-6:
                total += 1
                if len(findings) >= MAX_FINDINGS:
                    continue
                owner = f" on {t.ref}" if t.ref else ""
                label = t.text if len(t.text) <= 24 else t.text[:23] + "…"
                findings.append(finding(
                    self.id, f"Silkscreen text stroke {t.width:.3f} mm below {req:.3f} mm minimum{owner}",
                    state=WARNING, severity=WARNING, category="manufacturing",
                    explanation=f"{t.kind} text '{label}' on {t.layer}{owner} is stroked at {t.width:.3f} mm.",
                    why_it_matters="Text thinner than the fab minimum may become unreadable or be clipped.",
                    refs={"x": t.x, "y": t.y, "layer": t.layer, "ref": t.ref, "text": t.text},
                    observed=round(t.width, 4), expected=req, unit="mm",
                    evidence="font thickness from the .kicad_pcb text effects",
                    suggested_fix=f"Increase the text stroke thickness to at least {req:.3f} mm.",
                    repair_tier="B", repair_action=f"fix_silk_width:{t.line}:{req:.4f}:text",
                    confidence="high", artifact="pcb", source_file=b.file, source_line=t.line))
        state = aggregate_state(findings, PASS)
        msg = f"{len(b.silk)} silkscreen graphics and {texts_checked} text items checked, {total} below minimum width"
        if short:
            msg += f"; {short} text items below {min_h:g} mm height"
        if unknown:
            msg += f"; {unknown} had no stated width, so width was not checked for them"
        return self.result(state, findings, msg,
                           {"checked": len(b.silk) + texts_checked, "violations": total, "width_unknown": unknown,
                            "text_analysed": True, "texts_checked": texts_checked,
                            "height_violations": short, "min_text_height_mm": min_h},
                           units=len(b.silk) + texts_checked, artifacts=["pcb"])


@register
class SilkOverPadCheck(Check):
    id = "silk_over_pad"
    name = "Silkscreen over exposed pads and holes"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.silk) + len(getattr(ctx.board, "silk_texts", []))) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        texts = getattr(b, "silk_texts", [])
        if not b.silk and not texts:
            return self.result(NOT_APPLICABLE, [], "No silkscreen graphics or text found")
        keep_off = float(ctx.options.get("silk_pad_margin_mm", DEFAULT_SILK_PAD_MARGIN))
        findings: list[Finding] = []
        total = 0
        seen: set = set()
        texts_hit = 0
        for side in ("F", "B"):
            layer = f"{side}.Silkscreen"
            silk = [(i, s) for i, s in enumerate(b.silk) if s.layer == layer]
            side_texts = [(i, t) for i, t in enumerate(texts) if t.layer == layer]
            if not silk and not side_texts:
                continue
            targets = []
            for ref, p, item in _mask_pads(b, side):
                targets.append({"label": f"{ref}.{p.number}", "item": item, "kind": "pad", "margin": _margin(ctx, p)})
            for fp in b.footprints:  # unplated holes are open too
                for p in fp.pads:
                    if p.ptype == "np_thru_hole" and p.drill > 0:
                        targets.append({"label": f"{fp.ref}.{p.number} (NPTH)", "kind": "hole",
                                        "item": {"kind": "circle", "cx": p.x, "cy": p.y, "r": p.drill / 2.0}, "margin": 0.0})
            idx = SpatialIndex(cell=2.0)
            reach = max(keep_off, 0.25)
            for ti, t in enumerate(targets):
                bb = item_bbox(t["item"])
                pad = 0.6 + reach
                idx.add(ti, (bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad))
            for si, s in silk:
                hw = max(s.width, 0.0) / 2.0
                for a, c in _silk_segments(s):
                    seg = {"kind": "seg", "x1": a[0], "y1": a[1], "x2": c[0], "y2": c[1], "hw": hw}
                    sb = item_bbox(seg)
                    for ti in idx.query((sb[0] - keep_off, sb[1] - keep_off, sb[2] + keep_off, sb[3] + keep_off)):
                        t = targets[ti]
                        gap = item_distance(seg, t["item"]) - t["margin"]
                        if gap > 1e-9 and gap >= keep_off - 1e-6:
                            continue
                        key = ("g", si, ti)
                        if key in seen:
                            continue
                        seen.add(key)
                        total += 1
                        if len(findings) >= MAX_FINDINGS:
                            continue
                        overlap = max(-gap, 0.0)
                        owner = f" from {s.ref}" if s.ref else ""
                        findings.append(finding(
                            self.id, f"Silkscreen{owner} reaches {t['label']} on {layer} (overlap {overlap:.3f} mm)",
                            state=WARNING, severity=WARNING, category="manufacturing",
                            explanation=(f"A {s.kind} on {layer}{owner} comes within {max(gap, 0):.3f} mm of the "
                                         f"mask opening of {t['label']} (mask margin {t['margin']:.3f} mm)."),
                            why_it_matters=("Ink on a solderable pad hurts soldering; most fabs clip silkscreen "
                                            "off openings, which can leave the marking truncated or unreadable."),
                            refs={"x": (a[0] + c[0]) / 2, "y": (a[1] + c[1]) / 2, "layer": layer,
                                  "ref": s.ref, "target": t["label"]},
                            observed=round(max(gap, 0.0), 4), expected=keep_off, unit="mm",
                            evidence=f"segment-to-opening distance minus mask margin {t['margin']:.3f} mm",
                            suggested_fix="Shorten or move the silkscreen graphic away from the pad/hole.",
                            repair_tier="B", confidence="medium", artifact="pcb",
                            source_file=b.file, source_line=s.line))
            for ti_text, t in side_texts:
                cells = _text_cells(t)
                if not cells:
                    continue
                best: dict[int, tuple[float, float, float]] = {}
                h = t.height or 1.0
                for cell in cells:
                    cx = sum(p[0] for p in cell[:4]) / 4.0
                    cy = sum(p[1] for p in cell[:4]) / 4.0
                    cbox = rect_pad_item(cx, cy, TEXT_ADVANCE * h * 0.98, h * 0.98, t.rot)
                    sb = item_bbox(cbox)
                    for ti in idx.query((sb[0] - keep_off, sb[1] - keep_off, sb[2] + keep_off, sb[3] + keep_off)):
                        tgt = targets[ti]
                        gap = item_distance(cbox, tgt["item"]) - tgt["margin"]
                        if gap > 1e-9 and gap >= keep_off - 1e-6:
                            continue
                        if ti not in best or gap < best[ti][0]:
                            tx, ty = _item_center(tgt["item"])
                            best[ti] = (gap, (cx + tx) / 2.0, (cy + ty) / 2.0)
                for ti, (gap, mx, my) in best.items():
                    key = ("t", ti_text, side, ti)
                    if key in seen:
                        continue
                    seen.add(key)
                    total += 1
                    texts_hit += 1
                    if len(findings) >= MAX_FINDINGS:
                        continue
                    tgt = targets[ti]
                    overlap = max(-gap, 0.0)
                    label = t.text if len(t.text) <= 24 else t.text[:23] + "…"
                    owner = f" from {t.ref}" if t.ref else ""
                    findings.append(finding(
                        self.id, f"Silkscreen text '{label}'{owner} reaches {tgt['label']} on {layer} (overlap {overlap:.3f} mm)",
                        state=WARNING, severity=WARNING, category="manufacturing",
                        explanation=(f"Estimated glyph cells of {t.kind} text '{label}' on {layer}{owner} come within "
                                     f"{max(gap, 0):.3f} mm of the mask opening of {tgt['label']}. "
                                     f"Glyph strokes are approximated by character boxes."),
                        why_it_matters="Text ink on a pad hurts soldering or gets clipped by the fab, making the marking unreadable.",
                        refs={"x": mx, "y": my, "layer": layer, "ref": t.ref, "text": t.text, "target": tgt["label"]},
                        observed=round(max(gap, 0.0), 4), expected=keep_off, unit="mm",
                        evidence=f"estimated character-box distance minus mask margin {tgt['margin']:.3f} mm (approximation)",
                        suggested_fix="Move, shrink or hide the silkscreen text, or use a smaller text height.",
                        repair_tier="B", confidence="medium", artifact="pcb",
                        source_file=b.file, source_line=t.line))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings,
                           f"{len(b.silk)} graphics and {len(texts)} text items checked, {total} touching mask openings",
                           {"checked": len(b.silk) + len(texts), "violations": total,
                            "text_analysed": True, "text_violations": texts_hit,
                            "approximation": "character boxes for text, circle/bounding rect for pads"},
                           units=len(b.silk) + len(texts), artifacts=["pcb"])


@register
class MaskSliverCheck(Check):
    id = "mask_sliver"
    name = "Solder-mask web between openings (pads and vias)"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, sum(len(f.pads) for f in ctx.board.footprints) + len(ctx.board.vias)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        req = ctx.manufacturer.get("min_mask_sliver", 0.1)
        pairs: dict[tuple, dict] = {}
        openings_checked = 0
        overrides = 0
        for side in ("F", "B"):
            openings = _openings(ctx, side)
            openings_checked += len(openings)
            overrides += sum(1 for o in openings if o["kind"] == "pad" and o["pad"] is not None and getattr(o["pad"], "mask_margin", None) is not None)
            max_m = max([o["margin"] for o in openings] + [0.0])
            idx = SpatialIndex(cell=2.0)
            for i, o in enumerate(openings):
                bb = item_bbox(o["item"])
                pad = req + max_m * 2 + 0.05
                idx.add(i, (bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad))
            for i, oa in enumerate(openings):
                bb = item_bbox(oa["item"])
                pad = req + max_m * 2 + 0.05
                probe = (bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad)
                for j in idx.query(probe):
                    if j <= i:
                        continue
                    ob = openings[j]
                    if oa["net"] and oa["net"] == ob["net"]:
                        continue  # same net: merged opening is harmless
                    web = item_distance(oa["item"], ob["item"]) - oa["margin"] - ob["margin"]
                    if web >= req - 1e-6:
                        continue
                    key = tuple(sorted([oa["label"], ob["label"]]))
                    rec = pairs.setdefault(key, {"web": web, "sides": [], "oa": oa, "ob": ob})
                    rec["sides"].append(side)
                    if web < rec["web"]:
                        rec["web"] = web
                        rec["oa"], rec["ob"] = oa, ob
        findings: list[Finding] = []
        for key, rec in list(pairs.items())[:MAX_FINDINGS]:
            oa, ob = rec["oa"], rec["ob"]
            la, lb = oa["label"], ob["label"]
            web = rec["web"]
            merged = web < -1e-6
            touching = abs(web) <= 1e-6
            sides = "/".join(sorted(set(rec["sides"])))
            copper_gap = item_distance(oa["item"], ob["item"])
            action = ""
            if oa["kind"] == "pad" and ob["kind"] == "pad" and (oa["margin"] > 0 or ob["margin"] > 0) and copper_gap >= req - 1e-6:
                action = f"fix_mask_margin:{la},{lb}"
            if merged:
                title = f"Solder-mask openings of {la} and {lb} overlap (no mask dam, web {web:.3f} mm)"
                why = ("Overlapping openings remove the mask dam between different nets; solder can bridge them. "
                       "Reduce the mask margin or pad size, or confirm gang openings with the fab.")
                sev, state = ERROR, WARNING
            elif touching:
                title = f"Solder-mask openings of {la} and {lb} touch (0 mm web, no mask dam)"
                why = ("The openings just touch with zero web. KiCad's default rule allows this, but many fabs want "
                       "a positive mask dam or an explicit gang-opening note.")
                sev, state = WARNING, WARNING
            else:
                title = f"Solder-mask web {web:.3f} mm below {req:.3f} mm between {la} and {lb}"
                why = "Mask slivers narrower than the fab minimum peel off or are removed, leaving no dam."
                sev, state = WARNING, WARNING
            findings.append(finding(
                self.id, title, state=state, severity=sev, category="manufacturing",
                explanation=(f"Openings {la} ({oa['net'] or 'no net'}) and {lb} ({ob['net'] or 'no net'}) on side {sides}: "
                             f"mask web {web:.3f} mm (margins {oa['margin']:.3f} / {ob['margin']:.3f} mm, "
                             f"copper gap {copper_gap:.3f} mm)."),
                why_it_matters=why,
                refs={"x": _mid(oa, ob)[0], "y": _mid(oa, ob)[1], "openings": [la, lb], "side": sides,
                      "pads": [la, lb] if action else [],
                      "pad_lines": ({la: oa["line"], lb: ob["line"]} if action else {})},
                observed=round(max(web, 0.0), 4), expected=req, unit="mm",
                evidence="opening edge gap minus each opening's mask margin (shapes approximated by circle/bounding rect)",
                suggested_fix=("Reduce the mask expansion (set solder_mask_margin to 0 on these pads) or shrink the pads."
                               if action else "Reduce mask margin for these pads, shrink pads, or confirm gang openings with the fab."),
                repair_tier="B", repair_action=action, confidence="medium", artifact="pcb", source_file=b.file,
                source_line=oa["line"] or ob["line"]))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings,
                           f"{openings_checked} mask openings checked, {len(pairs)} narrow/touching/overlapping web(s)",
                           {"openings_checked": openings_checked, "violations": len(pairs),
                            "per_pad_mask_overrides_read": overrides, "via_openings_included": True},
                           units=max(1, openings_checked), artifacts=["pcb"])


@register
class MaskBridgeCheck(Check):
    id = "mask_bridge"
    name = "Solder-mask openings over other-net copper (zones and tracks)"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.vias) + sum(len(f.pads) for f in ctx.board.footprints)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        req = ctx.manufacturer.get("min_mask_sliver", 0.1)
        findings: list[Finding] = []
        seen: set = set()
        total = 0
        copper_items = 0
        checked = 0
        for side in ("F", "B"):
            cu = f"{side}.Cu"
            openings = _openings(ctx, side)
            if not openings:
                continue
            checked += len(openings)
            items: list[dict] = []
            for t in b.tracks:
                if t.layer != cu:
                    continue
                net = t.net_name or b.nets.get(t.net_id, "")
                if not net:
                    continue
                seg = {"kind": "seg", "x1": t.x1, "y1": t.y1, "x2": t.x2, "y2": t.y2, "hw": max(t.width, 0.0) / 2.0}
                items.append({"item": seg, "bbox": item_bbox(seg), "net": net, "what": "track", "line": t.line})
            for z in b.zones:
                if z.keepout:
                    continue
                net = z.net_name or b.nets.get(z.net_id, "")
                if not net:
                    continue
                for poly in z.filled.get(cu, []):
                    if len(poly) >= 3:
                        items.append({"poly": poly, "bbox": poly_bbox(poly), "net": net, "what": "zone fill", "line": z.line})
            copper_items += len(items)
            if not items:
                continue
            idx = SpatialIndex(cell=2.0)
            for ci, c in enumerate(items):
                bb = c["bbox"]
                idx.add(ci, (bb[0] - req - 0.6, bb[1] - req - 0.6, bb[2] + req + 0.6, bb[3] + req + 0.6))
            for op in openings:
                if not op["net"]:
                    continue
                m = op["margin"]
                ob = item_bbox(op["item"])
                probe = (ob[0] - req - m - 0.3, ob[1] - req - m - 0.3, ob[2] + req + m + 0.3, ob[3] + req + m + 0.3)
                for ci in idx.query(probe):
                    c = items[ci]
                    if c["net"] == op["net"]:
                        continue
                    gap: float | None = None
                    wx, wy = _item_center(op["item"])
                    if "poly" in c:
                        poly = c["poly"]
                        if any(point_in_poly(px, py, poly) for px, py in _opening_points(op["item"])):
                            gap = -1.0
                        else:
                            edges = [{"kind": "seg", "x1": a[0], "y1": a[1], "x2": b2[0], "y2": b2[1], "hw": 0.0}
                                     for a, b2 in zip(poly, poly[1:] + poly[:1])]
                            gap = min(item_distance(op["item"], e) for e in edges) - m
                    else:
                        gap = item_distance(op["item"], c["item"]) - m
                        wx = (c["item"]["x1"] + c["item"]["x2"]) / 2.0
                        wy = (c["item"]["y1"] + c["item"]["y2"]) / 2.0
                    if gap >= req - 1e-6:
                        continue
                    key = (side, op["label"], c["net"], c["what"], c["line"], round(wx, 1), round(wy, 1))
                    if key in seen:
                        continue
                    seen.add(key)
                    total += 1
                    if len(findings) >= MAX_FINDINGS:
                        continue
                    bridge = gap <= 1e-6
                    title = (f"Mask opening of {op['label']} exposes copper on net {c['net']} ({c['what']}, {cu})"
                             if bridge else
                             f"Mask web {gap:.3f} mm below {req:.3f} mm between opening of {op['label']} and net {c['net']} copper ({c['what']}, {cu})")
                    findings.append(finding(
                        self.id, title, state=FAIL if bridge else WARNING,
                        severity=ERROR if bridge else WARNING, category="manufacturing",
                        explanation=(f"The solder-mask opening of {op['label']} (net {op['net']}, margin {m:.3f} mm) "
                                     f"{'overlaps' if bridge else 'is only ' + format(gap, '.3f') + ' mm from'} copper on "
                                     f"net {c['net']} ({c['what']}) on {cu}."),
                        why_it_matters=("Exposed copper of another net inside a mask opening can bridge during soldering. "
                                        "KiCad's own solder_mask_bridge / solder_mask_sliver rules also flag this."),
                        refs={"x": wx, "y": wy, "side": side, "layer": cu, "net": op["net"], "copper_net": c["net"],
                              "opening": op["label"]},
                        observed=round(max(gap, 0.0), 4), expected=req, unit="mm",
                        evidence="opening shape (pad/via + mask margin) vs same-side track segments and filled zone polygons",
                        suggested_fix=("Reroute the track or add a zone clearance cutout; reduce the mask expansion if allowed."
                                       if bridge else "Increase the clearance between the opening and the other-net copper."),
                        repair_tier="B", confidence="medium", artifact="pcb", source_file=b.file,
                        source_line=op["line"] or c["line"]))
        if checked == 0:
            return self.result(NOT_APPLICABLE, [], "No solder-mask openings on board")
        state = aggregate_state(findings, PASS)
        return self.result(state, findings,
                           f"{checked} mask openings checked against {copper_items} same-side copper item(s), {total} bridge/sliver finding(s)",
                           {"openings_checked": checked, "copper_items": copper_items, "violations": total,
                            "mask_margin_mm": _margin(ctx)},
                           units=max(1, checked), artifacts=["pcb"])


def _mask_pads(board, side: str) -> list[tuple]:
    """Pads whose mask layer is open on this side: (footprint ref, pad, item)."""
    mask = f"{side}.Mask"
    out = []
    for fp in board.footprints:
        for p in fp.pads:
            if p.ptype == "np_thru_hole":
                continue
            if mask in p.layers and p.w > 0 and p.h > 0:
                out.append((fp.ref, p, _pad_item(p)))
    return out


def _silk_segments(item):
    for a, b in zip(item.pts, item.pts[1:]):
        yield a, b


def _mid(oa: dict, ob: dict) -> tuple[float, float]:
    ax, ay = _item_center(oa["item"])
    bx, by = _item_center(ob["item"])
    return ((ax + bx) / 2.0, (ay + by) / 2.0)


def _item_center(it: dict) -> tuple[float, float]:
    if it["kind"] == "circle":
        return (it["cx"], it["cy"])
    if it["kind"] == "seg":
        return ((it["x1"] + it["x2"]) / 2.0, (it["y1"] + it["y2"]) / 2.0)
    return (it["cx"], it["cy"])
