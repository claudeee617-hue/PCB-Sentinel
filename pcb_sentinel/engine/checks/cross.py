"""Cross-artifact consistency checks: schematic/PCB, Gerber, drill, BOM, placement, 3D."""
from __future__ import annotations

import math
from collections import Counter

from ...ir import (
    FAIL, PASS, WARNING, BLOCKED, INCONCLUSIVE, NOT_APPLICABLE, ERROR, INFO,
)
from ...models import Finding
from ...parsers.models3d import model_world_bbox
from .base import Check, aggregate_state, finding, register


def _norm(s: str) -> str:
    return " ".join((s or "").strip().lower().split())


def _fp_short(name: str) -> str:
    return (name or "").split(":")[-1].strip().lower()


@register
class SchPcbParityCheck(Check):
    id = "sch_pcb_parity"
    name = "Schematic-to-PCB netlist and footprint parity"
    category = "cross"
    critical = True

    def plan_units(self, ctx):
        if not ctx.sch or not ctx.board:
            return 1
        return max(1, len(ctx.sch.nets) + len(ctx.board.nets))

    def run(self, ctx):
        sch, b = ctx.sch, ctx.board
        if sch is None or b is None:
            return self.result(NOT_APPLICABLE, [], "Both schematic and PCB are required for parity checks")
        if not sch.nets:
            return self.result(BLOCKED, [finding(self.id, "Schematic connectivity unavailable", state=BLOCKED,
                                                 severity=WARNING, category="cross",
                                                 explanation="No nets could be extracted from the schematic, so parity cannot be compared.",
                                                 why_it_matters="Without schematic connectivity, schematic-to-PCB mismatches stay hidden.",
                                                 evidence="schematic net extraction returned 0 nets")],
                               "Schematic connectivity unavailable")
        findings: list[Finding] = []
        # KiCad writes a root-sheet local net on the PCB with a leading slash
        # (label MOTOR_MID -> PCB net /MOTOR_MID), so compare without it.
        def _norm_net(name: str) -> str:
            return name[1:] if name.startswith("/") else name

        sch_map = {_norm_net(net): {f"{r}.{p}" for r, p in pins} for net, pins in sch.nets.items()}
        pcb_map: dict[str, set[str]] = {}
        for fp in b.footprints:
            for p in fp.pads:
                if p.net_name:
                    pcb_map.setdefault(_norm_net(p.net_name), set()).add(f"{fp.ref}.{p.number}")
        # footprint references: a part on the board must be in the schematic even
        # when it is kept out of the BOM (for example a mounting hole).
        sch_refs = {s.ref for s in sch.symbols if not s.is_power and s.on_board}
        pcb_refs = {f.ref for f in b.footprints}
        for ref in sorted(sch_refs - pcb_refs):
            s = next((x for x in sch.symbols if x.ref == ref), None)
            findings.append(finding(
                self.id, f"Schematic component {ref} is missing on the PCB", state=FAIL, severity=ERROR, category="cross",
                explanation=f"{ref} ({s.value if s else ''}) exists in the schematic but no footprint with this reference is on the PCB.",
                why_it_matters="The component will not be placed or routed on the board.",
                refs={"ref": ref, "x": s.x if s else None, "y": s.y if s else None},
                suggested_fix="Update the PCB from the schematic or add the missing footprint.", repair_tier="B",
                confidence="high", artifact="schematic", source_file=sch.file, source_line=s.line if s else None))
        for ref in sorted(pcb_refs - sch_refs):
            fp = b.refs().get(ref)
            findings.append(finding(
                self.id, f"PCB footprint {ref} is not in the schematic", state=WARNING, severity=WARNING, category="cross",
                explanation=f"Footprint {ref} ({fp.fp_name if fp else ''}) exists on the PCB but not in the schematic.",
                why_it_matters="Extra footprints are not in the BOM and may be leftover or mechanical parts.",
                refs={"ref": ref, "x": fp.x if fp else None, "y": fp.y if fp else None},
                suggested_fix="Remove the footprint or add it to the schematic.", repair_tier="B",
                confidence="high", artifact="pcb", source_file=b.file, source_line=fp.line if fp else None))
        # net comparison with pin-set fallback matching
        pcb_net_names = set(b.nets.values())
        matched_pcb: set[str] = set()
        matched_sch: set[str] = set()
        for net in sorted(sch_map):
            pins = sch_map[net]
            if net in pcb_map:
                matched_sch.add(net)
                matched_pcb.add(net)
                pcb_pins = pcb_map[net]
                for pin in sorted(pins - pcb_pins):
                    ref, num = pin.split(".", 1)
                    fp = b.refs().get(ref)
                    pad = next((p for p in fp.pads if p.number == num), None) if fp else None
                    findings.append(finding(
                        self.id, f"Pad {pin} is not assigned to net {net} on the PCB", state=FAIL, severity=ERROR, category="cross",
                        explanation=f"The schematic connects {pin} to net {net}, but the PCB pad has net '{pad.net_name if pad else '(missing pad)'}'.",
                        why_it_matters="The PCB copper will not match the schematic circuit.",
                        refs={"net": net, "ref": ref, "pin": num, "x": pad.x if pad else (fp.x if fp else None),
                              "y": pad.y if pad else (fp.y if fp else None)},
                        observed=pad.net_name if pad else None, expected=net,
                        suggested_fix="Update the PCB from the schematic (Tools > Update PCB from Schematic).",
                        repair_tier="C",
                        repair_action=(f"assign_pad_net:{ref}:{num}:{net}" if pad is not None and net in pcb_net_names else ""),
                        confidence="high", artifact="pcb", source_file=b.file,
                        source_line=pad.line if pad else None))
                for pin in sorted(pcb_pins - pins):
                    ref, num = pin.split(".", 1)
                    fp = b.refs().get(ref)
                    pad = next((p for p in fp.pads if p.number == num), None) if fp else None
                    findings.append(finding(
                        self.id, f"PCB pad {pin} is on net {net} but the schematic does not connect it there",
                        state=FAIL, severity=ERROR, category="cross",
                        explanation=f"PCB pad {pin} has net {net}, but the schematic net {net} contains {sorted(pins)}.",
                        why_it_matters="The PCB copper will not match the schematic circuit.",
                        refs={"net": net, "ref": ref, "pin": num, "x": pad.x if pad else None, "y": pad.y if pad else None},
                        suggested_fix="Update the PCB from the schematic and review manual net edits.",
                        repair_tier="C", confidence="high", artifact="pcb", source_file=b.file,
                        source_line=pad.line if pad else None))
                continue
            # try match by identical pin set (net renamed)
            alt = next((pn for pn, pp in pcb_map.items() if pn not in matched_pcb and pp == pins), None)
            if alt:
                matched_sch.add(net)
                matched_pcb.add(alt)
                findings.append(finding(
                    self.id, f"Net name differs between schematic and PCB: {net} vs {alt}", state=WARNING,
                    severity=WARNING, category="cross",
                    explanation=f"Schematic net {net} and PCB net {alt} connect the same pins {sorted(pins)}.",
                    why_it_matters="Different net names make cross-probing and review harder.",
                    refs={"net": net, "pcb_net": alt, "pins": sorted(pins)},
                    suggested_fix="Update the PCB from the schematic to sync net names.", repair_tier="B",
                    confidence="medium"))
            else:
                findings.append(finding(
                    self.id, f"Schematic net {net} is missing on the PCB", state=FAIL, severity=ERROR, category="cross",
                    explanation=f"Net {net} connects {sorted(pins)} in the schematic but no PCB pad carries this net.",
                    why_it_matters="Connections from the schematic are not present on the board.",
                    refs={"net": net, "pins": sorted(pins)},
                    suggested_fix="Update the PCB from the schematic.", repair_tier="C", confidence="high",
                    artifact="schematic", source_file=sch.file))
        for net in sorted(set(pcb_map) - matched_pcb):
            pins = pcb_map[net]
            findings.append(finding(
                self.id, f"PCB net {net} is not in the schematic", state=WARNING, severity=WARNING, category="cross",
                explanation=f"PCB net {net} connects {sorted(pins)} but no matching schematic net exists.",
                why_it_matters="Extra nets may be manual copper edits or stale PCB data.",
                refs={"net": net, "pins": sorted(pins)},
                suggested_fix="Update the PCB from the schematic and review manual edits.", repair_tier="C",
                confidence="high", artifact="pcb", source_file=b.file))
        state = aggregate_state(findings, PASS)
        metrics = {
            "schematic_nets": len(sch_map), "pcb_nets": len(pcb_map),
            "matched_nets": len(matched_sch), "mismatches": len(findings),
            "schematic_refs": len(sch_refs), "pcb_refs": len(pcb_refs),
        }
        return self.result(state, findings, f"{len(matched_sch)}/{len(sch_map)} schematic nets matched on PCB",
                           metrics, units=max(1, len(sch_map) + len(pcb_map)), artifacts=["schematic", "pcb"])


@register
class GerberCompletenessCheck(Check):
    id = "gerber_completeness"
    name = "Gerber layer completeness and parsing"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.gerbers))

    def run(self, ctx):
        p = ctx.project
        b = ctx.board
        gerbers = p.gerbers
        if not gerbers and b is None:
            return self.result(NOT_APPLICABLE, [], "No Gerber files and no PCB in project")
        findings: list[Finding] = []
        if not gerbers:
            findings.append(finding(self.id, "No Gerber files found in project", state=WARNING, severity=WARNING,
                                    category="manufacturing",
                                    explanation="The project has no Gerber fabrication outputs.",
                                    why_it_matters="Manufacturing checks cannot inspect what the fabricator would receive.",
                                    suggested_fix="Export Gerbers from KiCad and re-import the project ZIP.",
                                    repair_tier="A", repair_action="regenerate_exports", confidence="high"))
            return self.result(WARNING, findings, "No Gerber files; manufacturing checks limited",
                               {"expected": 0, "present": 0, "missing": 0}, units=1)
        for g in gerbers:
            if g.ambiguous or not g.layer:
                findings.append(finding(
                    self.id, f"Gerber layer mapping is ambiguous for {g.file}", state=INCONCLUSIVE, severity=WARNING,
                    category="manufacturing",
                    explanation=f"Could not reliably classify {g.file} as a specific board layer.",
                    why_it_matters="Wrong layer mapping can hide missing or swapped layers.",
                    refs={"file": g.file}, suggested_fix="Rename the file with a standard layer name or add X2 FileFunction attributes.",
                    repair_tier="B", confidence="medium", artifact="fabrication"))
            for w in g.warnings[:5]:
                findings.append(finding(self.id, f"Gerber parse warning in {g.file}", state=WARNING, severity=INFO,
                                        category="manufacturing", explanation=w,
                                        why_it_matters="Approximations reduce comparison accuracy.",
                                        refs={"file": g.file}, evidence=w, confidence="medium"))
        if b is not None:
            expected = list(b.copper_layers) + ["F.Mask", "B.Mask", "Edge.Cuts"]
            # A silkscreen layer is required only when the board draws something on
            # it: KiCad plots no file for an empty layer, and that is not a defect.
            drawn_silk = {f"{side}.Silkscreen" for side in ("F", "B")
                          if any(s.layer == f"{side}.Silkscreen" for s in b.silk)
                          or any(t.layer == f"{side}.Silkscreen" for t in b.silk_texts)}
            expected += sorted(drawn_silk)
            has_smd_f = any(p.ptype == "smd" and p.layers and any(l.startswith("F.") for l in p.layers) for f in b.footprints for p in f.pads)
            has_smd_b = any(p.ptype == "smd" and p.layers and any(l.startswith("B.") for l in p.layers) for f in b.footprints for p in f.pads)
            if has_smd_f:
                expected.append("F.Paste")
            if has_smd_b:
                expected.append("B.Paste")
            present = {g.layer for g in gerbers if g.layer}
            for layer in expected:
                if layer not in present:
                    findings.append(finding(
                        self.id, f"Gerber layer {layer} is missing", state=WARNING, severity=WARNING,
                        category="manufacturing",
                        explanation=f"The PCB has layer {layer}, but no Gerber file maps to it.",
                        why_it_matters="The fabricator needs every copper, mask, silk, paste and outline layer.",
                        refs={"layer": layer}, suggested_fix=f"Export the {layer} Gerber layer.",
                        repair_tier="A", repair_action="regenerate_exports", confidence="high"))
            for layer in sorted(present - set(expected)):
                if layer.endswith(".Silkscreen") and layer not in drawn_silk:
                    continue  # an empty silkscreen layer may still be plotted
                findings.append(finding(self.id, f"Unexpected Gerber layer {layer}", state=WARNING, severity=INFO,
                                        category="manufacturing",
                                        explanation=f"Gerber layer {layer} has no matching layer in the native PCB.",
                                        why_it_matters="Extra layers may be stale exports from another design.",
                                        refs={"layer": layer}, confidence="medium"))
            metrics = {"expected": len(expected), "present": len(present & set(expected)),
                       "missing": len(set(expected) - present), "ambiguous": sum(1 for g in gerbers if g.ambiguous or not g.layer),
                       "files": len(gerbers)}
        else:
            metrics = {"expected": 0, "present": len(gerbers), "missing": 0,
                       "ambiguous": sum(1 for g in gerbers if g.ambiguous or not g.layer), "files": len(gerbers)}
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{metrics['present']}/{metrics['expected']} expected Gerber layers present",
                           metrics, units=max(1, len(gerbers)), artifacts=["fabrication"])


def _aligned_gerber_extents(ext, outline_bb):
    """Gerber Y grows up, the PCB IR grows down: pick the frame that fits the outline."""
    flip = (ext[0], -ext[3], ext[2], -ext[1])
    return min((ext, flip), key=lambda v: max(abs(v[i] - outline_bb[i]) for i in range(4)))


@register
class GerberVsPcbCheck(Check):
    id = "gerber_vs_pcb"
    name = "Gerber geometry vs native PCB"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.gerbers))

    def run(self, ctx):
        p = ctx.project
        b = ctx.board
        if b is None or not p.gerbers:
            return self.result(NOT_APPLICABLE, [], "Both PCB and Gerber files are required")
        findings: list[Finding] = []
        outline_bb = b.outline_bbox()
        tol = 0.5
        by_layer: dict[str, list] = {}
        for g in p.gerbers:
            if g.layer:
                by_layer.setdefault(g.layer, []).append(g)
        # outline comparison
        if outline_bb:
            for g in by_layer.get("Edge.Cuts", []):
                if g.extents:
                    ex = _aligned_gerber_extents(g.extents, outline_bb)
                    diffs = [abs(ex[i] - outline_bb[i]) for i in range(4)]
                    if max(diffs) > tol:
                        findings.append(finding(
                            self.id, f"Board outline mismatch between native PCB and {g.file}", state=FAIL,
                            severity=ERROR, category="manufacturing",
                            explanation=f"Native outline bbox {tuple(round(v, 2) for v in outline_bb)} vs Gerber bbox {tuple(round(v, 2) for v in ex)}.",
                            why_it_matters="The fabricator would cut a different board shape than the design.",
                            refs={"file": g.file, "layer": "Edge.Cuts", "x": ex[0], "y": ex[1]},
                            observed=[round(v, 3) for v in ex], expected=[round(v, 3) for v in outline_bb], unit="mm",
                            evidence="bounding box comparison", suggested_fix="Regenerate Gerbers from the current PCB.",
                            repair_tier="A", repair_action="regenerate_exports", confidence="high"))
        # copper layers
        for layer in b.copper_layers:
            gs = by_layer.get(layer, [])
            if not gs:
                continue
            g = gs[0]
            if g.extents and outline_bb:
                gex = _aligned_gerber_extents(g.extents, outline_bb)
                if (gex[0] < outline_bb[0] - tol or gex[1] < outline_bb[1] - tol or
                        gex[2] > outline_bb[2] + tol or gex[3] > outline_bb[3] + tol):
                    findings.append(finding(
                        self.id, f"Gerber copper on {layer} extends beyond the board outline", state=FAIL,
                        severity=ERROR, category="manufacturing",
                        explanation=f"{g.file} extents {tuple(round(v, 2) for v in gex)} exceed outline bbox {tuple(round(v, 2) for v in outline_bb)}.",
                        why_it_matters="Copper outside the outline will be cut away or rejected.",
                        refs={"file": g.file, "layer": layer, "x": gex[0], "y": gex[1]},
                        observed=[round(v, 3) for v in gex], expected=[round(v, 3) for v in outline_bb], unit="mm",
                        suggested_fix="Regenerate Gerbers from the current PCB.", repair_tier="A",
                        repair_action="regenerate_exports", confidence="high"))
            # draw length comparison
            native_tracks = [t for t in b.tracks if t.layer == layer]
            native_len = sum(t.length() for t in native_tracks)
            gstats = g.stats()
            glen = gstats["draw_length_mm"]
            if native_len > 1.0 and glen > 1.0:
                rel = abs(glen - native_len) / max(native_len, glen)
                if rel > 0.25:
                    findings.append(finding(
                        self.id, f"Gerber copper length on {layer} differs from native PCB", state=WARNING,
                        severity=WARNING, category="manufacturing",
                        explanation=f"Native track length {native_len:.1f} mm vs Gerber draw length {glen:.1f} mm ({rel * 100:.0f}% difference).",
                        why_it_matters="A large difference suggests stale exports or different geometry.",
                        refs={"file": g.file, "layer": layer},
                        observed=round(glen, 2), expected=round(native_len, 2), unit="mm",
                        evidence="sum of track lengths vs Gerber D01 draw lengths (arcs approximated)",
                        suggested_fix="Regenerate Gerbers from the current PCB and compare again.",
                        repair_tier="A", repair_action="regenerate_exports", confidence="medium"))
        # copper layer count
        native_cu = set(b.copper_layers)
        gerber_cu = {l for l in by_layer if l.endswith(".Cu")}
        if gerber_cu and native_cu != gerber_cu:
            findings.append(finding(
                self.id, "Gerber copper layer set differs from native PCB", state=FAIL, severity=ERROR,
                category="manufacturing",
                explanation=f"Native copper layers {sorted(native_cu)} vs Gerber copper layers {sorted(gerber_cu)}.",
                why_it_matters="A missing or extra copper layer changes the board stack-up.",
                refs={"layers": sorted(gerber_cu ^ native_cu)},
                observed=sorted(gerber_cu), expected=sorted(native_cu),
                suggested_fix="Regenerate Gerbers from the current PCB.", repair_tier="A",
                repair_action="regenerate_exports", confidence="high"))
        state = aggregate_state(findings, PASS)
        metrics = {"gerber_layers": len(by_layer), "comparisons": len(by_layer) + 1, "mismatches": len(findings)}
        return self.result(state, findings, f"{len(by_layer)} Gerber layers compared with native PCB",
                           metrics, units=max(1, len(p.gerbers)), artifacts=["fabrication", "pcb"])


def _drill_y_sign(pcb_holes, hits):
    """Excellon Y grows up, the PCB IR grows down; find the frame that matches the PCB."""
    if not hits or not any(h["y"] < 0 for h in hits):
        return 1.0
    best_sign, best = 1.0, -1
    for sign in (1.0, -1.0):
        n = 0
        for h in hits:
            hy = sign * h["y"]
            for hole in pcb_holes:
                if abs(h["x"] - hole["x"]) <= 0.5 and abs(hy - hole["y"]) <= 0.5:
                    n += 1
                    break
        if n > best:
            best_sign, best = sign, n
    return best_sign


@register
class DrillVsPcbCheck(Check):
    id = "drill_vs_pcb"
    name = "Drill files vs native PCB holes"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.drills))

    def run(self, ctx):
        p = ctx.project
        b = ctx.board
        if b is None or not p.drills:
            return self.result(NOT_APPLICABLE, [], "Both PCB and drill files are required")
        findings: list[Finding] = []
        pcb_holes = []
        for v in b.vias:
            pcb_holes.append({"x": v.x, "y": v.y, "d": v.drill, "plating": "PTH", "label": f"via@{v.x:.2f},{v.y:.2f}", "line": v.line})
        for fp in b.footprints:
            for pad in fp.pads:
                if pad.drill > 0:
                    plating = "NPTH" if pad.ptype == "np_thru_hole" else "PTH"
                    pcb_holes.append({"x": pad.x, "y": pad.y, "d": pad.drill, "plating": plating,
                                      "label": f"{fp.ref}.{pad.number}", "line": pad.line})
        if not pcb_holes:
            return self.result(NOT_APPLICABLE, [], "No holes on the PCB")
        hits = []
        ambiguous_files = []
        for d in p.drills:
            if d.plating == "ambiguous":
                ambiguous_files.append(d.file)
                findings.append(finding(
                    self.id, f"Drill plating classification is ambiguous for {d.file}", state=INCONCLUSIVE,
                    severity=WARNING, category="manufacturing",
                    explanation=f"{d.file} has no PTH/NPTH hint in its filename or header.",
                    why_it_matters="Plated and non-plated holes are processed differently; guessing could hide a mismatch.",
                    refs={"file": d.file}, suggested_fix="Rename the file with -PTH/-NPTH or add a plating comment.",
                    repair_tier="B", confidence="high", artifact="fabrication"))
            for h in d.hits:
                hits.append({"x": h.x, "y": h.y, "d": h.diameter, "plating": h.plated, "file": d.file})
            for s in d.slots:
                hits.append({"x": (s.x1 + s.x2) / 2, "y": (s.y1 + s.y2) / 2, "d": s.diameter, "plating": s.plated, "file": d.file, "slot": True})
        y_sign = _drill_y_sign(pcb_holes, hits)
        if y_sign < 0:
            for h in hits:
                h["y"] = -h["y"]
        pos_tol = float(ctx.options.get("drill_position_tolerance_mm", 0.15))
        dia_tol = float(ctx.options.get("drill_diameter_tolerance_mm", 0.05))
        used = [False] * len(hits)
        matched = 0
        for hole in pcb_holes:
            best = None
            best_d = 1e9
            for hi, h in enumerate(hits):
                if used[hi]:
                    continue
                if h["plating"] != "ambiguous" and h["plating"] != hole["plating"]:
                    continue
                dist = math.hypot(h["x"] - hole["x"], h["y"] - hole["y"])
                if dist <= pos_tol and abs(h["d"] - hole["d"]) <= dia_tol and dist < best_d:
                    best = hi
                    best_d = dist
            if best is not None:
                used[best] = True
                matched += 1
            else:
                findings.append(finding(
                    self.id, f"PCB hole {hole['label']} ({hole['plating']}, {hole['d']:.3f} mm) not found in drill files",
                    state=FAIL, severity=ERROR, category="manufacturing",
                    explanation=f"No drill hit within {pos_tol} mm and {dia_tol} mm diameter of ({hole['x']:.2f}, {hole['y']:.2f}).",
                    why_it_matters="The fabricator would miss or mis-drill this hole.",
                    refs={"x": hole["x"], "y": hole["y"], "hole": hole["label"], "plating": hole["plating"]},
                    observed=hole["d"], expected=hole["d"], unit="mm",
                    evidence="nearest-hit matching between PCB holes and Excellon hits",
                    suggested_fix="Regenerate drill files from the current PCB.", repair_tier="A",
                    repair_action="regenerate_exports", confidence="high", artifact="pcb",
                    source_file=b.file, source_line=hole["line"]))
        extra = 0
        for hi, h in enumerate(hits):
            if not used[hi]:
                extra += 1
                if extra <= 50:
                    findings.append(finding(
                        self.id, f"Drill hit at ({h['x']:.2f}, {h['y']:.2f}) ({h['d']:.3f} mm) is not on the PCB",
                        state=FAIL, severity=ERROR, category="manufacturing",
                        explanation=f"Drill file {h['file']} contains a hit with no matching PCB hole.",
                        why_it_matters="Extra holes weaken the board or indicate stale drill files.",
                        refs={"x": h["x"], "y": h["y"], "file": h["file"]},
                        observed=h["d"], unit="mm", suggested_fix="Regenerate drill files from the current PCB.",
                        repair_tier="A", repair_action="regenerate_exports", confidence="high"))
        state = aggregate_state(findings, PASS)
        metrics = {"pcb_holes": len(pcb_holes), "drill_hits": len(hits), "matched": matched,
                   "missing": len(pcb_holes) - matched, "extra": extra, "ambiguous_files": len(ambiguous_files)}
        return self.result(state, findings, f"{matched}/{len(pcb_holes)} PCB holes matched in drill files",
                           metrics, units=max(1, len(p.drills)), artifacts=["fabrication", "pcb"])


@register
class BomChecks(Check):
    id = "bom_checks"
    name = "BOM completeness and consistency"
    category = "assembly"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.boms))

    def run(self, ctx):
        p = ctx.project
        if not p.boms:
            if p.board is not None:
                return self.result(WARNING, [finding(self.id, "No BOM file found in project", state=WARNING,
                                                     severity=WARNING, category="assembly",
                                                     explanation="The project has no BOM CSV.",
                                                     why_it_matters="BOM checks and BOM-to-PCB reconciliation cannot run.",
                                                     suggested_fix="Export a BOM from KiCad and include it in the ZIP.",
                                                     repair_tier="A", repair_action="regenerate_exports")],
                                   "No BOM file; BOM checks skipped")
            return self.result(NOT_APPLICABLE, [], "No BOM and no PCB in project")
        findings: list[Finding] = []
        ref_counts = Counter()
        for line in p.boms:
            for r in line.refs:
                ref_counts[r] += 1
            if abs(line.qty - len(line.refs)) > 1e-6:
                findings.append(finding(
                    self.id, f"BOM quantity mismatch for {', '.join(line.refs[:4])}", state=WARNING, severity=WARNING,
                    category="assembly", explanation=f"Quantity column says {line.qty:g} but {len(line.refs)} references are listed.",
                    why_it_matters="Wrong quantities cause missing or extra parts in assembly.",
                    refs={"refs": line.refs, "line": line.line}, observed=line.qty, expected=len(line.refs),
                    suggested_fix="Fix the quantity column or the reference list.", repair_tier="A",
                    repair_action="fix_bom_metadata", confidence="high",
                    source_file=(p.bom_files[0] if p.bom_files else ""), source_line=line.line))
            if not line.mpn:
                findings.append(finding(
                    self.id, f"Missing manufacturer part number for {', '.join(line.refs[:4])}", state=WARNING,
                    severity=WARNING, category="assembly",
                    explanation=f"BOM line for {line.refs} has no MPN.",
                    why_it_matters="Without an MPN the part cannot be ordered reliably.",
                    refs={"refs": line.refs, "line": line.line},
                    suggested_fix="Add the manufacturer part number to the BOM.", repair_tier="B",
                    confidence="high"))
            if not line.value:
                findings.append(finding(self.id, f"Missing value for {', '.join(line.refs[:4])}", state=WARNING,
                                        severity=WARNING, category="assembly",
                                        explanation=f"BOM line for {line.refs} has no value.",
                                        why_it_matters="Assembly and review need component values.",
                                        refs={"refs": line.refs, "line": line.line},
                                        suggested_fix="Fill the value field.", repair_tier="B"))
        for ref, n in ref_counts.items():
            if n > 1:
                findings.append(finding(self.id, f"Reference {ref} appears in {n} BOM lines", state=FAIL, severity=ERROR,
                                        category="assembly", explanation=f"Reference {ref} is listed more than once in the BOM.",
                                        why_it_matters="Duplicate BOM lines cause double ordering or assembly confusion.",
                                        refs={"ref": ref}, observed=n, expected=1,
                                        suggested_fix="Merge duplicate BOM lines.", repair_tier="B"))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(p.boms)} BOM lines checked, {len(findings)} finding(s)",
                           {"lines": len(p.boms), "refs": len(ref_counts), "issues": len(findings)},
                           units=max(1, len(p.boms)), artifacts=["assembly"])


@register
class BomVsPcbCheck(Check):
    id = "bom_vs_pcb"
    name = "BOM vs PCB reconciliation"
    category = "assembly"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.boms) + (len(ctx.board.footprints) if ctx.board else 0))

    def run(self, ctx):
        p = ctx.project
        b = ctx.board
        if b is None or not p.boms:
            return self.result(NOT_APPLICABLE, [], "Both BOM and PCB are required")
        findings: list[Finding] = []
        bom_by_ref: dict[str, object] = {}
        for line in p.boms:
            for r in line.refs:
                bom_by_ref[r] = line
        pcb_fps = {f.ref: f for f in b.footprints
                   if not any(a in ("exclude_from_bom", "board_only") for a in f.attrs) and not f.ref.startswith("#")}
        for ref in sorted(set(pcb_fps) - set(bom_by_ref)):
            fp = pcb_fps[ref]
            findings.append(finding(
                self.id, f"PCB component {ref} is missing from the BOM", state=FAIL, severity=ERROR, category="assembly",
                explanation=f"Footprint {ref} ({fp.value}, {fp.fp_name}) is on the PCB but no BOM line lists it.",
                why_it_matters="The part will not be ordered or placed during assembly.",
                refs={"ref": ref, "x": fp.x, "y": fp.y},
                suggested_fix="Regenerate the BOM from the schematic/PCB.", repair_tier="A",
                repair_action="regenerate_exports", confidence="high", artifact="pcb", source_file=b.file, source_line=fp.line))
        for ref in sorted(set(bom_by_ref) - set(pcb_fps)):
            line = bom_by_ref[ref]
            findings.append(finding(
                self.id, f"BOM reference {ref} is not on the PCB", state=FAIL, severity=ERROR, category="assembly",
                explanation=f"BOM lists {ref} but no matching PCB footprint exists.",
                why_it_matters="The BOM and board disagree, so assembly will fail or waste parts.",
                refs={"ref": ref, "line": getattr(line, "line", None)},
                suggested_fix="Regenerate the BOM or update the PCB.", repair_tier="B", confidence="high", artifact="assembly"))
        for ref in sorted(set(bom_by_ref) & set(pcb_fps)):
            line = bom_by_ref[ref]
            fp = pcb_fps[ref]
            if line.value and fp.value and _norm(line.value) != _norm(fp.value):
                findings.append(finding(
                    self.id, f"Value mismatch for {ref}: BOM '{line.value}' vs PCB '{fp.value}'", state=WARNING,
                    severity=WARNING, category="assembly",
                    explanation=f"BOM value '{line.value}' differs from PCB footprint value '{fp.value}'.",
                    why_it_matters="The wrong part value may be assembled.",
                    refs={"ref": ref, "x": fp.x, "y": fp.y}, observed=line.value, expected=fp.value,
                    suggested_fix="Sync the BOM with the schematic/PCB.", repair_tier="B", confidence="high"))
            if line.footprint and fp.fp_name and _fp_short(line.footprint) != _fp_short(fp.fp_name):
                findings.append(finding(
                    self.id, f"Footprint mismatch for {ref}: BOM '{line.footprint}' vs PCB '{fp.fp_name}'", state=WARNING,
                    severity=WARNING, category="assembly",
                    explanation=f"BOM footprint '{line.footprint}' differs from PCB footprint '{fp.fp_name}'.",
                    why_it_matters="A different package may not fit the pads.",
                    refs={"ref": ref, "x": fp.x, "y": fp.y}, observed=line.footprint, expected=fp.fp_name,
                    suggested_fix="Sync the BOM footprint field with the PCB.", repair_tier="B", confidence="medium"))
        state = aggregate_state(findings, PASS)
        metrics = {"bom_refs": len(bom_by_ref), "pcb_refs": len(pcb_fps),
                   "missing_in_bom": len(set(pcb_fps) - set(bom_by_ref)),
                   "extra_in_bom": len(set(bom_by_ref) - set(pcb_fps)), "issues": len(findings)}
        return self.result(state, findings, f"{len(set(bom_by_ref) & set(pcb_fps))} references matched between BOM and PCB",
                           metrics, units=max(1, len(bom_by_ref) + len(pcb_fps)), artifacts=["assembly", "pcb"])


@register
class PlacementVsPcbCheck(Check):
    id = "placement_vs_pcb"
    name = "Pick-and-place vs PCB reconciliation"
    category = "assembly"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.placements) + (len(ctx.board.footprints) if ctx.board else 0))

    def run(self, ctx):
        p = ctx.project
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB in project")
        if not p.placements:
            smd = [f for f in b.footprints if any(pad.ptype == "smd" for pad in f.pads)]
            if smd:
                return self.result(WARNING, [finding(self.id, "No pick-and-place file found in project", state=WARNING,
                                                     severity=WARNING, category="assembly",
                                                     explanation="The project has no placement/centroid CSV.",
                                                     why_it_matters="Placement reconciliation cannot run.",
                                                     suggested_fix="Export a pick-and-place file from KiCad.",
                                                     repair_tier="A", repair_action="regenerate_exports")],
                                   "No placement file; placement checks skipped")
            return self.result(NOT_APPLICABLE, [], "No placement file and no SMD parts")
        findings: list[Finding] = []
        pl_by_ref = {r.ref: r for r in p.placements}
        pcb_fps = {f.ref: f for f in b.footprints
                   if not any(a in ("exclude_from_pos_files", "exclude_from_bom", "board_only", "virtual") for a in f.attrs)
                   and not f.ref.startswith("#")}
        # detect Y sign convention (KiCad pos files often use -Y)
        neg_score = 0
        pos_score = 0
        for ref in set(pl_by_ref) & set(pcb_fps):
            r = pl_by_ref[ref]
            fp = pcb_fps[ref]
            if abs(r.y + fp.y) < 0.2:
                neg_score += 1
            if abs(r.y - fp.y) < 0.2:
                pos_score += 1
        y_sign = -1.0 if neg_score >= pos_score else 1.0
        pos_tol = float(ctx.options.get("placement_position_tolerance_mm", 0.05))
        rot_tol = float(ctx.options.get("placement_rotation_tolerance_deg", 0.5))
        for ref in sorted(set(pcb_fps) - set(pl_by_ref)):
            fp = pcb_fps[ref]
            findings.append(finding(
                self.id, f"PCB component {ref} is missing from the placement file", state=FAIL, severity=ERROR,
                category="assembly", explanation=f"{ref} ({fp.fp_name}) is on the PCB but not in the pick-and-place file.",
                why_it_matters="The part will not be placed by the assembly machine.",
                refs={"ref": ref, "x": fp.x, "y": fp.y},
                suggested_fix="Regenerate the pick-and-place file.", repair_tier="A",
                repair_action="regenerate_exports", confidence="high", artifact="pcb", source_file=b.file, source_line=fp.line))
        for ref in sorted(set(pl_by_ref) - set(pcb_fps)):
            findings.append(finding(
                self.id, f"Placement reference {ref} is not on the PCB", state=FAIL, severity=ERROR, category="assembly",
                explanation=f"Placement file lists {ref} but no matching PCB footprint exists.",
                why_it_matters="Stale placement data causes assembly errors.",
                refs={"ref": ref}, suggested_fix="Regenerate the pick-and-place file.", repair_tier="A",
                repair_action="regenerate_exports", confidence="high", artifact="assembly"))
        for ref in sorted(set(pl_by_ref) & set(pcb_fps)):
            r = pl_by_ref[ref]
            fp = pcb_fps[ref]
            if r.side != fp.side:
                findings.append(finding(
                    self.id, f"Side mismatch for {ref}: placement '{r.side}' vs PCB '{fp.side}'", state=FAIL,
                    severity=ERROR, category="assembly",
                    explanation=f"Placement file says side {r.side} but footprint is on {fp.layer}.",
                    why_it_matters="The part would be placed on the wrong side of the board.",
                    refs={"ref": ref, "x": fp.x, "y": fp.y}, observed=r.side, expected=fp.side,
                    suggested_fix="Regenerate the pick-and-place file.", repair_tier="A",
                    repair_action="regenerate_exports", confidence="high"))
            dx = r.x - fp.x
            dy = r.y - (y_sign * fp.y)
            dist = math.hypot(dx, dy)
            if dist > pos_tol:
                findings.append(finding(
                    self.id, f"Position mismatch for {ref}: {dist:.3f} mm off", state=FAIL, severity=ERROR,
                    category="assembly",
                    explanation=f"Placement ({r.x:.3f}, {r.y:.3f}) vs PCB ({fp.x:.3f}, {fp.y:.3f}) (Y convention {'negated' if y_sign < 0 else 'direct'}).",
                    why_it_matters="Wrong coordinates place the part off its pads.",
                    refs={"ref": ref, "x": fp.x, "y": fp.y}, observed=round(dist, 4), expected=pos_tol, unit="mm",
                    evidence="Euclidean distance after Y-axis convention detection",
                    suggested_fix="Regenerate the pick-and-place file.", repair_tier="A",
                    repair_action="regenerate_exports", confidence="high"))
            diff = abs((r.rot - fp.rot + 180) % 360 - 180)
            if diff > rot_tol:
                findings.append(finding(
                    self.id, f"Rotation mismatch for {ref}: {diff:.1f} deg off", state=WARNING, severity=WARNING,
                    category="assembly",
                    explanation=f"Placement rotation {r.rot:.1f} deg vs PCB footprint rotation {fp.rot:.1f} deg.",
                    why_it_matters="Wrong rotation puts polarized or multi-pin parts in the wrong orientation.",
                    refs={"ref": ref, "x": fp.x, "y": fp.y}, observed=round(diff, 2), expected=rot_tol, unit="deg",
                    suggested_fix="Regenerate the pick-and-place file.", repair_tier="A",
                    repair_action="regenerate_exports", confidence="medium"))
        state = aggregate_state(findings, PASS)
        metrics = {"placement_rows": len(pl_by_ref), "pcb_refs": len(pcb_fps),
                   "matched": len(set(pl_by_ref) & set(pcb_fps)), "issues": len(findings),
                   "y_convention": "negated" if y_sign < 0 else "direct"}
        return self.result(state, findings, f"{metrics['matched']} placements matched with PCB", metrics,
                           units=max(1, len(pl_by_ref) + len(pcb_fps)), artifacts=["assembly", "pcb"])


@register
class Models3DCheck(Check):
    id = "models3d"
    name = "3D model resolution, transforms and gross collisions"
    category = "mechanical"

    def plan_units(self, ctx):
        return max(1, len(ctx.board.footprints)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        findings: list[Finding] = []
        referenced = 0
        resolved = 0
        missing = 0
        no_model = []
        world: list[tuple] = []
        for fp in b.footprints:
            if not fp.models:
                no_model.append(fp.ref)
                continue
            for m in fp.models:
                referenced += 1
                if not m.exists:
                    missing += 1
                    findings.append(finding(
                        self.id, f"3D model missing for {fp.ref}: {m.path}", state=WARNING, severity=WARNING,
                        category="mechanical",
                        explanation=f"{fp.ref} references '{m.path}' but the file was not found in the project. {m.error}",
                        why_it_matters="Missing models break the 3D assembly view and collision checks.",
                        refs={"ref": fp.ref, "x": fp.x, "y": fp.y, "path": m.path},
                        suggested_fix="Add the model file to the project or fix the model path.",
                        repair_tier="B", confidence="high", artifact="pcb", source_file=b.file, source_line=fp.line))
                    continue
                resolved += 1
                if m.bbox_min is None or m.bbox_max is None:
                    findings.append(finding(
                        self.id, f"3D model for {fp.ref} could not be measured", state=INCONCLUSIVE, severity=WARNING,
                        category="mechanical",
                        explanation=f"Model '{m.resolved}' exists but no bounding box could be extracted: {m.error}",
                        why_it_matters="Collision checks need geometry; this model is skipped.",
                        refs={"ref": fp.ref, "path": m.resolved},
                        suggested_fix="Use a STEP or WRL model with readable geometry.", repair_tier="B",
                        confidence="medium"))
                    continue
                bb = model_world_bbox(fp, m)
                if bb:
                    world.append((fp, bb))
                    if bb[2] < -0.5:
                        findings.append(finding(
                            self.id, f"3D model for {fp.ref} extends below the board", state=WARNING, severity=WARNING,
                            category="mechanical",
                            explanation=f"Model bounding box reaches z = {bb[2]:.2f} mm below the board surface.",
                            why_it_matters="A part body below the board can collide with the enclosure or other parts.",
                            refs={"ref": fp.ref, "x": fp.x, "y": fp.y},
                            observed=round(bb[2], 3), expected=">= -0.5", unit="mm",
                            evidence="model bounding box transformed by model and footprint transforms",
                            suggested_fix="Check the model offset/rotation and the footprint side.", repair_tier="B",
                            confidence="medium"))
        if no_model:
            findings.append(finding(
                self.id, f"{len(no_model)} footprint(s) have no 3D model", state=PASS, severity=INFO,
                category="mechanical", explanation=f"Footprints without a 3D model: {', '.join(no_model[:20])}",
                why_it_matters="These parts are not shown in the 3D assembly view.",
                refs={"refs": no_model[:50]}, evidence="footprint model reference scan"))
        # gross collisions between 3D bounding boxes on the same side
        collisions = 0
        for i in range(len(world)):
            fa, a = world[i]
            for j in range(i + 1, len(world)):
                fb, c = world[j]
                if fa.side != fb.side:
                    continue
                ox = min(a[3], c[3]) - max(a[0], c[0])
                oy = min(a[4], c[4]) - max(a[1], c[1])
                oz = min(a[5], c[5]) - max(a[2], c[2])
                if ox > 0.2 and oy > 0.2 and oz > 0.2:
                    vol = ox * oy * oz
                    if vol > 1.0:
                        collisions += 1
                        findings.append(finding(
                            self.id, f"3D model collision between {fa.ref} and {fb.ref}", state=WARNING,
                            severity=WARNING, category="mechanical",
                            explanation=f"Model bounding boxes overlap by {ox:.2f} x {oy:.2f} x {oz:.2f} mm ({vol:.1f} mm³).",
                            why_it_matters="Overlapping part bodies cannot be assembled without mechanical interference.",
                            refs={"refs": [fa.ref, fb.ref], "x": (max(a[0], c[0]) + min(a[3], c[3])) / 2,
                                  "y": (max(a[1], c[1]) + min(a[4], c[4])) / 2},
                            observed=round(vol, 2), expected=0, unit="mm³",
                            evidence="bounding-box overlap of transformed STEP/WRL geometry (approximation)",
                            suggested_fix="Move one component or verify the 3D model orientation.",
                            repair_tier="B", confidence="medium"))
        state = aggregate_state(findings, PASS)
        metrics = {"footprints": len(b.footprints), "with_model": len(b.footprints) - len(no_model),
                   "models_referenced": referenced, "models_resolved": resolved, "models_missing": missing,
                   "collisions": collisions, "measured_models": len(world)}
        return self.result(state, findings, f"{resolved}/{referenced} referenced 3D models resolved, {collisions} collision(s)",
                           metrics, units=max(1, len(b.footprints)), artifacts=["pcb", "model"])


@register
class SchBomParityCheck(Check):
    id = "sch_bom_parity"
    name = "Schematic vs BOM reference parity"
    category = "cross"

    def plan_units(self, ctx):
        if not ctx.sch or not ctx.project.boms:
            return 1
        return max(1, len(ctx.sch.symbols) + len(ctx.project.boms))

    def run(self, ctx):
        sch = ctx.sch
        p = ctx.project
        if sch is None or not p.boms:
            return self.result(NOT_APPLICABLE, [], "Both schematic and BOM are required")
        sch_refs = {s.ref for s in sch.symbols
                    if getattr(s, "on_board", True) and getattr(s, "in_bom", True)
                    and not getattr(s, "is_power", False)}
        bom_refs = {r for line in p.boms for r in line.refs}
        findings: list[Finding] = []
        for ref in sorted(sch_refs - bom_refs):
            sym = next((s for s in sch.symbols if s.ref == ref), None)
            findings.append(finding(
                self.id, f"Schematic component {ref} is missing from the BOM", state=FAIL, severity=ERROR,
                category="cross",
                explanation=f"{ref} exists in the schematic but no BOM line lists it.",
                why_it_matters="The part will not be ordered or assembled.",
                refs={"ref": ref}, suggested_fix="Regenerate the BOM from the schematic.",
                repair_tier="A", repair_action="regenerate_exports", confidence="high",
                artifact="schematic"))
        for ref in sorted(bom_refs - sch_refs):
            findings.append(finding(
                self.id, f"BOM reference {ref} is not in the schematic", state=FAIL, severity=ERROR,
                category="cross",
                explanation=f"BOM lists {ref} but no matching schematic symbol exists.",
                why_it_matters="Stale BOM lines cause wrong ordering or assembly.",
                refs={"ref": ref}, suggested_fix="Regenerate the BOM from the schematic.",
                repair_tier="A", repair_action="regenerate_exports", confidence="high",
                artifact="assembly"))
        state = aggregate_state(findings, PASS)
        metrics = {"schematic_refs": len(sch_refs), "bom_refs": len(bom_refs),
                   "matched": len(sch_refs & bom_refs), "missing": len(sch_refs - bom_refs),
                   "extra": len(bom_refs - sch_refs)}
        return self.result(state, findings, f"{metrics['matched']} schematic references matched in BOM",
                           metrics, units=max(1, len(sch_refs) + len(bom_refs)), artifacts=["schematic", "assembly"])


@register
class BomPlacementParityCheck(Check):
    id = "bom_placement_parity"
    name = "BOM vs pick-and-place reference parity"
    category = "cross"

    def plan_units(self, ctx):
        p = ctx.project
        if not p.boms or not p.placements:
            return 1
        return max(1, len(p.boms) + len(p.placements))

    def run(self, ctx):
        p = ctx.project
        if not p.boms or not p.placements:
            return self.result(NOT_APPLICABLE, [], "Both BOM and pick-and-place file are required")
        bom_refs = {r for line in p.boms for r in line.refs}
        placement_refs = {r.ref for r in p.placements}
        findings: list[Finding] = []
        for ref in sorted(bom_refs - placement_refs):
            findings.append(finding(
                self.id, f"BOM component {ref} is missing from the pick-and-place file", state=FAIL, severity=ERROR,
                category="cross",
                explanation=f"{ref} is in the BOM but not in the pick-and-place file.",
                why_it_matters="The part will not be placed by the assembly machine.",
                refs={"ref": ref}, suggested_fix="Regenerate the pick-and-place file.",
                repair_tier="A", repair_action="regenerate_exports", confidence="high",
                artifact="assembly"))
        for ref in sorted(placement_refs - bom_refs):
            findings.append(finding(
                self.id, f"Placement reference {ref} is not in the BOM", state=FAIL, severity=ERROR,
                category="cross",
                explanation=f"Pick-and-place lists {ref} but no BOM line includes it.",
                why_it_matters="Stale placement data causes assembly errors.",
                refs={"ref": ref}, suggested_fix="Regenerate the BOM or pick-and-place file.",
                repair_tier="A", repair_action="regenerate_exports", confidence="high",
                artifact="assembly"))
        state = aggregate_state(findings, PASS)
        metrics = {"bom_refs": len(bom_refs), "placement_refs": len(placement_refs),
                   "matched": len(bom_refs & placement_refs),
                   "missing": len(bom_refs - placement_refs), "extra": len(placement_refs - bom_refs)}
        return self.result(state, findings, f"{metrics['matched']} BOM references matched in pick-and-place",
                           metrics, units=max(1, len(bom_refs) + len(placement_refs)), artifacts=["assembly"])


@register
class SchPlacementParityCheck(Check):
    id = "sch_placement_parity"
    name = "Schematic vs pick-and-place reference parity"
    category = "cross"

    def plan_units(self, ctx):
        if not ctx.sch or not ctx.project.placements:
            return 1
        return max(1, len(ctx.sch.symbols) + len(ctx.project.placements))

    def run(self, ctx):
        sch = ctx.sch
        p = ctx.project
        if sch is None or not p.placements:
            return self.result(NOT_APPLICABLE, [], "Both schematic and pick-and-place file are required")
        sch_refs = {s.ref for s in sch.symbols
                    if getattr(s, "on_board", True) and not getattr(s, "is_power", False)}
        placement_refs = {r.ref for r in p.placements}
        findings: list[Finding] = []
        for ref in sorted(sch_refs - placement_refs):
            findings.append(finding(
                self.id, f"Schematic component {ref} is missing from the pick-and-place file", state=FAIL,
                severity=ERROR, category="cross",
                explanation=f"{ref} exists in the schematic but not in the pick-and-place file.",
                why_it_matters="The part will not be placed by the assembly machine.",
                refs={"ref": ref}, suggested_fix="Regenerate the pick-and-place file.",
                repair_tier="A", repair_action="regenerate_exports", confidence="high",
                artifact="schematic"))
        for ref in sorted(placement_refs - sch_refs):
            findings.append(finding(
                self.id, f"Placement reference {ref} is not in the schematic", state=FAIL, severity=ERROR,
                category="cross",
                explanation=f"Pick-and-place lists {ref} but no matching schematic symbol exists.",
                why_it_matters="Stale placement data causes assembly errors.",
                refs={"ref": ref}, suggested_fix="Regenerate the pick-and-place file.",
                repair_tier="A", repair_action="regenerate_exports", confidence="high",
                artifact="assembly"))
        state = aggregate_state(findings, PASS)
        metrics = {"schematic_refs": len(sch_refs), "placement_refs": len(placement_refs),
                   "matched": len(sch_refs & placement_refs),
                   "missing": len(sch_refs - placement_refs), "extra": len(placement_refs - sch_refs)}
        return self.result(state, findings, f"{metrics['matched']} schematic references matched in pick-and-place",
                           metrics, units=max(1, len(sch_refs) + len(placement_refs)), artifacts=["schematic", "assembly"])


@register
class BomSchValueFootprintParityCheck(Check):
    id = "bom_sch_value_footprint"
    name = "BOM value and footprint vs schematic"
    category = "cross"

    def plan_units(self, ctx):
        if not ctx.sch or not ctx.project.boms:
            return 1
        return max(1, len(ctx.project.boms))

    def run(self, ctx):
        sch = ctx.sch
        p = ctx.project
        if sch is None or not p.boms:
            return self.result(NOT_APPLICABLE, [], "Both schematic and BOM are required")
        sym_by_ref = {s.ref: s for s in sch.symbols if not getattr(s, "is_power", False)}
        bom_by_ref = {}
        for line in p.boms:
            for r in line.refs:
                bom_by_ref[r] = line
        findings: list[Finding] = []
        for ref, line in sorted(bom_by_ref.items()):
            sym = sym_by_ref.get(ref)
            if sym is None:
                continue
            if line.value and sym.value and _norm(line.value) != _norm(sym.value):
                findings.append(finding(
                    self.id, f"Value mismatch for {ref}: BOM '{line.value}' vs schematic '{sym.value}'",
                    state=FAIL, severity=ERROR, category="cross",
                    explanation=f"BOM value {line.value!r} does not match schematic value {sym.value!r}.",
                    why_it_matters="Wrong value leads to wrong parts being ordered.",
                    refs={"ref": ref}, observed=line.value, expected=sym.value,
                    suggested_fix="Regenerate the BOM from the schematic.",
                    repair_tier="A", repair_action="regenerate_exports", confidence="high",
                    artifact="assembly"))
            if line.footprint and sym.footprint and _norm(line.footprint) != _norm(sym.footprint):
                findings.append(finding(
                    self.id, f"Footprint mismatch for {ref}: BOM '{line.footprint}' vs schematic '{sym.footprint}'",
                    state=FAIL, severity=ERROR, category="cross",
                    explanation=f"BOM footprint {line.footprint!r} does not match schematic footprint {sym.footprint!r}.",
                    why_it_matters="Mismatched footprint data breaks assembly and ordering.",
                    refs={"ref": ref}, observed=line.footprint, expected=sym.footprint,
                    suggested_fix="Regenerate the BOM from the schematic.",
                    repair_tier="A", repair_action="regenerate_exports", confidence="high",
                    artifact="assembly"))
        state = aggregate_state(findings, PASS)
        metrics = {"checked": len(set(bom_by_ref) & set(sym_by_ref)), "issues": len(findings)}
        return self.result(state, findings, f"{metrics['checked']} BOM/schematic references compared",
                           metrics, units=max(1, len(bom_by_ref)), artifacts=["assembly", "schematic"])


@register
class GerberDrillAlignmentCheck(Check):
    id = "gerber_drill_alignment"
    name = "Drill hits vs Gerber board outline"
    category = "manufacturing"

    def plan_units(self, ctx):
        return max(1, len(ctx.project.drills))

    def run(self, ctx):
        p = ctx.project
        gerbers = p.gerbers
        outline = None
        for g in gerbers:
            if g.layer == "Edge.Cuts" and g.extents:
                outline = g.extents
                break
        if outline is None:
            return self.result(NOT_APPLICABLE, [], "No Gerber Edge.Cuts outline available")
        if not p.drills:
            return self.result(NOT_APPLICABLE, [], "No drill files in project")
        xmin, ymin, xmax, ymax = outline
        tol = 0.5
        findings: list[Finding] = []
        hits = []
        for d in p.drills:
            for h in d.hits:
                hits.append((h.x, h.y, h.diameter, d.file))
            for s in d.slots:
                hits.append(((s.x1 + s.x2) / 2, (s.y1 + s.y2) / 2, s.diameter, d.file))
        outside = 0
        for x, y, dia, f in hits:
            if x < xmin - tol or x > xmax + tol or y < ymin - tol or y > ymax + tol:
                outside += 1
                findings.append(finding(
                    self.id, f"Drill hit at ({x:.2f}, {y:.2f}) lies outside the Gerber board outline",
                    state=FAIL, severity=ERROR, category="manufacturing",
                    explanation=f"Drill file {f} has a hit outside the Edge.Cuts extents.",
                    why_it_matters="Holes outside the board outline indicate stale or misaligned drill files.",
                    refs={"x": x, "y": y, "file": f}, observed=round(dia, 3), unit="mm",
                    suggested_fix="Regenerate drill files from the current PCB.",
                    repair_tier="A", repair_action="regenerate_exports", confidence="high",
                    artifact="fabrication"))
        state = aggregate_state(findings, PASS)
        metrics = {"drill_hits": len(hits), "outside_outline": outside}
        return self.result(state, findings, f"{len(hits) - outside}/{len(hits)} drill hits inside board outline",
                           metrics, units=max(1, len(hits)), artifacts=["fabrication"])
