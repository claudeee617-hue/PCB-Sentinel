"""Freebuff-owned local utilities: design advisors, manufacturing data views,
local collaboration stores, lifecycle/alternative helpers and release prep.

Rules kept here:
  * Read-only unless a separate explicit local store is written (reviews,
    assignments, audit, lifecycle notes).
  * No network calls, no paid data. Missing data is reported as BLOCKED /
    NOT_TESTED, never guessed.
  * Advisories never edit board files; they need preview, diff, approval,
    undo and re-verification.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import time
import uuid
from pathlib import Path
from typing import Any

ADVISORY = ["Advisory only. No board file is changed.",
            "Any edit needs preview, diff, explicit approval, undo and re-verification."]

# Editable defaults (can be overridden per call or with job options).
DEFAULT_TRACE_WIDTH_MM = 0.25
DEFAULT_VIA_MAX_DIAMETER_MM = 0.45
MCU_KEYWORDS = ("MCU", "STM", "ESP", "ATMEGA", "ATTINY", "RP2040", "PIC", "NRF", "SAMD", "LPC", "MSP430")
POLARITY_REF_PREFIXES = ("D", "LED")


def _board(job: dict) -> dict:
    return ((job or {}).get("ir_summary") or {}).get("board") or {}


def _schematic(job: dict) -> dict:
    return ((job or {}).get("ir_summary") or {}).get("schematic") or {}


def _findings(job: dict) -> list[dict]:
    out = []
    for c in (job or {}).get("checks", []) or []:
        for f in c.get("findings", []) or []:
            out.append(dict(f, check_name=c.get("name", ""), check_id=c.get("check_id", "")))
    return out


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _blocked(message: str, **extra) -> dict:
    d = {"state": "BLOCKED", "message": message, "advisory_only": True}
    d.update(extra)
    return d


# ------------------------------------------------------------------ F06 routing advisor
def routing_advisor(job: dict, options: dict | None = None) -> dict:
    options = options or {}
    board = _board(job)
    pads = board.get("pads") or []
    if not pads:
        return _blocked("No board pads in the parsed IR, so no candidate routes can be suggested.")
    pad_by = {(p.get("ref"), str(p.get("number"))): p for p in pads if isinstance(p, dict)}
    fnds = [f for f in _findings(job) if "unconnected" in str(f.get("title", "")).lower()
            or "unrouted" in str(f.get("title", "")).lower() or "open" in str(f.get("title", "")).lower()]
    trace_default = options.get("trace_width_mm", (job.get("options") or {}).get("trace_width_mm", DEFAULT_TRACE_WIDTH_MM))
    try:
        width = max(0.05, float(trace_default))
    except (TypeError, ValueError):
        width = DEFAULT_TRACE_WIDTH_MM
    copper_layers = [str(l) for l in (board.get("copper_layers") or []) if l]
    default_layer = copper_layers[0] if copper_layers else "F.Cu"
    sch_nets = _schematic(job).get("nets") or {}
    suggestions: list[dict] = []
    for f in fnds[:20]:
        refs = f.get("refs") or {}
        ref, pin = refs.get("ref"), str(refs.get("pin", ""))
        net = refs.get("net") or f.get("net") or ""
        name = (f.get("title") or "").replace(" ", "-").lower()
        pads_for_net = [p for p in pads if net and p.get("net") == net]
        if net and isinstance(sch_nets.get(net), list) and len(sch_nets[net]) >= 2:
            members = []
            for tag in sch_nets[net]:
                r, _, pn = str(tag).rpartition(".")
                p = pad_by.get((r, pn))
                if p and p not in members:
                    members.append(p)
            extra = [p for p in pads_for_net if p not in members]
            pads_for_net = members + extra
        a = pad_by.get((ref, pin))
        if not a:
            suggestions.append({"finding_id": f.get("id"), "ref": ref, "pin": pin, "net": net,
                                "state": "NEEDS_MANUAL_SELECTION",
                                "reason": "Pad position for this pin is not available in the parsed board IR.",
                                "advisory_only": True})
            continue
        target = next((p for p in pads_for_net if (p.get("ref"), str(p.get("number"))) != (ref, pin)), None)
        if not target:
            suggestions.append({"finding_id": f.get("id"), "ref": ref, "pin": pin, "net": net,
                                "state": "NEEDS_MANUAL_SELECTION",
                                "reason": "No second pad found for this net in the parsed board IR.",
                                "advisory_only": True})
            continue
        x1, y1, x2, y2 = float(a["x"]), float(a["y"]), float(target["x"]), float(target["y"])
        # two simple L-shaped candidates; no obstacle solver and no file edit
        cand_a = [[round(x1, 3), round(y1, 3)], [round(x2, 3), round(y1, 3)], [round(x2, 3), round(y2, 3)]]
        cand_b = [[round(x1, 3), round(y1, 3)], [round(x1, 3), round(y2, 3)], [round(x2, 3), round(y2, 3)]]
        suggestions.append({
            "finding_id": f.get("id"), "net": net or f.get("title"), "ref": ref, "pin": pin,
            "from": {"x": x1, "y": y1, "ref": ref, "pin": pin}, "to": {"x": target.get("x"), "y": target.get("y"), "ref": target.get("ref"), "pin": target.get("number")},
            "width_mm": width, "layer": options.get("layer") or default_layer,
            "available_layers": copper_layers or [default_layer],
            "candidates": [{"kind": "L_xy", "pts": cand_a, "length_mm": round(abs(x2 - x1) + abs(y2 - y1), 3)},
                           {"kind": "L_yx", "pts": cand_b, "length_mm": round(abs(x2 - x1) + abs(y2 - y1), 3)}],
            "state": "CANDIDATE_ONLY", "advisory_only": True,
            "note": "Manhattan L-shaped candidates ignore obstacles; check clearance and DRC after any edit.",
        })
    if not suggestions:
        return {"state": "NO_CANDIDATES", "message": "No unrouted/unconnected findings with routable pads in this run.",
                "suggestions": [], "assumptions": ADVISORY, "advisory_only": True}
    return {"state": "ANALYTICALLY_ESTIMATED", "message": f"{len(suggestions)} candidate route suggestion(s). Read-only preview.",
            "suggestions": suggestions, "assumptions": ADVISORY, "advisory_only": True}


# ------------------------------------------------------------------ F09 trace optimisation
def trace_optimizer(job: dict) -> dict:
    board = _board(job)
    tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict)]
    if not tracks:
        return _blocked("No routed tracks in the board IR, so no trace optimisation is possible.")
    by_net: dict[str, list[dict]] = {}
    for t in tracks:
        by_net.setdefault(str(t.get("net") or ""), []).append(t)
    suggestions: list[dict] = []
    total_len = 0.0
    for net, ts in sorted(by_net.items()):
        net_len = 0.0
        for t in ts:
            pts = t.get("pts") or []
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                try:
                    net_len += _dist((float(x1), float(y1)), (float(x2), float(y2)))
                except (TypeError, ValueError):
                    continue
        total_len += net_len
        ends = []
        for t in ts:
            pts = t.get("pts") or []
            if len(pts) >= 2:
                try:
                    ends.append((float(pts[0][0]), float(pts[0][1])))
                    ends.append((float(pts[-1][0]), float(pts[-1][1])))
                except (TypeError, ValueError):
                    continue
        if len(ends) < 2:
            continue
        mh = _dist(ends[0], ends[-1])
        if mh > 0 and net_len > mh * 1.25 and len(ts) >= 2:
            saving = round(net_len - mh, 3)
            suggestions.append({"net": net or "(unnamed)", "segments": len(ts), "track_length_mm": round(net_len, 3),
                                "endpoint_distance_mm": round(mh, 3), "possible_saving_mm": saving,
                                "suggestion": "Path is longer than the straight distance between its endpoints; review bends and vias.",
                                "advisory_only": True})
    # duplicate tracks (same layer, same endpoints within 0.01 mm)
    seen: dict[tuple, int] = {}
    for t in tracks:
        pts = t.get("pts") or []
        if len(pts) < 2:
            continue
        try:
            key = (t.get("layer"), tuple(sorted((tuple(round(float(v), 2) for v in pts[0]), tuple(round(float(v), 2) for v in pts[-1])))))
        except (TypeError, ValueError):
            continue
        seen[key] = seen.get(key, 0) + 1
    duplicates = [{"layer": k[0], "endpoints": [list(k[1][0]), list(k[1][1])], "count": n}
                  for k, n in seen.items() if n > 1]
    return {"state": "ANALYTICALLY_ESTIMATED",
            "message": f"{len(tracks)} track segment(s), {round(total_len, 2)} mm total. Advisories only.",
            "track_count": len(tracks), "total_track_length_mm": round(total_len, 3),
            "suggestions": suggestions[:30], "duplicate_tracks": duplicates[:20],
            "assumptions": ADVISORY + ["Savings are geometric (endpoint distance); they ignore obstacles, impedance and current."]}


# ------------------------------------------------------------------ F10 unrouted recovery
def unrouted_recovery(job: dict) -> dict:
    board = _board(job)
    fnds = [f for f in _findings(job) if "unconnected" in str(f.get("title", "")).lower()
            or "unrouted" in str(f.get("title", "")).lower() or "open connection" in str(f.get("title", "")).lower()
            or "connectivity" in str(f.get("category", "")).lower()]
    if not board:
        return _blocked("No board IR, so unrouted connections cannot be grouped.")
    if not fnds:
        return {"state": "NO_UNROUTED", "message": "No unrouted/open connection findings in this run.",
                "groups": [], "suggested_order": [], "assumptions": ADVISORY}
    sev = {"CRITICAL": 0, "ERROR": 1, "WARNING": 2, "INFO": 3}
    groups: dict[str, list[dict]] = {}
    for f in fnds:
        g = str((f.get("refs") or {}).get("net") or f.get("check_id") or "unassigned")
        groups.setdefault(g, []).append({"id": f.get("id"), "title": f.get("title"), "severity": f.get("severity"),
                                         "refs": f.get("refs") or {}})
    ordered = sorted(groups.items(), key=lambda kv: (min(sev.get(i.get("severity", "INFO"), 9) for i in kv[1]), -len(kv[1]), kv[0]))
    return {"state": "ANALYTICALLY_ESTIMATED",
            "message": f"{len(fnds)} unrouted/open finding(s) in {len(groups)} group(s). Only native validation confirms completion.",
            "groups": [{"net_or_group": k, "count": len(v), "findings": v} for k, v in groups.items()],
            "suggested_order": [k for k, _ in ordered],
            "assumptions": ADVISORY + ["Order puts severe and larger groups first; it is a heuristic, not a router."]}


# ------------------------------------------------------------------ F17 gerber comparator
def gerber_compare(job: dict) -> dict:
    ir = (job or {}).get("ir_summary") or {}
    gerbers = ir.get("gerbers") or []
    board = _board(job)
    if not gerbers:
        return _blocked("No Gerber files were parsed in this run, so there is nothing to compare.")
    layers = sorted({g.get("layer") for g in gerbers if g.get("layer")})
    native_cu = set(board.get("copper_layers") or [])
    gerber_cu = {l for l in layers if str(l).endswith(".Cu")}
    mismatches = []
    if native_cu and gerber_cu and native_cu != gerber_cu:
        mismatches.append({"kind": "copper_layer_set", "native": sorted(native_cu), "gerber": sorted(gerber_cu)})
    bbox = board.get("outline_bbox")
    stale = []
    if bbox and len(bbox) == 4:
        for g in gerbers:
            ext = g.get("extents")
            if isinstance(ext, (list, tuple)) and len(ext) >= 4:
                try:
                    dx = max(abs(float(ext[0]) - float(bbox[0])), abs(float(ext[2]) - float(bbox[2])))
                    dy = max(abs(float(ext[1]) - float(bbox[1])), abs(float(ext[3]) - float(bbox[3])))
                    if dx > 1.0 or dy > 1.0:
                        stale.append({"file": g.get("file"), "layer": g.get("layer"), "delta_mm": [round(dx, 2), round(dy, 2)]})
                except (TypeError, ValueError, IndexError):
                    continue
    ambiguous = [g.get("file") for g in gerbers if g.get("ambiguous")]
    checks = [f for f in _findings(job) if f.get("check_id") in ("gerber_vs_pcb", "gerber_completeness")]
    state = "MISMATCH" if (mismatches or stale or ambiguous) else "MATCHED_GEOMETRY_ONLY"
    return {"state": state,
            "message": "Parsed Gerber layers checked against native PCB geometry. Geometry-only comparison; not a fab sign-off.",
            "layers_present": layers, "native_copper_layers": sorted(native_cu),
            "ambiguous_files": ambiguous, "stale_or_mismatched_extents": stale,
            "layer_mismatches": mismatches,
            "existing_check_findings": [{"id": f.get("id"), "title": f.get("title"), "state": f.get("state")} for f in checks],
            "assumptions": ["Gerber arcs/macros are approximated by the parser. Compare extents with 1.0 mm tolerance."]}


# ------------------------------------------------------------------ F18 drill intelligence
def drill_intelligence(job: dict, via_max_diameter_mm: float | None = None) -> dict:
    ir = (job or {}).get("ir_summary") or {}
    try:
        via_threshold = float(via_max_diameter_mm if via_max_diameter_mm is not None
                              else (job.get("options") or {}).get("via_max_diameter_mm", DEFAULT_VIA_MAX_DIAMETER_MM))
    except (TypeError, ValueError):
        via_threshold = DEFAULT_VIA_MAX_DIAMETER_MM
    via_threshold = max(0.05, via_threshold)
    drills = ir.get("drills") or []
    board = _board(job)
    if not drills:
        return _blocked("No Excellon drill files were parsed in this run.")
    tools: dict[Any, dict] = {}
    hole_total = 0
    for d in drills:
        for tool, diam in (d.get("tools") or {}).items():
            try:
                dv = float(diam)
            except (TypeError, ValueError):
                dv = None
            rec = tools.setdefault(str(tool), {"tool": str(tool), "diameter_mm": dv, "hits": 0, "files": []})
            if d.get("file") not in rec["files"]:
                rec["files"].append(d.get("file"))
        for h in d.get("hits") or []:
            hole_total += 1
            rec = tools.setdefault(str(h.get("tool")), {"tool": str(h.get("tool")), "diameter_mm": None, "hits": 0, "files": []})
            rec["hits"] += 1
            if rec["diameter_mm"] is None:
                try:
                    rec["diameter_mm"] = round(float(h.get("d")), 3)
                except (TypeError, ValueError):
                    pass
    # classify with the configured diameter threshold (default 0.45 mm)
    for rec in tools.values():
        dv = rec.get("diameter_mm")
        rec["likely_class"] = "via" if (dv is not None and dv <= via_threshold) else ("component_or_mechanical" if dv is not None else "unknown")
    pcb_vias = len(board.get("vias") or [])
    pad_holes = sum(1 for p in (board.get("pads") or []) if isinstance(p, dict) and (p.get("drill") or 0) > 0)
    return {"state": "ANALYTICALLY_ESTIMATED",
            "message": f"{len(drills)} drill file(s), {len(tools)} tool(s), {hole_total} hole hit(s).",
            "files": len(drills), "hole_hits": hole_total, "tools": sorted(tools.values(), key=lambda r: (r.get("diameter_mm") is None, r.get("diameter_mm") or 0)),
            "pcb_vias": pcb_vias, "pcb_pad_holes": pad_holes,
            "count_matches": (hole_total >= pcb_vias), "via_max_diameter_mm": via_threshold,
            "assumptions": [f"Tool classification by diameter is a heuristic (<={via_threshold:g} mm treated as via). Plating is not inferred."]}


# ------------------------------------------------------------------ F20 assembly feasibility
def assembly_feasibility(job: dict) -> dict:
    board = _board(job)
    fps = [f for f in (board.get("footprints") or []) if isinstance(f, dict)]
    if not fps:
        return _blocked("No footprints in the board IR, so assembly feasibility cannot be inspected.")
    related = [f for f in _findings(job) if f.get("check_id") in ("courtyard_overlap", "placement_vs_pcb", "models_3d", "bom_placement_parity", "silkscreen", "silk_over_pads")]
    with_model = [f for f in fps if f.get("models")]
    sides: dict[str, int] = {}
    no_courtyard = []
    polarity_sensitive = []
    for f in fps:
        sides[str(f.get("side") or f.get("layer") or "unknown")] = sides.get(str(f.get("side") or f.get("layer") or "unknown"), 0) + 1
        if not f.get("courtyard"):
            no_courtyard.append(f.get("ref"))
        ref = str(f.get("ref") or "")
        val = str(f.get("value") or "").upper()
        if (ref.startswith(POLARITY_REF_PREFIXES) or (ref.startswith("C") and "ELEC" in val)) and any(k in val for k in ("LED", "DIODE", "POL", "ELEC")):
            polarity_sensitive.append({"ref": ref, "value": f.get("value"), "rot": f.get("rot")})
    not_tested = []
    if not with_model:
        not_tested.append("3D collision: no 3D models attached to footprints.")
    elif len(with_model) < len(fps):
        missing = [f.get("ref") for f in fps if not f.get("models")]
        not_tested.append("3D collision for footprints without a model: " + ", ".join(str(r) for r in missing[:20]) + ".")
    if not polarity_sensitive:
        not_tested.append("Polarity orientation: no polarity-marked parts identified from value/ref text alone.")
    return {"state": "ANALYTICALLY_ESTIMATED" if fps else "BLOCKED",
            "message": f"{len(fps)} footprint(s) inspected. Courier/clearance/3D details come from checks that ran; unrun data is listed as not tested.",
            "footprints": len(fps), "sides": sides, "with_3d_model": len(with_model),
            "without_courtyard": no_courtyard[:50], "polarity_candidates": polarity_sensitive[:50],
            "related_findings": [{"id": f.get("id"), "check_id": f.get("check_id"), "title": f.get("title"), "state": f.get("state")} for f in related[:50]],
            "not_tested": not_tested,
            "assumptions": ["Assembly feasibility is inferred from parsed geometry and recorded checks, not from a physical assembly trial."]}


# ------------------------------------------------------------------ F23 component risk indicators
def component_risk(job: dict) -> dict:
    ir = (job or {}).get("ir_summary") or {}
    bom = [b for b in (ir.get("bom") or []) if isinstance(b, dict)]
    board = _board(job)
    fps = {f.get("ref"): f for f in (board.get("footprints") or []) if isinstance(f, dict)}
    indicators: list[dict] = []
    if not bom and not fps:
        return _blocked("No BOM or board footprints to inspect for component risk indicators.")
    for b in bom:
        refs = b.get("refs") or []
        tag = ",".join(str(r) for r in refs[:4]) or b.get("value") or "BOM line"
        if not str(b.get("mpn") or "").strip():
            indicators.append({"kind": "missing_mpn", "refs": refs, "detail": f"BOM line for {tag} has no MPN."})
        for r in refs:
            fp = fps.get(r)
            if fp and b.get("footprint") and fp.get("fp_name") and str(fp["fp_name"]) != str(b["footprint"]):
                indicators.append({"kind": "inconsistent_footprint", "refs": [r],
                                   "detail": f"{r}: BOM footprint '{b['footprint']}' vs board footprint '{fp['fp_name']}'."})
            if fp and b.get("value") and fp.get("value") and str(fp["value"]) != str(b["value"]):
                indicators.append({"kind": "inconsistent_value", "refs": [r],
                                   "detail": f"{r}: BOM value '{b['value']}' vs board value '{fp['value']}'."})
    seen_value: dict[str, set] = {}
    for b in bom:
        key = str(b.get("value") or "").strip().upper()
        if key:
            seen_value.setdefault(key, set())
            for r in b.get("refs") or []:
                seen_value[key].add(r)
    ambiguous = [{"value": k, "refs": sorted(v)} for k, v in seen_value.items() if len(v) > 1 and any(k.startswith(p) for p in ("",))]
    # ambiguous identity: same value spread over BOM lines with different MPNs
    by_value: dict[str, set] = {}
    for b in bom:
        v = str(b.get("value") or "").strip().upper()
        if v:
            by_value.setdefault(v, set()).add(str(b.get("mpn") or "").strip().upper())
    for v, mpns in by_value.items():
        if len(mpns) > 1:
            indicators.append({"kind": "ambiguous_identity", "value": v,
                               "detail": f"Value '{v}' maps to multiple MPNs: {', '.join(sorted(m for m in mpns if m)) or 'missing'}."})
    return {"state": "ANALYTICALLY_ESTIMATED" if indicators else "NO_INDICATORS",
            "message": f"{len(indicators)} component risk indicator(s). These are data-quality flags, not counterfeit claims.",
            "indicators": indicators[:100], "indicator_count": len(indicators),
            "assumptions": ["Flags are based only on local BOM and board data. No supplier authenticity or lifecycle database is queried."]}


# ------------------------------------------------------------------ F31 MCU pin conflicts
def mcu_pin_conflicts(job: dict) -> dict:
    sch = _schematic(job)
    nets = sch.get("nets") or {}
    if not nets:
        return _blocked("No schematic net list in the IR, so pin conflicts cannot be checked.")
    pin_nets: dict[str, list[str]] = {}
    for net, pins in nets.items():
        for tag in pins or []:
            pin_nets.setdefault(str(tag), []).append(str(net))
    conflicts = []
    for pin, ns in sorted(pin_nets.items()):
        uniq = sorted(set(ns))
        if len(uniq) > 1:
            conflicts.append({"kind": "pin_on_multiple_nets", "pin": pin, "nets": uniq,
                              "detail": f"Pin {pin} appears on {len(uniq)} different nets."})
    symbols = [s for s in (sch.get("symbols") or []) if isinstance(s, dict)]
    keywords = (job.get("options") or {}).get("mcu_keywords") or MCU_KEYWORDS
    keywords = tuple(str(k).upper() for k in keywords)
    mcus = [s for s in symbols if any(k in (str(s.get("lib_id", "")) + str(s.get("value", ""))).upper() for k in keywords)]
    unconnected = []
    for s in mcus:
        ref = s.get("ref", "")
        for p in s.get("pins") or []:
            tag = f"{ref}.{p.get('number')}"
            if tag not in pin_nets:
                unconnected.append({"ref": ref, "pin": p.get("number"), "name": p.get("name"), "etype": p.get("etype")})
    return {"state": "ANALYTICALLY_ESTIMATED" if (mcus or conflicts) else "NO_MCU_IDENTIFIED",
            "message": f"{len(mcus)} MCU candidate symbol(s), {len(conflicts)} pin conflict(s), {len(unconnected)} pin(s) without a net.",
            "mcus": [{"ref": s.get("ref"), "value": s.get("value"), "lib_id": s.get("lib_id")} for s in mcus],
            "conflicts": conflicts[:100], "pins_without_net": unconnected[:100],
            "mcu_keywords": list(keywords),
            "assumptions": ["MCU detection uses configurable reference/value/library name keywords (options.mcu_keywords or defaults); net assignment comes from the parsed schematic net list only."]}


# ------------------------------------------------------------------ F32/F35 firmware integration & traceability
def firmware_integration(job: dict, firmware: dict | None) -> dict:
    if not firmware:
        return {"state": "BLOCKED",
                "message": "No firmware build metadata was supplied. Provide build status, version and artifacts (or a firmware manifest) to integrate.",
                "firmware": None}
    status = str(firmware.get("build_status") or firmware.get("status") or "").strip().lower()
    ok = status in ("pass", "passed", "ok", "success", "built")
    return {"state": "INTEGRATED_METADATA_ONLY",
            "message": "Firmware build metadata recorded as supplied. PCB Sentinel did not compile or run the firmware.",
            "firmware": {"build_status": status or "unknown", "version": firmware.get("version") or "", "artifacts": firmware.get("artifacts") or [],
                         "built_ok": ok, "source": "user_supplied"}}


def hardware_firmware_trace(job: dict, pinmap: dict | None) -> dict:
    if not pinmap:
        return {"state": "BLOCKED", "message": "No firmware pin map was supplied (expected {mcu_pin: net_name}).",
                "trace": []}
    sch = _schematic(job)
    nets = sch.get("nets") or {}
    trace = []
    for pin, net in dict(pinmap).items():
        members = nets.get(net)
        found = members is not None
        trace.append({"mcu_pin": pin, "firmware_net": net, "net_exists_in_schematic": found,
                      "schematic_pins": members or [],
                      "state": "MATCHED" if found else "MISSING_NET"})
    missing = [t for t in trace if t["state"] == "MISSING_NET"]
    return {"state": "TRACED" if not missing else "GAPS_FOUND",
            "message": f"{len(trace)} firmware pin assignment(s) checked; {len(missing)} net(s) missing from the schematic.",
            "trace": trace, "gaps": missing,
            "assumptions": ["Traceability checks net-name presence only; it does not verify firmware configuration or hardware behaviour."]}


# ------------------------------------------------------------------ F41 layer stack explorer
def layer_stack(job: dict) -> dict:
    board = _board(job)
    if not board:
        return _blocked("No board IR, so the layer stack cannot be shown.")
    layers: dict[str, dict] = {}
    def _add(name: str, kind: str) -> None:
        name = str(name or "").strip()
        if name:
            layers.setdefault(name, {"name": name, "kind": kind, "tracks": 0, "zones": 0, "pads": 0})
    for c in board.get("copper_layers") or []:
        _add(c, "copper")
    for t in board.get("tracks") or []:
        _add(t.get("layer"), "copper")
        if str(t.get("layer") or "") in layers:
            layers[str(t.get("layer"))]["tracks"] += 1
    for z in board.get("zones") or []:
        for l in z.get("layers") or []:
            _add(l, "copper")
            layers[str(l)]["zones"] += 1
    for p in board.get("pads") or []:
        for l in p.get("layers") or []:
            _add(l, "layer")
            layers[str(l)]["pads"] += 1
    opts = (job or {}).get("options") or {}
    stackup = opts.get("stackup") if isinstance(opts.get("stackup"), (list, dict)) else None
    ordered = sorted(layers.values(), key=lambda r: (0 if str(r["name"]).endswith(".Cu") else 1, r["name"]))
    return {"state": "ANALYTICALLY_ESTIMATED",
            "message": f"{len(ordered)} layer(s) found in parsed data. Total board thickness: {board.get('thickness') or 'not declared'}.",
            "board_thickness_mm": board.get("thickness"), "copper_layers": board.get("copper_layers") or [],
            "layers": ordered, "declared_stackup": stackup,
            "assumptions": ["Layer list comes from parsed copper/track/zone/pad data. Dielectric stack-up is shown only if declared in run options."]}


# ------------------------------------------------------------------ F42/F45 3D component + exploded assembly data
def component_3d(job: dict) -> dict:
    board = _board(job)
    fps = [f for f in (board.get("footprints") or []) if isinstance(f, dict)]
    if not fps:
        return _blocked("No footprints in the board IR, so 3D component positions are unavailable.")
    pads = [p for p in (board.get("pads") or []) if isinstance(p, dict)]
    items = []
    for f in fps:
        ref = f.get("ref")
        ref_pads = [p for p in pads if str(p.get("ref")) == str(ref)]
        xs = [float(p["x"]) for p in ref_pads if isinstance(p.get("x"), (int, float))]
        ys = [float(p["y"]) for p in ref_pads if isinstance(p.get("y"), (int, float))]
        if xs and ys:
            bw = max(max(xs) - min(xs), 1.2) + 1.0
            bh = max(max(ys) - min(ys), 1.2) + 1.0
        else:
            bw = bh = 2.0
        is_ic = str(ref or "").upper().startswith(("U", "IC", "Q")) or len(ref_pads) >= 5
        items.append({"ref": ref, "value": f.get("value"), "fp_name": f.get("fp_name"), "x": f.get("x"), "y": f.get("y"),
                      "rot": f.get("rot"), "side": f.get("side") or f.get("layer"),
                      "bbox_mm": [round(min(xs) - 0.5, 3), round(min(ys) - 0.5, 3), round(bw, 3), round(bh, 3)] if xs and ys else None,
                      "height_mm": 1.6 if is_ic else 0.6,
                      "pin_count": len(ref_pads),
                      "models": [{"path": m.get("path"), "exists": m.get("exists")} for m in (f.get("models") or [])]})
    with_model = [i for i in items if i["models"]]
    bbox = board.get("outline_bbox")
    return {"state": "ANALYTICALLY_ESTIMATED" if with_model else "NO_3D_MODELS",
            "message": f"{len(items)} footprint(s); {len(with_model)} have a referenced 3D model. Interactive bounding-box preview; not exact STEP/WRL mesh geometry.",
            "components": items, "with_model": len(with_model),
            "board": {"outline_bbox": bbox if isinstance(bbox, (list, tuple)) and len(bbox) == 4 else None,
                      "thickness_mm": board.get("thickness") or 1.6, "copper_layers": board.get("copper_layers") or []},
            "assumptions": ["Positions, pad-based bounding boxes and model references come from parsed board data; heights are display estimates (1.6 mm for ICs, 0.6 mm for other parts), not measured component heights.",
                            "Exact STEP/WRL mesh geometry is not parsed or rendered."]}


# ------------------------------------------------------------------ P1 net explorer
def net_explorer(job: dict, net: str = "") -> dict:
    """P1.2: collect all geometry and schematic connections for one net."""
    board = _board(job)
    sch = _schematic(job)
    net = str(net or "").strip()
    if not board and not sch:
        return _blocked("No board or schematic IR, so nets cannot be explored.")
    all_nets = set(str(n) for n in (board.get("nets") or []) if n)
    all_nets.update(str(n) for n in (sch.get("nets") or {}).keys() if n)
    if not net:
        return {"state": "NEEDS_NET", "message": "Pick a net to explore its pads, tracks, vias, zones and schematic connections.",
                "available_nets": sorted(all_nets)[:400], "advisory_only": True}
    tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict) and str(t.get("net") or "") == net]
    vias = [v for v in (board.get("vias") or []) if isinstance(v, dict) and str(v.get("net") or "") == net]
    pads = [p for p in (board.get("pads") or []) if isinstance(p, dict) and str(p.get("net") or "") == net]
    zones = [z for z in (board.get("zones") or []) if isinstance(z, dict) and str(z.get("net") or "") == net]
    raw_members = (sch.get("nets") or {}).get(net)
    sch_members = [str(v) for v in (raw_members if isinstance(raw_members, (list, tuple, set)) else ([raw_members] if raw_members is not None else []))]
    if not (tracks or vias or pads or zones or sch_members):
        return {"state": "NOT_FOUND", "message": f"Net '{net}' has no geometry or schematic connections in the parsed IR.",
                "net": net, "available_nets": sorted(all_nets)[:400], "advisory_only": True}
    length = 0.0
    layer_counts: dict[str, int] = {}
    for t in tracks:
        layer = str(t.get("layer") or "unknown")
        layer_counts[layer] = layer_counts.get(layer, 0) + 1
        pts = t.get("pts") or []
        for a, b in zip(pts, pts[1:]):
            try:
                length += _dist((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
            except (TypeError, ValueError, IndexError):
                continue
    xs: list[float] = []
    ys: list[float] = []
    for p in pads + vias:
        if isinstance(p.get("x"), (int, float)) and isinstance(p.get("y"), (int, float)):
            xs.append(float(p["x"])); ys.append(float(p["y"]))
    for t in tracks:
        for pt in t.get("pts") or []:
            try:
                xs.append(float(pt[0])); ys.append(float(pt[1]))
            except (TypeError, ValueError, IndexError):
                continue
    bbox = [round(min(xs) - 1.0, 3), round(min(ys) - 1.0, 3), round(max(xs) + 1.0, 3), round(max(ys) + 1.0, 3)] if xs and ys else board.get("outline_bbox")
    return {"state": "OK", "message": f"Net '{net}': {len(pads)} pad(s), {len(tracks)} track segment(s), {len(vias)} via(s), {len(zones)} zone(s), {len(sch_members)} schematic pin(s).",
            "net": net, "summary": {"pads": len(pads), "tracks": len(tracks), "vias": len(vias), "zones": len(zones),
                                            "schematic_pins": len(sch_members), "track_length_mm": round(length, 3),
                                            "layers": layer_counts},
            "pads": pads[:400], "tracks": tracks[:800], "vias": vias[:400], "zones": zones[:100],
            "schematic_connections": sch_members[:400], "highlight_bbox": bbox,
            "board_outline_bbox": board.get("outline_bbox"),
            "available_nets": sorted(all_nets)[:400], "advisory_only": True,
            "assumptions": ["Geometry comes from parsed IR. Schematic connections are pin tags (ref.pin)."]}


# ------------------------------------------------------------------ P1 BOM/datasheet assistant (local only)
def bom_assistant(job: dict, metadata: dict | None = None) -> dict:
    """P1.6: local BOM enrichment and supplied-metadata comparison. No PDF parsing or network calls."""
    ir = (job or {}).get("ir_summary") or {}
    bom = [b for b in (ir.get("bom") or []) if isinstance(b, dict)]
    sch = _schematic(job)
    board = _board(job)
    symbols = {str(s.get("ref")): s for s in (sch.get("symbols") or []) if isinstance(s, dict)}
    fps = {str(f.get("ref")): f for f in (board.get("footprints") or []) if isinstance(f, dict)}
    pads = [p for p in (board.get("pads") or []) if isinstance(p, dict)]
    meta = metadata if isinstance(metadata, dict) else {}
    if not bom:
        return _blocked("No BOM lines in this run, so the BOM assistant has nothing to inspect.", lines=[], issues=[])
    lines = []
    issues = []
    for i, line in enumerate(bom, 1):
        refs = [str(r) for r in (line.get("refs") or [])]
        row = {"line": line.get("line", i), "refs": refs, "qty": line.get("qty") or len(refs),
               "value": line.get("value") or "", "footprint": line.get("footprint") or "",
               "mpn": str(line.get("mpn") or "").strip(), "checks": []}
        if not row["mpn"]:
            issues.append({"kind": "missing_mpn", "refs": refs, "severity": "WARNING", "detail": "BOM line has no MPN; quote and lifecycle checks stay incomplete."})
        for ref in refs:
            sym = symbols.get(ref)
            fp = fps.get(ref)
            if not sym:
                issues.append({"kind": "missing_in_schematic", "ref": ref, "severity": "ERROR", "detail": f"{ref} is in the BOM but not in the parsed schematic symbols."})
            elif row["value"] and sym.get("value") and str(row["value"]).strip().lower() != str(sym.get("value")).strip().lower():
                issues.append({"kind": "value_mismatch", "ref": ref, "severity": "ERROR", "detail": f"BOM value '{row['value']}' differs from schematic '{sym.get('value')}'."})
            if not fp:
                issues.append({"kind": "missing_on_board", "ref": ref, "severity": "WARNING", "detail": f"{ref} is in the BOM but not in the parsed PCB footprints."})
            else:
                if row["footprint"] and fp.get("fp_name") and str(row["footprint"]).split(":")[-1].strip().lower() != str(fp.get("fp_name")).split(":")[-1].strip().lower():
                    issues.append({"kind": "footprint_mismatch", "ref": ref, "severity": "WARNING", "detail": f"BOM footprint '{row['footprint']}' differs from PCB '{fp.get('fp_name')}'."})
                md = meta.get(ref) or meta.get(row["mpn"]) or meta.get("*")
                if isinstance(md, dict):
                    ref_pads = [p for p in pads if str(p.get("ref")) == ref]
                    comp = {"ref": ref, "fields": []}
                    exp_pins = md.get("pin_count")
                    if exp_pins is not None:
                        match = int(exp_pins) == len({str(p.get("number")) for p in ref_pads})
                        comp["fields"].append({"field": "pin_count", "supplied": exp_pins, "board_pads": len({str(p.get("number")) for p in ref_pads}), "state": "OK" if match else "MISMATCH"})
                        if not match:
                            issues.append({"kind": "metadata_mismatch", "ref": ref, "severity": "WARNING", "detail": f"Supplied pin_count {exp_pins} differs from {len({str(p.get('number')) for p in ref_pads})} board pads."})
                    for field in ("package", "footprint"):
                        if md.get(field):
                            actual = str(fp.get("fp_name") or "") if fp else ""
                            match = str(md[field]).lower() in actual.lower() or actual.lower().endswith(str(md[field]).lower())
                            comp["fields"].append({"field": field, "supplied": md[field], "board": actual, "state": "OK" if match else "REVIEW"})
                    if md.get("datasheet_revision"):
                        comp["datasheet_revision"] = md["datasheet_revision"]
                    if md.get("page"):
                        comp["datasheet_page"] = md["page"]
                    row["checks"].append(comp)
        row["state"] = "OK" if not any(x in ("value_mismatch", "missing_in_schematic") for x in [iss["kind"] for iss in issues if iss.get("ref") in refs]) else "REVIEW"
        lines.append(row)
    return {"state": "OK" if not any(x["severity"] == "ERROR" for x in issues) else "REVIEW",
            "message": f"{len(lines)} BOM line(s) inspected locally; {len(issues)} issue(s); {len(meta)} metadata target(s) supplied.",
            "lines": lines, "issues": issues, "metadata_supplied": sorted(str(k) for k in meta.keys()),
            "assumptions": ["Local BOM, schematic and PCB IR only; no supplier lookup, no PDF download and no network call.",
                            "Datasheet metadata may be supplied by the user as JSON; compare pinout and footprint manually against the actual datasheet PDF."]}


# ------------------------------------------------------------------ P1 signal animation enhancements


def exploded_assembly(job: dict) -> dict:
    board = _board(job)
    fps = [f for f in (board.get("footprints") or []) if isinstance(f, dict)]
    if not fps:
        return _blocked("No footprints in the board IR, so no exploded assembly data is available.")
    items = []
    for i, f in enumerate(sorted(fps, key=lambda r: (str(r.get("side") or r.get("layer") or ""), str(r.get("ref") or "")))):
        side = str(f.get("side") or f.get("layer") or "unknown")
        items.append({"order": i + 1, "ref": f.get("ref"), "value": f.get("value"), "x": f.get("x"), "y": f.get("y"),
                      "rot": f.get("rot"), "side": side, "explode_axis": "z", "explode_offset": i + 1,
                      "has_model": bool(f.get("models"))})
    return {"state": "ILLUSTRATIVE_ONLY", "message": "Exploded assembly order is illustrative; offsets are display-only.",
            "items": items, "assumptions": ["Explode order is alphabetical by side and reference. No mechanical fit or assembly simulation is implied."]}


# ------------------------------------------------------------------ F43 signal animation mode
def signal_animation(job: dict, net: str) -> dict:
    board = _board(job)
    tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict) and str(t.get("net") or "") == str(net)]
    if not board:
        return _blocked("No board IR, so signal animation data is unavailable.")
    if not tracks:
        return {"state": "NOT_FOUND", "message": f"Net '{net}' has no routed track segments in the parsed board IR.",
                "net": net, "path": [], "illustrative_only": True}
    pts: list[list[float]] = []
    for t in tracks:
        for seg in (t.get("pts") or []):
            try:
                p = [round(float(seg[0]), 3), round(float(seg[1]), 3)]
            except (TypeError, ValueError, IndexError):
                continue
            if not pts or pts[-1] != p:
                pts.append(p)
    return {"state": "ILLUSTRATIVE_ONLY",
            "message": f"Illustrative path for net '{net}' from track segment order. Not a timing or signal-integrity view.",
            "net": net, "segments": len(tracks), "path": pts[:500], "illustrative_only": True,
            "assumptions": ["Path order follows parsed track order and is not guaranteed to be an electrical traversal."]}


# ------------------------------------------------------------------ F37 revision timeline
def revision_timeline(jobs: list[dict]) -> dict:
    jobs = sorted([j for j in jobs if isinstance(j, dict)], key=lambda j: str(j.get("created_at") or j.get("finished_at") or ""))
    if not jobs:
        return {"state": "NO_RUNS", "message": "No runs stored for this project yet.", "timeline": []}
    timeline = []
    prev = None
    for j in jobs:
        fc = (j.get("progress") or {}).get("finding_counts") or {}
        delta = None
        if prev is not None:
            pf = (prev.get("progress") or {}).get("finding_counts") or {}
            delta = {k: (fc.get(k, 0) - pf.get(k, 0)) for k in ("FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE")}
        timeline.append({"job_id": j.get("id"), "status": j.get("status"), "profile": j.get("profile"),
                         "gate": j.get("gate"), "created_at": j.get("created_at"), "finished_at": j.get("finished_at"),
                         "finding_counts": fc, "delta_from_previous": delta,
                         "gate_changed": (prev.get("gate") != j.get("gate")) if prev is not None else None})
        prev = j
    return {"state": "OK", "message": f"{len(timeline)} run(s) in the timeline, oldest first.", "timeline": timeline}


# ------------------------------------------------------------------ F21 lifecycle (manual/source evidence only)
def lifecycle_list(data_dir: Path) -> dict:
    p = Path(data_dir) / "lifecycle.json"
    data = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    return {"records": data, "note": "Lifecycle status is manual/source-supplied only. No supplier database is queried."}


def lifecycle_set(data_dir: Path, mpn: str, status: str, source: str, revision: str = "", note: str = "") -> dict:
    mpn = (mpn or "").strip()
    status = (status or "").strip().lower()
    source = (source or "").strip()
    if not mpn:
        raise ValueError("mpn is required")
    if status not in ("active", "nrnd", "eol", "obsolete", "unknown"):
        raise ValueError("status must be active, nrnd, eol, obsolete or unknown")
    if not source:
        raise ValueError("source evidence (URL or document reference) is required")
    p = Path(data_dir) / "lifecycle.json"
    data = lifecycle_list(data_dir)["records"]
    data[mpn] = {"mpn": mpn, "status": status, "source": source, "revision": revision, "note": note, "updated_at": _now()}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return {"records": data}


# ------------------------------------------------------------------ F22 alternative comparison (never auto-substitute)
COMPARE_FIELDS = ("mpn", "package", "footprint", "pin_count", "value", "tolerance", "voltage", "current", "temperature_range", "ratings")


def alternatives(target: dict | None, candidates: list[dict] | None) -> dict:
    if not target or not cands_check(candidates):
        return {"state": "BLOCKED", "message": "Provide the target part and at least one candidate part to compare.",
                "candidates": [], "auto_substitute": False}
    rows = []
    for c in candidates:
        diffs = []
        for k in COMPARE_FIELDS:
            tv, cv = target.get(k), c.get(k)
            if tv not in (None, "") and cv not in (None, "") and str(tv).strip().lower() != str(cv).strip().lower():
                diffs.append({"field": k, "target": tv, "candidate": cv})
        missing = [k for k in ("mpn", "package", "footprint") if not str(c.get(k) or "").strip()]
        rows.append({"candidate": c, "compatible_fields": not diffs, "differences": diffs,
                     "missing_fields": missing,
                     "note": "Verify pinout, ratings and footprint manually. Never auto-substitutes."})
    return {"state": "COMPARISON_ONLY",
            "message": f"{len(rows)} candidate(s) compared against the target. No substitution is made automatically.",
            "candidates": rows, "auto_substitute": False,
            "assumptions": ["Comparison is field-by-field on supplied data only. Missing data is not assumed compatible."]}


def cands_check(candidates: list[dict] | None) -> bool:
    return isinstance(candidates, list) and len(candidates) > 0 and all(isinstance(c, dict) for c in candidates)


# ------------------------------------------------------------------ F48 manufacturer quote preparation (no prices fetched)
def quote_prep(job: dict) -> dict:
    ir = (job or {}).get("ir_summary") or {}
    bom = [b for b in (ir.get("bom") or []) if isinstance(b, dict)]
    if not bom:
        return _blocked("No BOM lines in this run, so a quote request cannot be prepared.")
    lines = []
    missing_mpn = []
    for i, b in enumerate(bom, 1):
        mpn = str(b.get("mpn") or "").strip()
        if not mpn:
            missing_mpn.append(",".join(str(r) for r in (b.get("refs") or [])) or f"line {b.get('line', i)}")
        lines.append({"line": i, "refs": b.get("refs") or [], "qty": b.get("qty") or len(b.get("refs") or []),
                      "value": b.get("value") or "", "footprint": b.get("footprint") or "", "mpn": mpn,
                      "status": "ready" if mpn else "needs_mpn"})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["line", "refs", "qty", "value", "footprint", "mpn", "status"])
    for l in lines:
        w.writerow([l["line"], " ".join(l["refs"]), l["qty"], l["value"], l["footprint"], l["mpn"], l["status"]])
    return {"state": "READY" if not missing_mpn else "NEEDS_MPN",
            "message": f"Quote preparation for {len(lines)} BOM line(s). No prices are fetched and no supplier is contacted.",
            "lines": lines, "missing_mpn": missing_mpn, "csv": buf.getvalue(),
            "assumptions": ["Quantities and MPNs come from the local BOM only. The user sends the request to a supplier of their choice."]}


# ------------------------------------------------------------------ local stores: F36 reviews, F39 assignments, F40 audit trail
def _store_file(data_dir: Path, kind: str, job_id: str) -> Path:
    safe = "".join(ch for ch in str(job_id) if ch.isalnum() or ch in "-_")
    p = Path(data_dir) / kind
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{safe}.json"


def reviews_list(data_dir: Path, job_id: str) -> list[dict]:
    p = _store_file(data_dir, "reviews", job_id)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def review_add(data_dir: Path, job_id: str, author: str, verdict: str, comment: str = "") -> list[dict]:
    author = (author or "").strip()
    verdict = (verdict or "").strip().lower()
    if not author:
        raise ValueError("author is required")
    if verdict not in ("approve", "request_changes", "comment"):
        raise ValueError("verdict must be approve, request_changes or comment")
    rows = reviews_list(data_dir, job_id)
    rows.append({"id": "R-" + uuid.uuid4().hex[:10], "author": author[:80], "verdict": verdict,
                 "comment": (comment or "")[:4000], "created_at": _now()})
    _store_file(data_dir, "reviews", job_id).write_text(json.dumps(rows, indent=2), encoding="utf-8")
    audit_append(data_dir, job_id, "review", author, {"verdict": verdict})
    return rows


def assignments_list(data_dir: Path, job_id: str) -> dict:
    p = _store_file(data_dir, "assignments", job_id)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def assignment_set(data_dir: Path, job_id: str, finding_id: str, assignee: str, status: str = "open", note: str = "") -> dict:
    finding_id = (finding_id or "").strip()
    assignee = (assignee or "").strip()
    status = (status or "open").strip().lower()
    if not finding_id or not assignee:
        raise ValueError("finding_id and assignee are required")
    if status not in ("open", "in_progress", "resolved", "wont_fix"):
        raise ValueError("status must be open, in_progress, resolved or wont_fix")
    data = assignments_list(data_dir, job_id)
    data[finding_id] = {"finding_id": finding_id, "assignee": assignee[:80], "status": status,
                        "note": (note or "")[:2000], "updated_at": _now()}
    _store_file(data_dir, "assignments", job_id).write_text(json.dumps(data, indent=2), encoding="utf-8")
    audit_append(data_dir, job_id, "assignment", assignee, {"finding_id": finding_id, "status": status})
    return data


def _audit_file(data_dir: Path, job_id: str) -> Path:
    safe = "".join(ch for ch in str(job_id) if ch.isalnum() or ch in "-_")
    p = Path(data_dir) / "audit"
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{safe}.jsonl"


def audit_append(data_dir: Path, job_id: str, action: str, actor: str = "local", detail: dict | None = None) -> dict:
    p = _audit_file(data_dir, job_id)
    prev = ""
    if p.exists():
        lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        if lines:
            try:
                prev = json.loads(lines[-1]).get("hash", "")
            except Exception:
                prev = ""
    entry = {"seq": (len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0) + 1,
             "time": _now(), "action": action, "actor": (actor or "local")[:80],
             "detail": detail or {}, "prev_hash": prev}
    raw = json.dumps({k: entry[k] for k in ("seq", "time", "action", "actor", "detail", "prev_hash")}, sort_keys=True)
    entry["hash"] = hashlib.sha256((prev + raw).encode("utf-8")).hexdigest()
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def audit_list(data_dir: Path, job_id: str) -> dict:
    p = _audit_file(data_dir, job_id)
    entries = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    entries.append(json.loads(line))
                except Exception:
                    continue
    ok = True
    prev = ""
    for e in entries:
        raw = json.dumps({k: e.get(k) for k in ("seq", "time", "action", "actor", "detail", "prev_hash")}, sort_keys=True)
        if e.get("prev_hash") != prev or hashlib.sha256((prev + raw).encode("utf-8")).hexdigest() != e.get("hash"):
            ok = False
        prev = e.get("hash", "")
    return {"entries": entries, "chain_valid": ok,
            "note": "Local append-only audit trail with hash chaining. It is not a remote tamper-proof log."}


# ------------------------------------------------------------------ F30 voice/local command assistant
def voice_command(job: dict, text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise ValueError("command text is empty")
    low = text.lower()
    if low.startswith("search"):
        term = text[6:].strip()
        q = term.lower()
        hits = []
        if q:
            for f in _findings(job):
                hay = " ".join(str(f.get(k, "")) for k in ("id", "title", "explanation", "evidence", "check_id")).lower()
                if q in hay:
                    hits.append({"type": "finding", "id": f.get("id"), "title": f.get("title"), "state": f.get("state")})
            for name in _board(job).get("nets") or []:
                if q in str(name).lower():
                    hits.append({"type": "net", "title": name})
            for fp in _board(job).get("footprints") or []:
                if q in str(fp.get("ref", "")).lower() or q in str(fp.get("value", "")).lower():
                    hits.append({"type": "footprint", "title": fp.get("ref"), "value": fp.get("value")})
        return {"state": "OK", "command": "search", "query": term, "results": hits[:50],
                "note": "Local text command; no audio stored."}
    from . import assistant as assistant_mod
    mode = assistant_mod.mode()
    if mode == "off":
        return {"state": "BLOCKED", "command": "assistant",
                "message": "Enable the local assistant with PCB_SENTINEL_ASSISTANT=local to answer spoken/text commands."}
    ans = assistant_mod.answer_local(job, text)
    return {"state": "OK", "command": "assistant", "answer": ans["answer"], "references": ans["references"],
            "note": "Local deterministic assistant. Speech, if used, comes from the browser's own speech recognition and is never uploaded by PCB Sentinel."}
