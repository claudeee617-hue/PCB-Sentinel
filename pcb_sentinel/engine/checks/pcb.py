"""PCB layout and geometry checks."""
from __future__ import annotations

import json
import math
import os

from ...ir import (
    FAIL, PASS, WARNING, BLOCKED, INCONCLUSIVE, NOT_APPLICABLE, ERROR, CRITICAL,
)
from ...models import Finding
from ..geometry import bbox_intersection, item_bbox, item_distance, point_in_poly
from .base import (
    Check, aggregate_state, finding, netclass_for, register, required_clearance,
    run_tool,
)


def native_drc_schema_issue(data) -> str:
    """Reject unknown report shapes rather than silently treating them as zero violations."""
    if not isinstance(data, dict):
        return "DRC JSON report root is not an object."
    for key in ("violations", "unconnected_items", "schematic_parity"):
        records = data.get(key)
        if not isinstance(records, list):
            return f"DRC JSON report is missing the required {key} array."
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                return f"DRC JSON {key} entry {index} is not a violation object."
            for field, expected in (("type", str), ("description", str), ("severity", str), ("items", list)):
                if not isinstance(record.get(field), expected):
                    return f"DRC JSON {key} entry {index} is missing a valid {field} field."
    return ""


@register
class PcbParseCheck(Check):
    id = "pcb_parse"
    name = "PCB parse and structure"
    category = "pcb"
    critical = True

    def plan_units(self, ctx):
        return max(1, len(ctx.board.footprints)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        findings: list[Finding] = []
        for e in b.parse_errors:
            findings.append(finding(self.id, "PCB parse error", state=FAIL, severity=ERROR, category="pcb",
                                    explanation=e, why_it_matters="Layout checks cannot be trusted if parsing failed.",
                                    evidence=e, artifact="pcb"))
        if not b.footprints:
            findings.append(finding(self.id, "No footprints found on PCB", state=INCONCLUSIVE, severity=WARNING,
                                    category="pcb", explanation="The PCB parsed but has no footprints.",
                                    why_it_matters="Connectivity and geometry checks need placed footprints.", evidence="footprint scan"))
        state = aggregate_state(findings, PASS)
        metrics = {
            "footprints": len(b.footprints), "pads": sum(len(f.pads) for f in b.footprints),
            "tracks": len(b.tracks), "vias": len(b.vias), "zones": len(b.zones),
            "nets": len([n for n in b.nets.values() if n]), "copper_layers": len(b.copper_layers),
            "edges": len(b.edges), "thickness_mm": b.thickness,
        }
        return self.result(state, findings, f"{len(b.footprints)} footprints, {len(b.tracks)} tracks, {len(b.vias)} vias",
                           metrics, units=max(1, len(b.footprints)))


@register
class NativeDrcCheck(Check):
    id = "native_drc"
    name = "Native KiCad DRC (kicad-cli)"
    category = "pcb"
    critical = True

    def plan_units(self, ctx):
        return 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        tool = ctx.toolchain.get("kicad-cli", {})
        if not tool.get("available"):
            note = tool.get("note") or "kicad-cli is not available"
            return self.result(BLOCKED, [finding(self.id, "Native DRC not run: kicad-cli is unavailable", state=BLOCKED,
                                                 severity=WARNING, category="pcb",
                                                 explanation=note,
                                                 why_it_matters="Internal geometry checks run instead, but they do not replace KiCad DRC.",
                                                 evidence=note, confidence="high")],
                               f"kicad-cli unavailable; internal geometry checks still run ({note[:160]})",
                               metrics={"tool_state": "BLOCKED", "reason": note})
        from ...tools import native_checks_unsupported_reason
        why_not = native_checks_unsupported_reason(tool)
        if why_not:
            return self.result(BLOCKED, [finding(self.id, "Native DRC not run: installed kicad-cli is too old", state=BLOCKED,
                                                 severity=WARNING, category="pcb", explanation=why_not,
                                                 why_it_matters="KiCad's own DRC engine did not run; internal checks still do.",
                                                 evidence=tool.get("version", ""), confidence="high")],
                               "kicad-cli too old for DRC; internal checks still run")
        from ...tools import staged_kicad
        rel = ctx.project.candidate.get("files", {}).get("pcb") or ""
        with staged_kicad(ctx.project.source_dir, prefix="pcbs_drc_") as (work, out_dir):
            pcb_path = (work / rel).resolve()
            out = str((out_dir / "drc.json").resolve())
            rc, so, se = run_tool([tool["path"], "pcb", "drc", "--format", "json", "-o", out, str(pcb_path)])
            raw = open(out, encoding="utf-8").read() if (rc == 0 and os.path.exists(out)) else ""
        if rc != 0 or not raw:
            return self.result(BLOCKED, [finding(self.id, "Native DRC failed to run", state=BLOCKED, severity=WARNING,
                                                 category="pcb", explanation=f"kicad-cli exited with code {rc}: {(se or so)[:300]}",
                                                 why_it_matters="DRC results are unavailable.", evidence=(se or so)[:500])],
                               "kicad-cli DRC failed")
        try:
            data = json.loads(raw)
        except Exception as e:
            return self.result(BLOCKED, [finding(self.id, "Native DRC report could not be parsed", state=BLOCKED,
                                                 severity=WARNING, category="pcb", explanation=str(e), evidence=out)],
                               "DRC report parse error")
        schema_issue = native_drc_schema_issue(data)
        if schema_issue:
            return self.result(BLOCKED, [finding(
                self.id, "Native DRC report schema is not recognized", state=BLOCKED,
                severity=WARNING, category="pcb", explanation=schema_issue,
                why_it_matters="An unknown native report format must not be interpreted as zero DRC or connectivity violations.",
                evidence=out, confidence="high",
            )], "DRC report schema compatibility is BLOCKED",
               metrics={"tool_state": "BLOCKED", "reason": schema_issue})
        findings: list[Finding] = []
        for key, label in (("violations", "DRC"), ("unconnected_items", "DRC unconnected"), ("schematic_parity", "DRC parity")):
            for v in data.get(key, []) or []:
                sev = str(v.get("severity", "warning")).lower()
                items = v.get("items", []) or []
                refs = {}
                if items and isinstance(items[0], dict):
                    pos = items[0].get("pos", {})
                    refs = {"x": pos.get("x"), "y": pos.get("y"), "layer": pos.get("layer"),
                            "items": [i.get("description", "") for i in items if isinstance(i, dict)]}
                findings.append(finding(
                    self.id, f"{label}: {v.get('type', 'violation')}", state=FAIL if sev == "error" else WARNING,
                    severity=ERROR if sev == "error" else WARNING, category="pcb",
                    explanation=v.get("description", ""), why_it_matters="KiCad DRC reported this layout rule violation.",
                    evidence="; ".join(i.get("description", "") for i in items if isinstance(i, dict)),
                    refs=refs, artifact="pcb", confidence="high",
                ))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(findings)} DRC violation(s)", {"violations": len(findings)}, artifacts=["pcb"])


@register
class BoardOutlineCheck(Check):
    id = "board_outline"
    name = "Board outline closure and geometry"
    category = "pcb"
    critical = True

    def plan_units(self, ctx):
        return max(1, len(ctx.board.edges)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        findings: list[Finding] = []
        if not b.edges:
            findings.append(finding(self.id, "Board outline missing (no Edge.Cuts geometry)", state=FAIL, severity=ERROR,
                                    category="pcb", explanation="No Edge.Cuts lines, arcs, rectangles or polygons were found.",
                                    why_it_matters="A board cannot be fabricated without a closed outline.",
                                    suggested_fix="Draw a closed board outline on the Edge.Cuts layer.", repair_tier="B",
                                    artifact="pcb"))
            return self.result(FAIL, findings, "Board outline missing", {"edges": 0}, units=1)
        # endpoint degree analysis
        deg: dict[tuple, int] = {}
        zero_len = 0
        for e in b.edges:
            for a, c in zip(e.pts, e.pts[1:]):
                if math.hypot(a[0] - c[0], a[1] - c[1]) < 1e-6:
                    zero_len += 1
                    continue
                ka = (round(a[0], 2), round(a[1], 2))
                kc = (round(c[0], 2), round(c[1], 2))
                deg[ka] = deg.get(ka, 0) + 1
                deg[kc] = deg.get(kc, 0) + 1
        open_ends = [k for k, d in deg.items() if d % 2 == 1]
        if open_ends:
            findings.append(finding(self.id, "Board outline is not closed", state=FAIL, severity=ERROR, category="pcb",
                                    explanation=f"{len(open_ends)} open outline endpoint(s) found.",
                                    why_it_matters="An open outline gives undefined board shape and breaks fabrication output.",
                                    refs={"x": open_ends[0][0], "y": open_ends[0][1], "open_endpoints": [list(k) for k in open_ends[:10]]},
                                    observed=len(open_ends), expected=0, suggested_fix="Close the Edge.Cuts outline.",
                                    repair_tier="B", artifact="pcb"))
        if zero_len:
            findings.append(finding(self.id, "Zero-length outline segment", state=WARNING, severity=WARNING, category="pcb",
                                    explanation=f"{zero_len} zero-length outline segment(s) found.",
                                    why_it_matters="Degenerate geometry can confuse CAM tools.", observed=zero_len, expected=0,
                                    suggested_fix="Remove duplicate outline points.", repair_tier="A"))
        bb = b.outline_bbox()
        if bb:
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            if w < 1 or h < 1:
                findings.append(finding(self.id, "Board outline is implausibly small", state=FAIL, severity=ERROR, category="pcb",
                                        explanation=f"Outline bounding box is {w:.2f} x {h:.2f} mm.",
                                        why_it_matters="This usually means the outline is incomplete or in wrong units.",
                                        observed=[round(w, 2), round(h, 2)], expected=">= 1 x 1 mm", unit="mm"))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, "Board outline is closed" if state == PASS else "Board outline issue(s)",
                           {"edges": len(b.edges), "outline_bbox": list(bb) if bb else None}, units=max(1, len(b.edges)))


@register
class ConnectivityCheck(Check):
    id = "connectivity"
    name = "Route graph connectivity (opens, unrouted, orphans, dangling)"
    category = "connectivity"
    critical = True

    def plan_units(self, ctx):
        if not ctx.board:
            return 1
        return max(1, len(ctx.route_graph().nets))

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        rg = ctx.route_graph()
        findings: list[Finding] = []
        eligible = 0
        for net, ng in rg.nets.items():
            if len(ng.pads) >= 2:
                eligible += 1
            orphan_tracks = {ti for comp in ng.orphan_components for ti in comp.tracks}
            if len(ng.pads) >= 2 and not ng.connected:
                for comp in ng.open_components:
                    pads = [ng.pads[i] for i in comp.pads]
                    pad_refs = [f"{p.ref}.{p.number}" for p in pads]
                    first = pads[0] if pads else None
                    title = f"Unrouted net {net}" if ng.unrouted else f"Open connection on net {net}"
                    findings.append(finding(
                        self.id, title, state=FAIL, severity=ERROR, category="connectivity",
                        explanation=f"Net {net} has {len(ng.pads)} pads but {len(ng.open_components) + 1} separate copper groups. Disconnected pads: {pad_refs}.",
                        why_it_matters="A disconnected pad will not be electrically connected on the fabricated board.",
                        refs={"net": net, "pads": pad_refs, "x": first.x if first else None, "y": first.y if first else None,
                              "layer": first.layers[0] if first and first.layers else None,
                              "components": len(ng.components)},
                        observed=len(ng.open_components) + 1, expected=1, unit="copper groups",
                        evidence="route graph union-find over pads, tracks, vias and zone fills",
                        suggested_fix="Route the missing connection or check the net assignment.", repair_tier="B",
                        confidence="high", artifact="pcb", source_file=b.file,
                        source_line=first.line if first else None,
                    ))
            for comp in ng.orphan_components:
                tracks = [ng.tracks[i] for i in comp.tracks]
                if not tracks:
                    continue
                t0 = tracks[0]
                single = len(tracks) == 1 and not comp.vias
                findings.append(finding(
                    self.id, f"Orphan copper island on net {net}", state=WARNING, severity=WARNING, category="connectivity",
                    explanation=f"{len(tracks)} track segment(s) on net {net} are not connected to any pad.",
                    why_it_matters="Orphan copper can act as an antenna or cause unexpected coupling.",
                    refs={"net": net, "track_index": comp.tracks[0] if single else None, "tracks": comp.tracks,
                          "x": t0.x1, "y": t0.y1, "layer": t0.layer, "line": t0.line},
                    observed=len(tracks), expected=0, unit="tracks",
                    evidence="route graph component with no pads",
                    suggested_fix="Delete the orphan track fragment." if single else "Review and remove orphan copper.",
                    repair_tier="A" if single else "B",
                    repair_action=f"remove_orphan_track:{comp.tracks[0]}" if single else "",
                    confidence="high", artifact="pcb", source_file=b.file, source_line=t0.line,
                ))
            for d in ng.dangling_endpoints:
                if d["track"] in orphan_tracks:
                    continue
                findings.append(finding(
                    self.id, f"Dangling track endpoint on net {net}", state=WARNING, severity=WARNING, category="connectivity",
                    explanation=f"A track on {d['layer']} ends at ({d['x']:.2f}, {d['y']:.2f}) without connecting to a pad, via or other track.",
                    why_it_matters="Dangling copper is usually an unfinished route and can cause coupling.",
                    refs={"net": net, "track_index": d["track"], "x": d["x"], "y": d["y"], "layer": d["layer"], "line": d["line"]},
                    suggested_fix="Finish the route or remove the dangling segment.", repair_tier="B",
                    repair_action=f"remove_dangling_track:{d['track']}",
                    confidence="medium", artifact="pcb", source_file=b.file, source_line=d["line"],
                ))
        state = aggregate_state(findings, PASS)
        metrics = dict(rg.stats)
        metrics["nets_checked"] = len(rg.nets)
        metrics["eligible_nets"] = eligible
        metrics["connected_nets"] = sum(1 for ng in rg.nets.values() if ng.connected)
        return self.result(state, findings, f"{eligible} eligible nets checked, {len(findings)} finding(s)", metrics,
                           units=max(1, len(rg.nets)), artifacts=["pcb"])


@register
class TrackWidthCheck(Check):
    id = "track_width"
    name = "Track width against net class and fab minimum"
    category = "geometry"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.tracks)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        if not b.tracks:
            return self.result(NOT_APPLICABLE, [], "No tracks on board")
        findings: list[Finding] = []
        mfg_min = ctx.manufacturer.get("min_track", 0.0)
        for i, t in enumerate(b.tracks):
            nc = netclass_for(ctx, t.net_name)
            nc_w = nc.track_width if nc else 0.25
            req = max(nc_w, mfg_min)
            if t.width < req - 1e-6:
                below_fab = t.width < mfg_min - 1e-6
                findings.append(finding(
                    self.id, f"Track width {t.width:.3f} mm below required {req:.3f} mm on net {t.net_name or '(no net)'}",
                    state=FAIL if below_fab else WARNING, severity=ERROR if below_fab else WARNING, category="geometry",
                    explanation=f"Track on {t.layer} is {t.width:.3f} mm wide. Net class '{nc.name if nc else 'Default'}' requires {nc_w:.3f} mm and the fab profile requires {mfg_min:.3f} mm.",
                    why_it_matters="Narrow tracks have higher resistance and may be etched away or rejected by the fab.",
                    refs={"net": t.net_name, "track_index": i, "x": (t.x1 + t.x2) / 2, "y": (t.y1 + t.y2) / 2,
                          "layer": t.layer, "line": t.line, "segment": [t.x1, t.y1, t.x2, t.y2]},
                    observed=round(t.width, 4), expected=round(req, 4), unit="mm",
                    evidence="track width from .kicad_pcb compared with net class and fab profile",
                    suggested_fix=f"Increase track width to at least {req:.3f} mm.",
                    repair_tier="A", repair_action=f"fix_track_width:{i}:{req:.4f}",
                    confidence="high", artifact="pcb", source_file=b.file, source_line=t.line,
                ))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(b.tracks)} tracks checked, {len(findings)} width issue(s)",
                           {"tracks_checked": len(b.tracks), "issues": len(findings)}, units=len(b.tracks), artifacts=["pcb"])


@register
class ClearanceCheck(Check):
    id = "clearance"
    name = "Copper clearance and short detection"
    category = "geometry"
    critical = True

    def plan_units(self, ctx):
        if not ctx.board:
            return 1
        return max(1, len(ctx.copper()["items"]))

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        data = ctx.copper()
        items = data["items"]
        index = data["index"]
        if not items:
            return self.result(NOT_APPLICABLE, [], "No copper items on board")
        max_req = max([ctx.manufacturer.get("min_clearance", 0.0)] +
                      [nc.clearance for nc in ctx.project.netclasses.values()] + [0.2])
        margin = max_req + 0.05
        findings: list[Finding] = []
        total = 0
        checked_pairs = 0
        seen_pairs = set()
        for it in items:
            if ctx.cancel_cb():
                break
            bb = item_bbox(it)
            q = index.query((bb[0] - margin, bb[1] - margin, bb[2] + margin, bb[3] + margin))
            for j in q:
                if j <= it["id"]:
                    continue
                other = items[j]
                if other["layer"] != it["layer"]:
                    continue
                if other["net"] == it["net"]:
                    continue
                pair = (it["id"], j)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                checked_pairs += 1
                req = required_clearance(ctx, it["net"], other["net"])
                gap = item_distance(it, other)
                if gap < req - 1e-6:
                    total += 1
                    if len(findings) >= 150:
                        continue
                    short = gap <= 0.02
                    ra, rb = it["ref"], other["ref"]
                    x = (ra.get("x", 0) + rb.get("x", 0)) / 2
                    y = (ra.get("y", 0) + rb.get("y", 0)) / 2
                    na = it["net"] if not it["net"].startswith("__nonet") else "(no net)"
                    nb = other["net"] if not other["net"].startswith("__nonet") else "(no net)"
                    findings.append(finding(
                        self.id, ("Short" if short else "Clearance violation") + f" between {na} and {nb} on {it['layer']}",
                        state=FAIL, severity=CRITICAL if short else ERROR, category="geometry",
                        explanation=f"Measured edge-to-edge gap is {max(gap, 0):.3f} mm" + (" (copper overlaps or touches)." if short else f", required {req:.3f} mm."),
                        why_it_matters="Insufficient clearance can cause shorts or etching defects on the fabricated board.",
                        refs={"x": x, "y": y, "layer": it["layer"], "net_a": it["net"], "net_b": other["net"],
                              "items": [ra, rb]},
                        observed=round(max(gap, 0.0), 4), expected=round(req, 4), unit="mm",
                        evidence="edge-to-edge distance between copper shapes on the same layer",
                        suggested_fix="Increase spacing or reroute one of the copper items.", repair_tier="B",
                        confidence="high", artifact="pcb", source_file=b.file,
                        source_line=ra.get("line") or rb.get("line"),
                    ))
            ctx.progress_cb(min(it["id"] + 1, len(items)), len(items))
        state = aggregate_state(findings, PASS)
        msg = f"{checked_pairs} copper pairs checked, {total} violation(s)"
        if total > len(findings):
            msg += f" (showing first {len(findings)})"
        return self.result(state, findings, msg,
                           {"items": len(items), "pairs_checked": checked_pairs, "violations": total,
                            "truncated": total > len(findings)}, units=len(items), artifacts=["pcb"])


@register
class CopperEdgeCheck(Check):
    id = "copper_edge"
    name = "Copper-to-board-edge clearance"
    category = "geometry"

    def plan_units(self, ctx):
        if not ctx.board:
            return 1
        return max(1, len(ctx.copper()["items"]))

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        if not b.edges:
            return self.result(NOT_APPLICABLE, [], "No board outline to measure against")
        edge_segs = []
        for e in b.edges:
            for a, c in zip(e.pts, e.pts[1:]):
                edge_segs.append({"kind": "seg", "x1": a[0], "y1": a[1], "x2": c[0], "y2": c[1], "hw": 0.0})
        req = ctx.manufacturer.get("edge_clearance", 0.3)
        items = ctx.copper()["items"]
        findings: list[Finding] = []
        total = 0
        for it in items:
            bb = item_bbox(it)
            # quick reject: only test items near outline bbox edge
            best = 1e9
            for es in edge_segs:
                if abs(es["x1"] - bb[0]) > 20 and abs(es["x2"] - bb[2]) > 20 and abs(es["y1"] - bb[1]) > 20 and abs(es["y2"] - bb[3]) > 20:
                    pass
                d = item_distance(it, es)
                if d < best:
                    best = d
                    if best < req - 1e-6:
                        break
            if best < req - 1e-6:
                total += 1
                if len(findings) >= 100:
                    continue
                r = it["ref"]
                findings.append(finding(
                    self.id, f"Copper too close to board edge on {it['layer']} ({it['net'] if not it['net'].startswith('__nonet') else 'no net'})",
                    state=FAIL, severity=ERROR, category="geometry",
                    explanation=f"Copper is {max(best, 0):.3f} mm from the board edge; required {req:.3f} mm.",
                    why_it_matters="Copper near the edge can be damaged during depanelization or routing.",
                    refs={"x": r.get("x"), "y": r.get("y"), "layer": it["layer"], "net": it["net"], "item": r},
                    observed=round(max(best, 0.0), 4), expected=req, unit="mm",
                    evidence="distance from copper item to Edge.Cuts segments",
                    suggested_fix="Move the copper inward or adjust the board outline.", repair_tier="B",
                    confidence="medium", artifact="pcb", source_file=b.file, source_line=r.get("line"),
                ))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(items)} copper items checked, {total} near-edge item(s)",
                           {"items": len(items), "violations": total}, units=max(1, len(items)), artifacts=["pcb"])


@register
class AnnularRingCheck(Check):
    id = "annular_ring"
    name = "Annular ring and drill size"
    category = "manufacturing"

    def plan_units(self, ctx):
        if not ctx.board:
            return 1
        return max(1, len(ctx.board.vias) + sum(1 for f in ctx.board.footprints for p in f.pads if p.drill > 0))

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        req_ring = ctx.manufacturer.get("min_annular", 0.13)
        min_drill = ctx.manufacturer.get("min_drill", 0.3)
        findings: list[Finding] = []
        checked = 0
        for i, v in enumerate(b.vias):
            checked += 1
            ring = (v.size - v.drill) / 2.0
            if ring < req_ring - 1e-6:
                findings.append(finding(
                    self.id, f"Via annular ring {ring:.3f} mm below {req_ring:.3f} mm",
                    state=FAIL, severity=ERROR, category="manufacturing",
                    explanation=f"Via at ({v.x:.2f}, {v.y:.2f}) has size {v.size:.3f} mm and drill {v.drill:.3f} mm, giving a {ring:.3f} mm ring.",
                    why_it_matters="A thin ring can break during drilling and cause open connections.",
                    refs={"x": v.x, "y": v.y, "net": v.net_name, "via_index": i, "line": v.line},
                    observed=round(ring, 4), expected=req_ring, unit="mm",
                    evidence="(via size - drill) / 2", suggested_fix="Increase via diameter or reduce drill size.",
                    repair_tier="B", repair_action=f"fix_via_size:{i}:{v.drill + 2 * req_ring:.4f}",
                    confidence="high", artifact="pcb", source_file=b.file, source_line=v.line))
            if v.drill < min_drill - 1e-6:
                findings.append(finding(
                    self.id, f"Via drill {v.drill:.3f} mm below fab minimum {min_drill:.3f} mm",
                    state=FAIL, severity=ERROR, category="manufacturing",
                    explanation=f"Via at ({v.x:.2f}, {v.y:.2f}) uses a {v.drill:.3f} mm drill.",
                    why_it_matters="The selected fab profile cannot drill this hole size reliably.",
                    refs={"x": v.x, "y": v.y, "net": v.net_name, "via_index": i, "line": v.line},
                    observed=round(v.drill, 4), expected=min_drill, unit="mm",
                    evidence="via drill from .kicad_pcb compared with fab profile",
                    suggested_fix="Increase the via drill to the fab minimum.", repair_tier="B",
                    artifact="pcb", source_file=b.file, source_line=v.line))
        for fp in b.footprints:
            for p in fp.pads:
                if p.drill <= 0:
                    continue
                checked += 1
                ring = (min(p.w, p.h) - p.drill) / 2.0
                if ring < req_ring - 1e-6:
                    findings.append(finding(
                        self.id, f"Pad annular ring {ring:.3f} mm below {req_ring:.3f} mm on {fp.ref}.{p.number}",
                        state=FAIL, severity=ERROR, category="manufacturing",
                        explanation=f"Pad {fp.ref}.{p.number} is {p.w:.3f} x {p.h:.3f} mm with a {p.drill:.3f} mm drill.",
                        why_it_matters="A thin pad ring can lift or break during soldering and drilling.",
                        refs={"ref": fp.ref, "pin": p.number, "x": p.x, "y": p.y, "line": p.line},
                        observed=round(ring, 4), expected=req_ring, unit="mm",
                        evidence="(min(pad width, pad height) - drill) / 2",
                        suggested_fix="Use a larger pad or a smaller drill.", repair_tier="B",
                        artifact="pcb", source_file=b.file, source_line=p.line))
                if p.drill < min_drill - 1e-6:
                    findings.append(finding(
                        self.id, f"Pad drill {p.drill:.3f} mm below fab minimum on {fp.ref}.{p.number}",
                        state=FAIL, severity=ERROR, category="manufacturing",
                        explanation=f"Pad {fp.ref}.{p.number} uses a {p.drill:.3f} mm drill; fab minimum is {min_drill:.3f} mm.",
                        why_it_matters="The selected fab profile cannot drill this hole size reliably.",
                        refs={"ref": fp.ref, "pin": p.number, "x": p.x, "y": p.y, "line": p.line},
                        observed=round(p.drill, 4), expected=min_drill, unit="mm",
                        suggested_fix="Use a larger drill or a different footprint.", repair_tier="B",
                        artifact="pcb", source_file=b.file, source_line=p.line))
        if checked == 0:
            return self.result(NOT_APPLICABLE, [], "No vias or drilled pads on board")
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{checked} holes checked, {len(findings)} annular/drill issue(s)",
                           {"holes_checked": checked, "issues": len(findings)}, units=checked, artifacts=["pcb"])


@register
class HoleSpacingCheck(Check):
    id = "hole_spacing"
    name = "Hole-to-hole spacing"
    category = "manufacturing"

    def plan_units(self, ctx):
        if not ctx.board:
            return 1
        return max(1, len(ctx.board.vias) + sum(1 for f in ctx.board.footprints for p in f.pads if p.drill > 0))

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        holes = []
        for i, v in enumerate(b.vias):
            holes.append({"x": v.x, "y": v.y, "d": v.drill, "kind": "via", "label": f"via@{v.x:.2f},{v.y:.2f}", "line": v.line, "net": v.net_name})
        for fp in b.footprints:
            for p in fp.pads:
                if p.drill > 0:
                    holes.append({"x": p.x, "y": p.y, "d": p.drill, "kind": "pad", "label": f"{fp.ref}.{p.number}", "line": p.line, "net": p.net_name})
        if len(holes) < 2:
            return self.result(NOT_APPLICABLE, [], "Fewer than two holes on board")
        base_req = ctx.manufacturer.get("min_hole_to_hole", 0.25)
        pad_req = ctx.manufacturer.get("min_pad_hole_to_hole", base_req)
        via_req = ctx.manufacturer.get("min_via_hole_to_hole", base_req)
        findings: list[Finding] = []
        total = 0
        for i in range(len(holes)):
            a = holes[i]
            for j in range(i + 1, len(holes)):
                c = holes[j]
                if a["kind"] == "pad" and c["kind"] == "pad":
                    req = pad_req
                elif a["kind"] == "via" and c["kind"] == "via":
                    req = via_req
                else:
                    req = max(pad_req, via_req)  # mixed pair: use the stricter rule
                dist = math.hypot(a["x"] - c["x"], a["y"] - c["y"])
                gap = dist - (a["d"] + c["d"]) / 2.0
                if gap < req - 1e-6:
                    total += 1
                    if len(findings) >= 100:
                        continue
                    findings.append(finding(
                        self.id, f"Hole-to-hole spacing {max(gap, 0):.3f} mm below {req:.3f} mm ({a['label']} / {c['label']})",
                        state=FAIL, severity=ERROR, category="manufacturing",
                        explanation=f"Holes {a['label']} (drill {a['d']:.3f} mm) and {c['label']} (drill {c['d']:.3f} mm) are {dist:.3f} mm apart centre-to-centre.",
                        why_it_matters="Holes that are too close can break into each other and damage the board.",
                        refs={"x": (a["x"] + c["x"]) / 2, "y": (a["y"] + c["y"]) / 2, "holes": [a["label"], c["label"]]},
                        observed=round(max(gap, 0.0), 4), expected=req, unit="mm",
                        evidence="centre distance minus hole radii", suggested_fix="Move one hole or reduce drill sizes.",
                        repair_tier="B", confidence="high", artifact="pcb", source_file=b.file, source_line=a["line"] or c["line"]))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(holes)} holes checked, {total} spacing issue(s)",
                           {"holes_checked": len(holes), "violations": total,
                            "min_hole_to_hole": base_req, "min_pad_hole_to_hole": pad_req,
                            "min_via_hole_to_hole": via_req}, units=len(holes), artifacts=["pcb"])


@register
class CourtyardOverlapCheck(Check):
    id = "courtyard_overlap"
    name = "Footprint courtyard overlap"
    category = "pcb"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.footprints)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        fps = [f for f in b.footprints if f.courtyard]
        findings: list[Finding] = []
        for i in range(len(fps)):
            a = fps[i]
            for j in range(i + 1, len(fps)):
                c = fps[j]
                if a.side != c.side:
                    continue
                inter = bbox_intersection(a.courtyard, c.courtyard)
                if inter:
                    area = (inter[2] - inter[0]) * (inter[3] - inter[1])
                    if area > 0.01:
                        findings.append(finding(
                            self.id, f"Courtyard overlap between {a.ref} and {c.ref}",
                            state=WARNING, severity=WARNING, category="pcb",
                            explanation=f"Courtyards of {a.ref} ({a.fp_name}) and {c.ref} ({c.fp_name}) overlap by {area:.2f} mm² on side {a.side}.",
                            why_it_matters="Overlapping courtyards mean parts may collide during assembly.",
                            refs={"x": (inter[0] + inter[2]) / 2, "y": (inter[1] + inter[3]) / 2, "refs": [a.ref, c.ref],
                                  "layer": a.layer},
                            observed=round(area, 3), expected=0, unit="mm²",
                            evidence="courtyard bounding boxes from CrtYd layers (fallback: pad extents)",
                            suggested_fix="Move one component or choose a smaller footprint.", repair_tier="B",
                            confidence="medium", artifact="pcb", source_file=b.file, source_line=a.line))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(fps)} footprints checked, {len(findings)} overlap(s)",
                           {"footprints_checked": len(fps), "overlaps": len(findings)}, units=max(1, len(fps)), artifacts=["pcb"])


@register
class ViaChecks(Check):
    id = "via_checks"
    name = "Via dimensions, type and via-in-pad"
    category = "geometry"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.vias)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        if not b.vias:
            return self.result(NOT_APPLICABLE, [], "No vias on board")
        findings: list[Finding] = []
        smd_pads = [(fp, p) for fp in b.footprints for p in fp.pads if p.ptype == "smd"]
        for i, v in enumerate(b.vias):
            nc = netclass_for(ctx, v.net_name)
            if nc and v.size < nc.via_diameter - 1e-6:
                findings.append(finding(
                    self.id, f"Via diameter {v.size:.3f} mm below net class {nc.via_diameter:.3f} mm",
                    state=WARNING, severity=WARNING, category="geometry",
                    explanation=f"Via at ({v.x:.2f}, {v.y:.2f}) on net {v.net_name} is smaller than net class '{nc.name}'.",
                    why_it_matters="Smaller vias have higher resistance and inductance than the design intended.",
                    refs={"x": v.x, "y": v.y, "net": v.net_name, "via_index": i, "line": v.line},
                    observed=round(v.size, 4), expected=nc.via_diameter, unit="mm",
                    suggested_fix="Use the net class via diameter.", repair_tier="B",
                    repair_action=f"fix_via_size:{i}:{nc.via_diameter:.4f}",
                    artifact="pcb", source_file=b.file, source_line=v.line))
            if nc and v.drill < nc.via_drill - 1e-6:
                findings.append(finding(
                    self.id, f"Via drill {v.drill:.3f} mm below net class {nc.via_drill:.3f} mm",
                    state=WARNING, severity=WARNING, category="geometry",
                    explanation=f"Via at ({v.x:.2f}, {v.y:.2f}) on net {v.net_name} uses a smaller drill than net class '{nc.name}'.",
                    why_it_matters="Smaller drills may not match the intended process.",
                    refs={"x": v.x, "y": v.y, "net": v.net_name, "via_index": i, "line": v.line},
                    observed=round(v.drill, 4), expected=nc.via_drill, unit="mm",
                    suggested_fix="Use the net class via drill.", repair_tier="B",
                    artifact="pcb", source_file=b.file, source_line=v.line))
            if v.kind in ("blind", "micro"):
                findings.append(finding(
                    self.id, f"{v.kind.capitalize()} via requires special fabrication",
                    state=WARNING, severity=WARNING, category="manufacturing",
                    explanation=f"Via at ({v.x:.2f}, {v.y:.2f}) spans layers {v.layers}.",
                    why_it_matters="Blind and micro vias cost more and are not supported by every fab profile.",
                    refs={"x": v.x, "y": v.y, "net": v.net_name, "via_index": i, "line": v.line},
                    suggested_fix="Confirm the fab supports blind/micro vias or convert to through vias.",
                    repair_tier="B", artifact="pcb", source_file=b.file, source_line=v.line))
            for fp, p in smd_pads:
                if abs(v.x - p.x) <= p.w / 2 and abs(v.y - p.y) <= p.h / 2:
                    findings.append(finding(
                        self.id, f"Via in SMD pad {fp.ref}.{p.number}",
                        state=WARNING, severity=WARNING, category="manufacturing",
                        explanation=f"Via at ({v.x:.2f}, {v.y:.2f}) sits inside SMD pad {fp.ref}.{p.number}.",
                        why_it_matters="Via-in-pad can wick solder away and cause weak joints unless the via is filled and capped.",
                        refs={"x": v.x, "y": v.y, "ref": fp.ref, "pin": p.number, "net": v.net_name},
                        suggested_fix="Move the via outside the pad or use a filled/capped via process.",
                        repair_tier="B", confidence="medium", artifact="pcb", source_file=b.file, source_line=v.line))
                    break
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(b.vias)} vias checked, {len(findings)} finding(s)",
                           {"vias_checked": len(b.vias), "issues": len(findings)}, units=len(b.vias), artifacts=["pcb"])


@register
class ZoneChecks(Check):
    id = "zone_checks"
    name = "Copper zone fill and island checks"
    category = "geometry"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.zones)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        zones = [z for z in b.zones if not z.keepout]
        if not zones:
            return self.result(NOT_APPLICABLE, [], "No copper zones on board")
        findings: list[Finding] = []
        for zi, z in enumerate(zones):
            if not z.filled:
                findings.append(finding(
                    self.id, f"Zone on net {z.net_name or '(none)'} is not filled",
                    state=WARNING, severity=WARNING, category="geometry",
                    explanation=f"Zone on layers {z.layers} has no filled polygons in the saved PCB file.",
                    why_it_matters="An unfilled zone provides no copper connection or shielding.",
                    refs={"net": z.net_name, "layers": z.layers, "line": z.line,
                          "x": z.polygon[0][0] if z.polygon else None, "y": z.polygon[0][1] if z.polygon else None},
                    suggested_fix="Refill zones in KiCad (Edit > Fill All Zones). kicad-cli has no zone-fill command, so this step is manual.",
                    repair_tier="B", confidence="high",
                    artifact="pcb", source_file=b.file, source_line=z.line))
                continue
            pads = [p for fp in b.footprints for p in fp.pads if p.net_name == z.net_name]
            tracks = [t for t in b.tracks if t.net_name == z.net_name]
            vias = [v for v in b.vias if v.net_name == z.net_name]
            for layer, polys in z.filled.items():
                for pi, poly in enumerate(polys):
                    connected = False
                    for p in pads:
                        if layer in p.layers or p.ptype in ("thru_hole", "np_thru_hole") or "*.Cu" in p.layers:
                            if point_in_poly(p.x, p.y, poly):
                                connected = True
                                break
                    if not connected:
                        for t in tracks:
                            if t.layer == layer and (point_in_poly(t.x1, t.y1, poly) or point_in_poly(t.x2, t.y2, poly)):
                                connected = True
                                break
                    if not connected:
                        for v in vias:
                            if point_in_poly(v.x, v.y, poly):
                                connected = True
                                break
                    if not connected:
                        findings.append(finding(
                            self.id, f"Isolated copper island in zone on net {z.net_name} ({layer})",
                            state=WARNING, severity=WARNING, category="geometry",
                            explanation=f"Filled polygon {pi} on {layer} does not touch any pad, track or via of net {z.net_name}.",
                            why_it_matters="Isolated copper islands can radiate noise and should be removed or stitched.",
                            refs={"net": z.net_name, "layer": layer, "line": z.line,
                                  "x": poly[0][0] if poly else None, "y": poly[0][1] if poly else None},
                            suggested_fix="Remove islands in zone settings or add stitching vias.", repair_tier="B",
                            confidence="medium", artifact="pcb", source_file=b.file, source_line=z.line))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(zones)} zones checked, {len(findings)} finding(s)",
                           {"zones_checked": len(zones), "issues": len(findings)}, units=len(zones), artifacts=["pcb"])
