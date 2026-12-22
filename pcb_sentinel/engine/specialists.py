"""Specialist local analyses (F01-F05, F08, F11-F15, F24, F25, F28, F33, F34, F44, F47).

Every helper is deterministic, local and read-only. Missing inputs are reported as
BLOCKED / NOT_TESTED / LIMITED. Estimates are labelled ``analytically_estimated``
and never presented as physical measurements, field-solver results or certification.
"""
from __future__ import annotations

import math
import random
import re
from typing import Any

from . import compare as compare_mod
from .toolkit import _board, _dist, _findings, _schematic

ESTIMATED = "ANALYTICALLY_ESTIMATED"
LIMITED = "LIMITED"
BLOCKED = "BLOCKED"
NOT_TESTED = "NOT_TESTED"
NOT_APPLICABLE = "NOT_APPLICABLE"


def _out(state: str, message: str, **extra) -> dict:
    d = {"state": state, "message": message, "evidence_type": "analytically_estimated",
         "advisory_only": True}
    d.update(extra)
    return d


def _num(v: Any, default: float | None = None) -> float | None:
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _opt(job: dict, key: str, default: Any = None) -> Any:
    v = ((job or {}).get("options") or {}).get(key)
    return default if v is None else v


def _safe_ref(text: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", str(text or "x"))[:40] or "x"


def _pins(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value]
    if isinstance(value, dict):
        return [str(v) for v in value.values()]
    if isinstance(value, (int, float)):
        return [str(value)]
    return []


def _parse_value(text: Any, kind: str) -> float | None:
    """Parse values like 10k, 4.7k, 100nF, 4u7, 1M into base units."""
    from .checks.simulation import parse_value
    return parse_value(str(text or ""), kind)


# ------------------------------------------------------------------ F01 net classification
_POWER_RE = re.compile(r"(^|[^A-Za-z])(VCC|VDD|VIN|VBAT|VUSB|VSYS|VREF|PWR|POWER|VBUS|\+?\d+V\d*|\d+V\d+)([^A-Za-z]|$)", re.I)
_GROUND_RE = re.compile(r"(^|[^A-Za-z])(GND|AGND|DGND|PGND|EARTH|VSS|0V)([^A-Za-z]|$)", re.I)
_CLOCK_RE = re.compile(r"(CLK|SCLK|SCK|XTAL|OSC|MCLK|HSE|LSE|CLKOUT)", re.I)
_RESET_RE = re.compile(r"(RESET|NRST|RST|BOOT0|BOOT1)", re.I)
_DIFF_RE = re.compile(r"(?:_[PN]$|^[A-Za-z0-9]+[+-]$|D[+-]$|TX[+-]|RX[+-]|CAN[HL]|USB_D[+-]|DP|DM)", re.I)
_HS_RE = re.compile(r"(USB|HDMI|PCIE|PCIe|ETHERNET|ETH_|MIPI|SATA|LVDS|CLK|SCK|SPI|SDIO|RMII|RGMII|DDR|LVDS)", re.I)
_ANALOG_RE = re.compile(r"(ADC|AIN|ANALOG|VREF|DAC|SENSE|CURR|TEMP|AUDIO|MIC|OPA|VCM)", re.I)
_CONTROL_RE = re.compile(r"(^|[^A-Za-z])(EN|ENABLE|CS|SS|INT|IRQ|PWM|FAULT|ALERT|SHDN|OE|LATCH|STROBE|DRDY)([^A-Za-z]|$|\d)", re.I)
_CONNECTOR_RE = re.compile(r"(CONN|HEADER|J\d|USB_|DIP|SWD|JTAG|UART|RX|TX)", re.I)


def net_classification(job: dict) -> dict:
    """F01: evidence-based net classification. Names alone give low confidence."""
    sch = _schematic(job)
    nets = sch.get("nets") or {}
    board = _board(job)
    if not nets and not (board.get("nets") or []):
        return _out(BLOCKED, "No schematic or board net list in the parsed IR.")
    all_nets = sorted(set(nets.keys()) | set(str(n) for n in (board.get("nets") or []) if n))
    declared_diff = set()
    for pair in (_opt(job, "diff_pairs") or []):
        if isinstance(pair, (list, tuple)):
            declared_diff.update(str(x) for x in pair)
        elif isinstance(pair, dict):
            declared_diff.update(str(x) for x in (pair.get("nets") or pair.get("p") or pair.get("n") or []))
    declared_hs = {str(x) for x in (_opt(job, "high_speed_nets") or [])}
    symbols = {s.get("ref"): s for s in (sch.get("symbols") or []) if isinstance(s, dict)}

    rows = []
    counts: dict[str, int] = {}
    for net in all_nets:
        cats: list[str] = []
        ev: list[str] = []
        if _GROUND_RE.search(net):
            cats.append("ground"); ev.append(f"net name matches ground pattern: {net}")
        if _POWER_RE.search(net):
            cats.append("power"); ev.append(f"net name matches power pattern: {net}")
        if _CLOCK_RE.search(net):
            cats.append("clock"); ev.append(f"net name matches clock pattern: {net}")
        if _RESET_RE.search(net):
            cats.append("reset"); ev.append(f"net name matches reset/boot pattern: {net}")
        if net in declared_diff or _DIFF_RE.search(net):
            cats.append("differential")
            ev.append("declared in options.diff_pairs" if net in declared_diff else f"net name matches pair pattern: {net}")
        if net in declared_hs or _HS_RE.search(net):
            cats.append("high_speed")
            ev.append("declared in options.high_speed_nets" if net in declared_hs else f"net name matches high-speed pattern: {net}")
        if _ANALOG_RE.search(net):
            cats.append("analog"); ev.append(f"net name matches analog pattern: {net}")
        if _CONTROL_RE.search(net):
            cats.append("control"); ev.append(f"net name matches control pattern: {net}")
        if _CONNECTOR_RE.search(net):
            cats.append("connector"); ev.append(f"net name matches connector/interface pattern: {net}")
        # pin-type evidence from schematic symbols
        members = nets.get(net) or []
        pin_names = []
        for tag in members:
            ref, _, pnum = str(tag).rpartition(".")
            sym = symbols.get(ref) or {}
            for p in sym.get("pins") or []:
                if str(p.get("number")) == pnum:
                    pn = str(p.get("name") or p.get("etype") or "")
                    if pn:
                        pin_names.append(pn)
                    if str(p.get("etype") or "").lower() in ("power_in", "power_out", "pwr_in", "pwr_out"):
                        if "power" not in cats:
                            cats.append("power")
                        ev.append(f"pin {tag} has power electrical type")
        if any(ctx := re.search(r"(CLK|SCK|MCLK)", pn, re.I) for pn in pin_names):
            if "clock" not in cats:
                cats.append("clock"); ev.append("symbol pin name matches clock")
        if any(re.search(r"(VCC|VDD|GND|VSS)", pn, re.I) for pn in pin_names):
            if not any(c in cats for c in ("power", "ground")):
                cats.append("power"); ev.append("symbol pin name matches supply")
        if not cats:
            cats = ["unknown"]
            ev.append("no net name, pin name or declared option matched")
        if not any("pin" in e for e in ev):
            cats.append("digital") if "unknown" not in cats and "analog" not in cats else None
            if "digital" in cats:
                ev.append("default digital classification from connected schematic pins (heuristic)")
        confidence = "medium" if any("declared" in e or "pin " in e for e in ev) else "low"
        rows.append({"net": net, "categories": cats, "evidence": ev, "confidence": confidence,
                     "pin_count": len(members)})
        for c in cats:
            counts[c] = counts.get(c, 0) + 1
    return _out(ESTIMATED,
                f"{len(rows)} net(s) classified from names, pin types and declared options. Names alone are not proof.",
                nets=rows, counts=counts,
                assumptions=["Classification uses net names, schematic pin names/types and declared options only.",
                             "It does not trace drivers or analyse signal intent; treat low-confidence labels as hints."])


# ------------------------------------------------------------------ F02 net criticality
DEFAULT_WEIGHTS = {"classification": 1.0, "findings": 1.0, "fanout": 0.5, "length": 0.5, "vias": 0.5, "unrouted": 2.0}
_CLASS_WEIGHT = {"power": 3.0, "ground": 2.0, "clock": 3.0, "reset": 2.5, "differential": 2.5,
                 "high_speed": 2.5, "analog": 2.0, "control": 1.5, "connector": 1.5, "digital": 1.0, "unknown": 0.5}


def net_criticality(job: dict, weights: dict | None = None) -> dict:
    """F02: transparent, configurable weighted risk index per net."""
    w = dict(DEFAULT_WEIGHTS)
    for k, v in (weights or {}).items():
        if k in w and isinstance(v, (int, float)) and math.isfinite(float(v)):
            w[k] = float(v)
    cls = net_classification(job)
    if cls["state"] == BLOCKED:
        return cls
    cats = {r["net"]: r["categories"] for r in cls["nets"]}
    fnds = _findings(job)
    board = _board(job)
    tracks = {n: [] for n in cats}
    for t in board.get("tracks") or []:
        if isinstance(t, dict) and str(t.get("net") or "") in tracks:
            tracks[str(t.get("net"))].append(t)
    vias = {n: 0 for n in cats}
    for v in board.get("vias") or []:
        if isinstance(v, dict) and str(v.get("net") or "") in vias:
            vias[str(v.get("net") or "")] += 1
    sch_nets = _schematic(job).get("nets") or {}
    rows = []
    for net in cats:
        length = 0.0
        for t in tracks[net]:
            pts = t.get("pts") or []
            for a, b in zip(pts, pts[1:]):
                try:
                    length += _dist((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
                except (TypeError, ValueError, IndexError):
                    continue
        nf = [f for f in fnds if str((f.get("refs") or {}).get("net") or f.get("net") or "") == net]
        sev = {"CRITICAL": 4.0, "ERROR": 3.0, "WARNING": 1.5, "INFO": 0.5}
        finding_score = sum(sev.get(str(f.get("severity")), 1.0) for f in nf if f.get("state") in ("FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE"))
        unrouted = sum(1 for f in nf if "unrout" in str(f.get("title", "")).lower() or "unconnected" in str(f.get("title", "")).lower()
                       or "open connection" in str(f.get("title", "")).lower())
        fanout = len(_pins(sch_nets.get(net)) or [])
        cls_score = max([_CLASS_WEIGHT.get(c, 1.0) for c in cats[net]] or [0.5])
        components = {
            "classification": round(w["classification"] * cls_score, 3),
            "findings": round(w["findings"] * finding_score, 3),
            "fanout": round(w["fanout"] * min(fanout, 20) / 2.0, 3),
            "length": round(w["length"] * min(length, 1000.0) / 10.0, 3),
            "vias": round(w["vias"] * vias[net], 3),
            "unrouted": round(w["unrouted"] * unrouted, 3),
        }
        score = round(sum(components.values()), 3)
        rows.append({"net": net, "categories": cats[net], "score": score, "components": components,
                     "finding_count": len(nf), "unrouted_count": unrouted, "fanout": fanout,
                     "track_length_mm": round(length, 3), "vias": vias[net],
                     "finding_ids": [f.get("id") for f in nf][:20]})
    rows.sort(key=lambda r: (-r["score"], r["net"]))
    return _out(ESTIMATED,
                f"{len(rows)} net(s) ranked by a transparent weighted index. It is not a failure probability and does not replace release rules.",
                weights=w, formula="score = classification*w + findings*w + fanout*w/2 + length_mm*w/10 + vias*w + unrouted*w",
                nets=rows,
                assumptions=["Weights are configurable and visible; finding severity values are CRITICAL=4, ERROR=3, WARNING=1.5, INFO=0.5.",
                             "Length is capped at 1000 mm and fanout at 20 for scoring. The index is not calibrated to field failures."])


# ------------------------------------------------------------------ F03 copper path resistance
COPPER_RHO_20C = 1.72e-8  # ohm*m, annealed copper at 20 C
COPPER_ALPHA = 0.00393   # 1/C


def copper_resistance(job: dict, inputs: dict | None = None) -> dict:
    """F03: estimate copper path resistance from geometry and declared inputs."""
    inputs = inputs or {}
    board = _board(job)
    tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict)]
    if not tracks:
        return _out(BLOCKED, "No routed tracks in the board IR, so copper resistance cannot be estimated.")
    thickness = _num(inputs.get("copper_thickness_mm", _opt(job, "copper_thickness_mm")), None)
    if thickness is None or thickness <= 0:
        return _out(LIMITED, "Copper thickness is not declared (options.copper_thickness_mm or inputs.copper_thickness_mm), so resistance is NOT_TESTED.",
                    tested=False, nets=[])
    temp_c = _num(inputs.get("temperature_c", 25.0), 25.0) or 25.0
    rho = COPPER_RHO_20C * (1.0 + COPPER_ALPHA * (temp_c - 20.0))
    currents = {}
    for src in (inputs.get("net_currents"), _opt(job, "net_currents")):
        if isinstance(src, dict):
            for k, v in src.items():
                if _num(v) is not None:
                    currents[str(k)] = float(v)
    via_len_m = _num(inputs.get("via_barrel_length_mm"), None)
    via_len_m = via_len_m / 1000.0 if via_len_m else None
    via_d_outer_mm = _num(inputs.get("via_diameter_mm"), None)
    via_d_drill_mm = _num(inputs.get("via_drill_mm"), None)
    rows = []
    for net, ts in sorted(_group_tracks(tracks).items()):
        length_mm = 0.0
        width_sum = 0.0
        nseg = 0
        for t in ts:
            pts = t.get("pts") or []
            w = _num(t.get("width"), None)
            w = w if w and w > 0 else _num(_opt(job, "trace_width_mm", 0.25), 0.25)
            for a, b in zip(pts, pts[1:]):
                try:
                    seg = _dist((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
                except (TypeError, ValueError, IndexError):
                    continue
                length_mm += seg
                width_sum += seg * w
                nseg += 1
        if nseg == 0 or width_sum <= 0:
            continue
        avg_w = width_sum / length_mm if length_mm else 0.0
        area_m2 = (avg_w / 1000.0) * (thickness / 1000.0)
        r_track = rho * (length_mm / 1000.0) / area_m2 if area_m2 > 0 else None
        via_count = sum(1 for v in (board.get("vias") or []) if isinstance(v, dict) and str(v.get("net") or "") == net)
        r_via = None
        via_note = "Via resistance not included: via barrel length and diameter/drill were not declared."
        if via_count and via_len_m and via_d_outer_mm and via_d_drill_mm and via_d_outer_mm > via_d_drill_mm > 0:
            r_via_each = rho * via_len_m / (math.pi / 4.0 * ((via_d_outer_mm / 1000.0) ** 2 - (via_d_drill_mm / 1000.0) ** 2))
            r_via = r_via_each * via_count
            via_note = f"Via barrel resistance included for {via_count} via(s) with declared geometry."
        total = (r_track or 0.0) + (r_via or 0.0) if r_track is not None else None
        current = currents.get(net)
        drop = round(total * current, 6) if total is not None and current is not None else None
        rows.append({"net": net, "track_length_mm": round(length_mm, 3), "avg_width_mm": round(avg_w, 4),
                     "segments": nseg, "vias": via_count, "resistance_ohm": round(total, 6) if total is not None else None,
                     "via_resistance_ohm": round(r_via, 6) if r_via is not None else None,
                     "declared_current_a": current, "voltage_drop_v": drop, "via_note": via_note})
    if not rows:
        return _out(LIMITED, "Track geometry produced no usable segments; copper resistance is NOT_TESTED.", tested=False, nets=[])
    state = ESTIMATED if any(r["voltage_drop_v"] is not None for r in rows) else LIMITED
    msg = f"{len(rows)} net(s) estimated with rho={COPPER_RHO_20C:.3g} ohm*m and alpha={COPPER_ALPHA} /C at {temp_c:g} C."
    if state == LIMITED:
        msg += " Declared net currents are missing, so voltage drop is NOT_TESTED."
    return _out(state, msg, copper_thickness_mm=thickness, temperature_c=temp_c, resistivity_ohm_m=round(rho, 12),
                nets=rows, tested=any(r["resistance_ohm"] is not None for r in rows),
                assumptions=["Uniform copper thickness and resistivity; temperature coefficient applied linearly.",
                             "Current density, skin effect and connector/contact resistance are not modelled.",
                             "Missing via geometry leaves via resistance excluded and noted per net."])


def _group_tracks(tracks: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for t in tracks:
        out.setdefault(str(t.get("net") or ""), []).append(t)
    return out


# ------------------------------------------------------------------ F04 via reliability
def via_reliability(job: dict) -> dict:
    """F04: geometry-only via inspection. Plating quality and lifetime are never inferred."""
    board = _board(job)
    vias = [v for v in (board.get("vias") or []) if isinstance(v, dict)]
    if not vias:
        return _out(BLOCKED, "No vias in the parsed board IR.")
    layers = board.get("copper_layers") or []
    mfr = _opt(job, "manufacturer", "generic-2layer")
    from .profiles import MANUFACTURER_PROFILES
    prof = MANUFACTURER_PROFILES.get(str(mfr), {})
    min_annular = _num(prof.get("min_annular"), None)
    min_drill = _num(prof.get("min_drill"), None)
    rows = []
    missing_geometry = 0
    warnings = 0
    for v in vias:
        x, y = v.get("x"), v.get("y")
        diameter = _num(v.get("diameter", v.get("size")), None)
        drill = _num(v.get("drill"), None)
        if diameter is None or drill is None:
            missing_geometry += 1
            rows.append({"x": x, "y": y, "net": v.get("net"), "state": NOT_TESTED,
                         "reason": "Via diameter and drill are not both present in parsed geometry."})
            continue
        annular = round((diameter - drill) / 2.0, 4)
        issues = []
        if annular <= 0:
            issues.append("annular ring is not positive: drill is not smaller than via diameter")
        elif min_annular is not None and annular < min_annular:
            issues.append(f"annular ring {annular} mm below profile minimum {min_annular} mm")
        if min_drill is not None and drill < min_drill:
            issues.append(f"drill {drill} mm below profile minimum {min_drill} mm")
        state = "REVIEW" if issues else "PASS"
        if issues:
            warnings += 1
        rows.append({"x": x, "y": y, "net": v.get("net"), "diameter_mm": diameter, "drill_mm": drill,
                     "annular_ring_mm": annular, "layer_span": v.get("layers") or v.get("kind") or "unknown",
                     "copper_layers": len(layers), "state": state, "issues": issues})
    if missing_geometry == len(vias):
        return _out(LIMITED, "Via geometry (diameter/drill) is missing for every via, so via checks are NOT_TESTED.",
                    vias=rows, tested=False)
    state = ESTIMATED if warnings == 0 else "REVIEW"
    return _out(state, f"{len(vias)} via(s) inspected from geometry only; {warnings} review item(s); {missing_geometry} without geometry.",
                manufacture_profile=str(mfr), vias=rows, missing_geometry=missing_geometry,
                assumptions=["Only geometry (diameter, drill, layer span) is checked.",
                             "Plating quality, barrel fatigue life and manufacturing defects are NOT inferred."])


# ------------------------------------------------------------------ F05 return path
def return_path_analyzer(job: dict) -> dict:
    """F05: geometry facts + heuristics for declared high-speed nets."""
    board = _board(job)
    tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict)]
    if not tracks:
        return _out(BLOCKED, "No routed tracks in the board IR, so return paths cannot be inspected.")
    hs = {str(x) for x in (_opt(job, "high_speed_nets") or [])}
    cls = net_classification(job)
    if cls.get("nets"):
        for r in cls["nets"]:
            if "high_speed" in r["categories"] and r["confidence"] == "medium":
                hs.add(r["net"])
    if not hs:
        return _out(NOT_TESTED, "No high-speed nets are declared (options.high_speed_nets) or confidently classified, so return paths are NOT_TESTED.",
                    tested=False, nets=[])
    copper = board.get("copper_layers") or []
    zones = [z for z in (board.get("zones") or []) if isinstance(z, dict)]
    rows = []
    for net in sorted(hs):
        nts = [t for t in tracks if str(t.get("net") or "") == net]
        layer_changes = 0
        layers_used = sorted({str(t.get("layer") or "") for t in nts if t.get("layer")})
        prev = None
        for t in nts:
            l = str(t.get("layer") or "")
            if prev is not None and l and l != prev:
                layer_changes += 1
            prev = l or prev
        vias = [v for v in (board.get("vias") or []) if isinstance(v, dict) and str(v.get("net") or "") == net]
        ref_layers = sorted({str(l) for z in zones for l in (z.get("layers") or [])})
        facts = {"routed_tracks": len(nts), "layers_used": layers_used, "layer_changes": layer_changes,
                 "vias": len(vias), "copper_layers": len(copper), "zone_layers_present": ref_layers}
        observations = []
        if layer_changes or vias:
            observations.append(f"{max(layer_changes, len(vias))} layer transition(s) require reference-plane continuity review.")
        if len(copper) >= 4 and any(v.get("kind") == "through" or not v.get("layers") for v in vias):
            observations.append("Through via on a 4+ layer board may leave an unused stub; confirm stack-up and back-drill.")
        if not ref_layers:
            observations.append("No filled zones were parsed, so reference-plane coverage cannot be checked.")
        rows.append({"net": net, "geometry_facts": facts, "observations": observations,
                     "state": ESTIMATED if ref_layers else LIMITED})
    return _out(ESTIMATED,
                f"{len(rows)} high-speed net(s) inspected. Facts are geometric; observations are heuristics, not field-solver results.",
                nets=rows,
                assumptions=["Reference-plane splits and detours are not solved here; only layer changes, via count and zone presence are reported.",
                             "No electromagnetic solver was run."])


# ------------------------------------------------------------------ F08 differential pair auditor
def _track_length(tracks: list[dict], net: str) -> float:
    total = 0.0
    for t in tracks:
        if str(t.get("net") or "") != net:
            continue
        pts = t.get("pts") or []
        for a, b in zip(pts, pts[1:]):
            try:
                total += _dist((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
            except (TypeError, ValueError, IndexError):
                continue
    return total


def differential_pair_auditor(job: dict) -> dict:
    """F08: declared differential pair membership, length/skew, vias and width."""
    options = (job or {}).get("options") or {}
    pairs = options.get("diff_pairs")
    if not pairs:
        return _out(NOT_TESTED, "No differential pairs are declared in options.diff_pairs, so the pair audit is NOT_TESTED.",
                    tested=False, pairs=[])
    board = _board(job)
    tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict)]
    if not tracks:
        return _out(BLOCKED, "No routed tracks in the board IR.")
    tol = _num(options.get("diff_pair_skew_tolerance_mm"), 1.0) or 1.0
    normalized: list[tuple[str, str, str]] = []
    if isinstance(pairs, dict):
        for name, v in pairs.items():
            if isinstance(v, (list, tuple)) and len(v) >= 2:
                normalized.append((str(name), str(v[0]), str(v[1])))
    elif isinstance(pairs, list):
        for i, v in enumerate(pairs):
            if isinstance(v, (list, tuple)) and len(v) >= 2:
                normalized.append((f"pair_{i + 1}", str(v[0]), str(v[1])))
            elif isinstance(v, dict):
                normalized.append((str(v.get("name") or f"pair_{i + 1}"), str(v.get("p") or v.get("pos") or ""),
                                   str(v.get("n") or v.get("neg") or "")))
    rows = []
    issues = 0
    for name, p, n in normalized:
        lp, ln = _track_length(tracks, p), _track_length(tracks, n)
        skew = abs(lp - ln)
        p_vias = sum(1 for v in (board.get("vias") or []) if isinstance(v, dict) and str(v.get("net") or "") == p)
        n_vias = sum(1 for v in (board.get("vias") or []) if isinstance(v, dict) and str(v.get("net") or "") == n)
        def widths(net: str) -> list[float]:
            return [w for w in (_num(t.get("width"), None) for t in tracks if str(t.get("net") or "") == net) if w is not None]
        pw, nw = widths(p), widths(n)
        notes = []
        if not lp or not ln:
            notes.append("one or both nets have no routed track segments")
            state = "INCOMPLETE"
        elif skew > tol:
            notes.append(f"length skew {skew:.3f} mm exceeds tolerance {tol:g} mm")
            state = "REVIEW"
        else:
            state = "PASS"
        if pw and nw and abs(sum(pw) / len(pw) - sum(nw) / len(nw)) > 0.02:
            notes.append("average track widths differ by more than 0.02 mm")
            if state == "PASS":
                state = "REVIEW"
        if p_vias != n_vias:
            notes.append(f"via count differs: {p_vias} vs {n_vias}")
        if state == "REVIEW":
            issues += 1
        rows.append({"pair": name, "positive_net": p, "negative_net": n, "positive_length_mm": round(lp, 3),
                     "negative_length_mm": round(ln, 3), "skew_mm": round(skew, 3), "tolerance_mm": tol,
                     "positive_vias": p_vias, "negative_vias": n_vias,
                     "positive_avg_width_mm": round(sum(pw) / len(pw), 4) if pw else None,
                     "negative_avg_width_mm": round(sum(nw) / len(nw), 4) if nw else None,
                     "state": state, "notes": notes})
    if not rows:
        return _out(LIMITED, "options.diff_pairs contained no usable pair entries (expected {name: [P, N]}).", tested=False, pairs=[])
    return _out(ESTIMATED, f"{len(rows)} differential pair(s) audited; {issues} need review.",
                pairs=rows,
                assumptions=["Pair membership comes only from options.diff_pairs.",
                             "Polarity, coupling gap and constraint compliance are not inferred beyond length/skew, vias and average width."])


# ------------------------------------------------------------------ F11 testbench generator
def _extract_passives_from_ir(job: dict) -> list[dict]:
    sch = _schematic(job)
    nets = sch.get("nets") or {}
    pin_net = {}
    for net, pins in nets.items():
        for tag in _pins(pins):
            pin_net[tag] = net
    out = []
    for s in sch.get("symbols") or []:
        if not isinstance(s, dict):
            continue
        ref = str(s.get("ref") or "").upper()
        kind = "R" if re.match(r"^R\d", ref) else "C" if re.match(r"^C\d", ref) else "L" if re.match(r"^L\d", ref) else None
        if not kind:
            continue
        pins = [p for p in (s.get("pins") or []) if isinstance(p, dict)]
        if len(pins) != 2:
            continue
        n1 = pin_net.get(f"{s.get('ref')}.{pins[0].get('number')}")
        n2 = pin_net.get(f"{s.get('ref')}.{pins[1].get('number')}")
        if not n1 or not n2 or n1 == n2:
            continue
        val = _parse_value(s.get("value"), kind)
        if val is None or val <= 0:
            continue
        out.append({"ref": s.get("ref"), "kind": kind, "value": val, "raw": s.get("value"), "n1": n1, "n2": n2})
    return out


def _detect_passive_circuits(passives: list[dict]) -> list[dict]:
    from .checks.analysis import is_ground_net, is_power_net
    by_net: dict[str, list[dict]] = {}
    for p in passives:
        by_net.setdefault(p["n1"], []).append(p)
        by_net.setdefault(p["n2"], []).append(p)

    def other(p: dict, net: str) -> str:
        return p["n2"] if p["n1"] == net else p["n1"]

    circuits = []
    used: set[str] = set()
    for p in passives:
        if p["ref"] in used:
            continue
        for in_net, out_net in ((p["n1"], p["n2"]), (p["n2"], p["n1"])):
            if is_ground_net(in_net) or is_ground_net(out_net):
                continue
            if p["kind"] == "R":
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] not in ("C", "L") or q["ref"] in used:
                        continue
                    if is_ground_net(other(q, out_net)):
                        circuits.append({"type": "rc_lowpass" if q["kind"] == "C" else "rl_lowpass",
                                         "id": f"{p['ref']}_{q['ref']}", "input": in_net, "output": out_net, "R": p, q["kind"]: q})
                        used.update([p["ref"], q["ref"]])
                        break
                if p["ref"] in used:
                    break
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "R" or q["ref"] in used:
                        continue
                    if is_ground_net(other(q, out_net)):
                        circuits.append({"type": "divider", "id": f"{p['ref']}_{q['ref']}", "input": in_net,
                                         "output": out_net, "R1": p, "R2": q})
                        used.update([p["ref"], q["ref"]])
                        break
            elif p["kind"] in ("C", "L") and is_power_net(in_net):
                # RC/RL low-pass written from the capacitor/inductor side
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "R" or q["ref"] in used:
                        continue
                    circuits.append({"type": "rc_lowpass" if p["kind"] == "C" else "rl_lowpass",
                                     "id": f"{q['ref']}_{p['ref']}", "input": out_net, "output": out_net,
                                     "R": q, p["kind"]: p})
                    used.update([p["ref"], q["ref"]])
                    break
            if p["ref"] in used:
                break
    return circuits


def _safe_spice_deck(title: str, lines: list[str]) -> str:
    bad = re.compile(r"^\s*\.(control|endc|include|inc|lib|subckt|ends)\b", re.I)
    clean = [title]
    for ln in lines:
        if "\n" in ln or "\r" in ln or bad.match(ln):
            raise ValueError(f"unsafe SPICE line rejected: {ln!r}")
        clean.append(ln)
    clean.append(".end")
    return "\n".join(clean) + "\n"


def testbench_generator(job: dict) -> dict:
    """F11: generate safe, reviewable passive testbench templates from the schematic."""
    passives = _extract_passives_from_ir(job)
    if not passives:
        return _out(BLOCKED, "No supported passive components (R/C/L with two nets and finite positive values) were found in the schematic IR.",
                    testbenches=[])
    circuits = _detect_passive_circuits(passives)
    if not circuits:
        return _out(BLOCKED, "Passive components were found, but no supported RC/RL/LC or divider topology was detected.",
                    testbenches=[])
    vin = _num(_opt(job, "supply_voltage_v"), 5.0) or 5.0
    out = []
    for c in circuits:
        if c["type"] in ("rc_lowpass", "rl_lowpass"):
            r, x = c["R"], c["C"] if c["type"] == "rc_lowpass" else c["L"]
            rname, xname = _safe_ref(r["ref"]), _safe_ref(x["ref"])
            inp, outp = _safe_ref(c["input"]), _safe_ref(c["output"])
            deck = _safe_spice_deck(f"* PCB Sentinel testbench: {c['type']} {c['id']}", [
                f"V1 in 0 DC {vin:g} AC 1",
                f"R1 in {outp} {r['value']:g}",
                f"{'C1' if c['type'] == 'rc_lowpass' else 'L1'} {outp} 0 {x['value']:g}",
                ".op", ".tran 1m 20m", ".print tran v(in) v(out)",
            ])
            params = {"Vin_v": vin, "R_ohm": r["value"], ("C_F" if c["type"] == "rc_lowpass" else "L_H"): x["value"]}
            if c["type"] == "rc_lowpass":
                params["cutoff_hz"] = round(1.0 / (2 * math.pi * r["value"] * x["value"]), 3)
        else:
            r1, r2 = c["R1"], c["R2"]
            outp = _safe_ref(c["output"])
            vout = vin * r2["value"] / (r1["value"] + r2["value"])
            deck = _safe_spice_deck(f"* PCB Sentinel testbench: divider {c['id']}", [
                f"V1 in 0 DC {vin:g}",
                f"R1 in {outp} {r1['value']:g}",
                f"R2 {outp} 0 {r2['value']:g}",
                ".op", ".print op v(out)",
            ])
            params = {"Vin_v": vin, "R1_ohm": r1["value"], "R2_ohm": r2["value"], "vout_v": round(vout, 6)}
        out.append({"id": c["id"], "type": c["type"], "input_net": c["input"], "output_net": c["output"],
                    "parameters": params, "netlist": deck,
                    "assumptions": ["Ideal passive components; supply voltage is options.supply_voltage_v or 5 V.",
                                    "No uploaded netlist, .include, .lib or .control block is used."]})
    return _out(ESTIMATED, f"{len(out)} safe passive testbench template(s) generated. They are templates, not physical measurements.",
                testbenches=out)


# ------------------------------------------------------------------ F12 Monte Carlo simulation
def _circuit_metric(job: dict, circuit_id: str | None = None) -> tuple[str, dict, Any] | None:
    """Pick one supported passive circuit and return an evaluator description."""
    circuits = _detect_passive_circuits(_extract_passives_from_ir(job))
    if not circuits:
        return None
    c = circuits[0]
    if circuit_id:
        c = next((x for x in circuits if x["id"] == circuit_id), c)
    vin = _num(_opt(job, "supply_voltage_v"), 5.0) or 5.0
    return c["type"], c, vin


def monte_carlo(job: dict, spec: dict | None = None) -> dict:
    """F12: deterministic Monte Carlo only with declared distributions."""
    spec = spec or {}
    dists = spec.get("distributions")
    if not isinstance(dists, dict) or not dists:
        return _out(BLOCKED, "No parameter distributions were supplied (expected distributions: {parameter: {nominal, tolerance, distribution}}).",
                    tested=False)
    samples = int(spec.get("samples", 200) or 200)
    samples = max(1, min(samples, 10000))
    seed = int(_num(spec.get("seed"), 42) or 42)
    picked = _circuit_metric(job)
    if not picked:
        return _out(BLOCKED, "No supported passive circuit (RC/RL/LC or divider) was found in the schematic IR to evaluate.")
    kind, c, vin = picked
    rng = random.Random(seed)
    key_map = {"R": c["R"], "R1": c.get("R1"), "R2": c.get("R2"), "C": c.get("C"), "L": c.get("L"), "vin": None}
    distributions = {}
    for k, d in dists.items():
        if not isinstance(d, dict):
            continue
        nom = _num(d.get("nominal"), None)
        tol = _num(d.get("tolerance"), None)
        if nom is None or tol is None or tol < 0:
            continue
        distributions[k] = {"nominal": nom, "tolerance": tol, "distribution": str(d.get("distribution") or "uniform").lower()}
    if not distributions:
        return _out(BLOCKED, "Distributions need finite nominal and numeric tolerance values.", tested=False)

    def sample(k: str) -> float:
        d = distributions.get(k)
        if not d:
            if k == "vin":
                return vin
            obj = key_map.get(k)
            return float(obj["value"]) if isinstance(obj, dict) else float(obj[k])
        nom, tol, dist = d["nominal"], d["tolerance"], d["distribution"]
        if dist in ("normal", "gaussian"):
            return rng.gauss(nom, tol)
        return rng.uniform(nom - tol, nom + tol)

    values: list[float] = []
    failures = 0
    for _ in range(samples):
        try:
            v = sample("vin")
            if kind in ("rc_lowpass", "rl_lowpass"):
                r = sample("R")
                x = sample("C" if kind == "rc_lowpass" else "L")
                metric = 1.0 / (2 * math.pi * r * x)
            else:
                r1, r2 = sample("R1"), sample("R2")
                metric = v * r2 / (r1 + r2)
            if not math.isfinite(metric):
                failures += 1
                continue
            values.append(metric)
        except (ZeroDivisionError, ValueError, KeyError):
            failures += 1
    if not values:
        return _out(BLOCKED, "All Monte Carlo samples failed to converge (non-finite results).",
                    seed=seed, samples=samples, failures=failures)
    values.sort()
    n = len(values)
    mean = sum(values) / n
    var = sum((x - mean) ** 2 for x in values) / max(1, n - 1)
    pct = lambda p: values[min(n - 1, max(0, int(round(p * (n - 1)))))]
    return _out(ESTIMATED,
                f"{n} of {samples} sample(s) produced finite results for {kind} {c['id']}; {failures} failed.",
                circuit=kind, circuit_id=c["id"], seed=seed, samples=samples, failures=failures,
                model_version="passive_deterministic_v1",
                distributions=distributions,
                results={"mean": round(mean, 6), "stddev": round(math.sqrt(var), 6),
                         "min": round(values[0], 6), "max": round(values[-1], 6),
                         "p05": round(pct(0.05), 6), "p50": round(pct(0.5), 6), "p95": round(pct(0.95), 6)},
                assumptions=["Only the declared distributions are sampled; the random seed is recorded for reproducibility.",
                             "Metric is RC/RL cutoff frequency (Hz) or divider output voltage (V); it is an analytical model, not a circuit solver run.",
                             "Non-finite samples are counted as failures and not hidden."])


# ------------------------------------------------------------------ F13 worst-case analysis
def worst_case_analysis(job: dict, corners: dict | None = None) -> dict:
    """F13: evaluate explicit supply/load/temperature/component corners."""
    corners = corners or {}
    supply = corners.get("supply") if isinstance(corners.get("supply"), dict) else None
    comps = corners.get("components") if isinstance(corners.get("components"), dict) else None
    temp = corners.get("temperature_c")
    if not supply and not comps:
        return _out(BLOCKED, "No declared corners were supplied (expected supply, components and/or temperature_c).", tested=False)
    picked = _circuit_metric(job)
    if not picked:
        return _out(BLOCKED, "No supported passive circuit was found in the schematic IR.")
    kind, c, vin0 = picked
    v_lo = _num((supply or {}).get("min"), vin0) or vin0
    v_hi = _num((supply or {}).get("max"), vin0) or vin0
    r1_nom = float((c.get("R1") or c.get("R") or {}).get("value"))
    r2_obj = c.get("R2")
    x_obj = c.get("C") or c.get("L")
    r_tol = _num((comps or {}).get("R_tolerance", (comps or {}).get("R", {}).get("tolerance") if isinstance((comps or {}).get("R"), dict) else None), 0.0) or 0.0
    x_tol = _num((comps or {}).get("C_tolerance", (comps or {}).get("L_tolerance", 0.0)), 0.0) or 0.0

    def evaluate(v: float, r1: float, r2: float, x: float) -> float:
        if kind in ("rc_lowpass", "rl_lowpass"):
            return 1.0 / (2 * math.pi * r1 * x)
        return v * r2 / (r1 + r2)

    r_lo, r_hi = r1_nom * (1 - r_tol), r1_nom * (1 + r_tol)
    out_rows = []
    if kind in ("rc_lowpass", "rl_lowpass"):
        x_nom = float(x_obj["value"])
        for label, r, x in (("fast", r_lo, x_nom * (1 - x_tol)), ("slow", r_hi, x_nom * (1 + x_tol))):
            out_rows.append({"corner": label, "R_ohm": round(r, 4), "X": round(x, 8),
                             "metric_hz": round(evaluate(v_hi, r, 0, x), 6)})
    else:
        r2_nom = float(r2_obj["value"])
        r2_lo, r2_hi = r2_nom * (1 - r_tol), r2_nom * (1 + r_tol)
        for label, v, r1, r2 in (("low_output", v_lo, r_hi, r2_lo), ("high_output", v_hi, r_lo, r2_hi)):
            out_rows.append({"corner": label, "Vin_v": v, "R1_ohm": round(r1, 4), "R2_ohm": round(r2, 4),
                             "metric_v": round(evaluate(v, r1, r2, 0), 6)})
    return _out(ESTIMATED, f"{len(out_rows)} worst-case corner(s) evaluated for {kind} {c['id']}.",
                circuit=kind, circuit_id=c["id"], corners=out_rows, temperature_c=_num(temp, None),
                assumptions=["Corner evaluation uses the analytical RC/RL/divider formula only.",
                             "Temperature is recorded but only affects the estimate if a temperature coefficient is supplied elsewhere.",
                             "Load current, regulator tolerance and model corners are not included unless supplied."])


# ------------------------------------------------------------------ F14 power-on sequence simulator
def power_on_sequence(job: dict, sequence: list | None = None) -> dict:
    """F14: check a user-declared rail ramp/sequence analytically."""
    if not sequence:
        return _out(BLOCKED, "No power rail sequence was supplied (expected [{rail, voltage_v, delay_ms, ramp_ms}]).", tested=False)
    sch_nets = set((_schematic(job).get("nets") or {}).keys())
    steps = []
    t = 0.0
    issues = []
    for i, s in enumerate(sequence):
        if not isinstance(s, dict):
            issues.append(f"entry {i} is not an object")
            continue
        rail = str(s.get("rail") or s.get("net") or "")
        v = _num(s.get("voltage_v", s.get("voltage")), None)
        delay = _num(s.get("delay_ms", 0), 0.0) or 0.0
        ramp = _num(s.get("ramp_ms", 0), 0.0) or 0.0
        if not rail or v is None or delay < 0 or ramp < 0:
            issues.append(f"entry {i} needs rail, voltage_v >= 0, delay_ms >= 0 and ramp_ms >= 0")
            continue
        start = t + delay
        end = start + ramp
        steps.append({"rail": rail, "voltage_v": v, "start_ms": round(start, 3), "ramp_ms": ramp,
                      "end_ms": round(end, 3), "net_found_in_schematic": rail in sch_nets})
        t = max(t, end)
    if not steps:
        return _out(BLOCKED, "Sequence entries were invalid: " + "; ".join(issues), tested=False)
    missing = [s["rail"] for s in steps if not s["net_found_in_schematic"]]
    if missing:
        issues.append("declared rail(s) not found in schematic nets: " + ", ".join(missing))
    return _out(ESTIMATED, f"{len(steps)} rail step(s) ordered. Analytical timing only; no circuit simulation was run.",
                steps=steps, total_duration_ms=round(t, 3), issues=issues,
                assumptions=["Ramp shape is linear between start_ms and end_ms; actual regulator startup is not modelled.",
                             "Timing/load assumptions must be supplied by the user; this is not a sign-off."])


# ------------------------------------------------------------------ F15 thermal stress explorer
def thermal_stress(job: dict, inputs: dict | None = None) -> dict:
    """F15: validated estimates only when power, thermal resistance and ambient are supplied."""
    inputs = inputs or {}
    parts = inputs.get("components") if isinstance(inputs.get("components"), list) else None
    if not parts:
        one = inputs.get("component") if isinstance(inputs.get("component"), dict) else None
        parts = [one] if one else []
    if not parts:
        return _out(BLOCKED, "No thermal inputs were supplied (expected components: [{ref, power_w, theta_ja_c_per_w, ambient_c, max_junction_c}]).",
                    tested=False, components=[])
    rows = []
    warnings = 0
    for p in parts:
        if not isinstance(p, dict):
            continue
        ref = str(p.get("ref") or "")
        power = _num(p.get("power_w"), None)
        theta = _num(p.get("theta_ja_c_per_w", p.get("theta_ja")), None)
        ambient = _num(p.get("ambient_c"), None)
        if power is None or theta is None or ambient is None:
            rows.append({"ref": ref, "state": NOT_TESTED,
                         "reason": "power_w, theta_ja_c_per_w and ambient_c are required for a thermal estimate."})
            continue
        tj = ambient + power * theta
        max_j = _num(p.get("max_junction_c"), None)
        margin = round(max_j - tj, 3) if max_j is not None else None
        state = "OVER_LIMIT" if (margin is not None and margin < 0) else "OK"
        if state == "OVER_LIMIT":
            warnings += 1
        rows.append({"ref": ref, "power_w": power, "theta_ja_c_per_w": theta, "ambient_c": ambient,
                     "estimated_junction_c": round(tj, 3), "max_junction_c": max_j, "margin_c": margin,
                     "state": state})
    if not rows:
        return _out(BLOCKED, "Thermal inputs contained no component entries.", tested=False, components=[])
    state = ESTIMATED if warnings == 0 else "REVIEW"
    return {"state": state, "message": f"{len(rows)} component(s) estimated; {warnings} over limit.",
            "evidence_type": "analytically_estimated", "components": rows,
            "assumptions": ["Tj = ambient + power * theta_ja only. Airflow, board coupling, transient pulses and enclosure effects are not modelled.",
                            "This is an estimate, never thermal certification. Missing inputs are NOT_TESTED."],
            "limitations": ["Thermal certification requires physical measurement or validated simulation."]}


# ------------------------------------------------------------------ F24 footprint-to-datasheet comparison
def footprint_datasheet_compare(job: dict, datasheet: dict | None = None) -> dict:
    """F24: compare supplied datasheet dimensions/pin count with parsed footprint pads."""
    if not datasheet:
        return _out(BLOCKED, "No datasheet data was supplied (expected {ref: {pin_count, pitch_mm, body_mm, pad_mm}}).", tested=False)
    board = _board(job)
    pads = [p for p in (board.get("pads") or []) if isinstance(p, dict)]
    if not pads:
        return _out(BLOCKED, "No board pads in the parsed IR, so footprints cannot be compared.")
    rows = []
    by_ref = {str(r): d for r, d in datasheet.items() if isinstance(d, dict)}
    for ref, ds in sorted(by_ref.items()):
        ref_pads = [p for p in pads if str(p.get("ref")) == ref]
        diffs = []
        if not ref_pads:
            rows.append({"ref": ref, "state": "FOOTPRINT_NOT_FOUND", "differences": ["no pads for this reference on the board"]})
            continue
        pins = {str(p.get("number")) for p in ref_pads}
        expected_pins = ds.get("pin_count")
        if expected_pins is not None and int(expected_pins) != len(pins):
            diffs.append({"field": "pin_count", "datasheet": expected_pins, "board_pads": len(pins)})
        pitch = _num(ds.get("pitch_mm"), None)
        if pitch is not None:
            xs = sorted({round(_num(p.get("x"), 0.0) or 0.0, 3) for p in ref_pads})
            ys = sorted({round(_num(p.get("y"), 0.0) or 0.0, 3) for p in ref_pads})
            measured = None
            if len(xs) >= 2:
                measured = min(xs[i + 1] - xs[i] for i in range(len(xs) - 1) if xs[i + 1] - xs[i] > 0.01) if len(xs) >= 2 else None
            if measured is None and len(ys) >= 2:
                measured = min(ys[i + 1] - ys[i] for i in range(len(ys) - 1) if ys[i + 1] - ys[i] > 0.01) if len(ys) >= 2 else None
            if measured is not None and abs(measured - pitch) > max(0.05, pitch * 0.05):
                diffs.append({"field": "pitch_mm", "datasheet": pitch, "estimated_from_pads": round(measured, 4)})
        rows.append({"ref": ref, "state": "REVIEW" if diffs else "MATCHED_SUPPLIED_FIELDS", "differences": diffs,
                     "board_pad_count": len(pins), "datasheet": ds})
    if not rows:
        return _out(BLOCKED, "Datasheet data had no usable reference entries.", tested=False)
    return _out(ESTIMATED, f"{len(rows)} footprint(s) compared with supplied datasheet data.",
                footprints=rows,
                assumptions=["Comparison covers only supplied fields (pin_count, pitch_mm).",
                             "Pitch is estimated from min distinct pad coordinate spacing; silkscreen, body size, pad sizes and pin-1 orientation are not compared here.",
                             "A match is not proof; verify pinout and orientation against the datasheet drawing."])


# ------------------------------------------------------------------ F25 component derating dashboard
def derating_dashboard(job: dict, stress: list | dict | None = None) -> dict:
    """F25: compare declared operating stress with supplied ratings; keep revision/page evidence."""
    rows_in = stress if isinstance(stress, list) else (stress.get("components") if isinstance(stress, dict) else None)
    if not rows_in:
        return _out(BLOCKED, "No operating-stress rows were supplied (expected [{ref, parameter, stress, rated, absolute_max, unit, datasheet_revision, page}]).",
                    tested=False, rows=[])
    out = []
    warnings = 0
    for r in rows_in:
        if not isinstance(r, dict):
            continue
        stress_v = _num(r.get("stress"), None)
        rated = _num(r.get("rated"), None)
        abs_max = _num(r.get("absolute_max"), None)
        if stress_v is None or rated is None or rated == 0:
            out.append({"ref": r.get("ref"), "parameter": r.get("parameter"), "state": NOT_TESTED,
                        "reason": "stress and non-zero rated values are required."})
            continue
        ratio = stress_v / rated
        state = "FAIL" if ratio > 1.0 else ("WARNING" if ratio > 0.8 else "OK")
        if abs_max is not None and stress_v > abs_max:
            state = "FAIL"
        if state != "OK":
            warnings += 1
        out.append({"ref": r.get("ref"), "parameter": r.get("parameter"), "stress": stress_v, "rated": rated,
                    "absolute_max": abs_max, "unit": r.get("unit", ""), "ratio_to_rated": round(ratio, 4),
                    "state": state, "datasheet_revision": r.get("datasheet_revision", ""), "page": r.get("page", "")})
    if not out:
        return _out(BLOCKED, "Stress rows contained no usable entries.", tested=False, rows=[])
    return _out(ESTIMATED, f"{len(out)} stress row(s) checked against supplied ratings; {warnings} need review.",
                rows=out,
                assumptions=["Only user-supplied stress, rated and absolute-maximum values are compared.",
                             "Ratings must cite a datasheet revision and page; missing citations remain empty and are not invented."])


# ------------------------------------------------------------------ F28 automatic root-cause analysis (suggestions only)
def root_cause_analysis(job: dict) -> dict:
    """F28: cluster findings and suggest possible causes with supporting evidence. Never confirmed."""
    fnds = _findings(job)
    issues = [f for f in fnds if f.get("state") in ("FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE", "UNSUPPORTED")]
    if not issues:
        return {"state": "NO_FINDINGS", "message": "No FAIL/WARNING/BLOCKED/INCONCLUSIVE findings to cluster.",
                "clusters": [], "advisory_only": True,
                "note": "Root-cause suggestions are advisory and never replace evidence."}
    clusters: dict[str, list[dict]] = {}
    for f in issues:
        refs = f.get("refs") or {}
        ref = str(refs.get("ref") or refs.get("net") or f.get("category") or f.get("check_id") or "general")
        key = f"{f.get('category') or f.get('check_id') or 'general'}::{ref}"
        clusters.setdefault(key, []).append(f)
    rows = []
    for key, fs in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        titles = [str(f.get("title") or "") for f in fs]
        text = " ".join(titles).lower()
        causes = []
        if any(w in text for w in ("unconnected", "unrout", "open connection", "orphan", "dangling")):
            causes.append("Possible routing or connectivity gap; check track endpoints and pad net assignment.")
        if any(w in text for w in ("clearance", "short", "bridge", "overlap")):
            causes.append("Possible spacing or overlap conflict; verify copper geometry and pad mask definitions.")
        if any(w in text for w in ("mismatch", "parity", "stale", "differ", "missing")) and "gerber" in text:
            causes.append("Possible stale or inconsistent manufacturing export; regenerate exports from the native design.")
        if any(w in text for w in ("blocked", "not run", "tool")):
            causes.append("Upstream tool or input may be missing; review the blocked check message before diagnosis.")
        if not causes:
            causes.append("Review the check evidence and affected references; no specific pattern matched a known heuristic.")
        rows.append({"cluster": key, "finding_ids": [f.get("id") for f in fs], "titles": titles[:20],
                     "count": len(fs), "possible_causes": causes,
                     "supporting_evidence": [str(f.get("evidence") or f.get("source_file") or "") for f in fs][:10],
                     "state": "SUGGESTION_ONLY",
                     "note": "Possible cause, not confirmed. Verify with evidence or a native tool."})
    return {"state": "SUGGESTION_ONLY", "message": f"{len(issues)} finding(s) clustered into {len(rows)} suggestion cluster(s).",
            "clusters": rows[:50], "advisory_only": True,
            "note": "Root-cause suggestions are deterministic heuristics with supporting finding ids. They are never confirmed causes."}


# ------------------------------------------------------------------ F33 I2C/SPI/UART protocol auditor
def protocol_audit(job: dict, inputs: dict | None = None) -> dict:
    """F33: static bus topology checks from schematic nets and symbols; runtime is not tested."""
    inputs = inputs or {}
    sch = _schematic(job)
    nets = sch.get("nets") or {}
    if not nets:
        return _out(BLOCKED, "No schematic net list in the IR, so protocol topology cannot be audited.")
    symbols = {s.get("ref"): s for s in (sch.get("symbols") or []) if isinstance(s, dict)}
    nets_upper = {str(n).upper(): str(n) for n in nets}

    def find(*parts: str) -> list[str]:
        return [orig for up, orig in nets_upper.items() if any(p in up for p in parts)]

    def resistors_on(net: str) -> list[str]:
        out = []
        for tag in _pins(nets.get(net)):
            ref = str(tag).rpartition(".")[0]
            sym = symbols.get(ref) or {}
            if re.match(r"^R\d", str(ref).upper()) or "res" in str(sym.get("lib_id") or "").lower():
                out.append(ref)
        return sorted(set(out))

    findings = []
    buses = {}
    sda, scl = find("SDA"), find("SCL")
    if sda or scl:
        buses["I2C"] = {"sda": sda, "scl": scl}
        for n in sda + scl:
            if not resistors_on(n):
                findings.append({"protocol": "I2C", "kind": "missing_pullup", "net": n,
                                 "detail": f"No resistor symbol is connected to {n} in the parsed schematic; an external or off-sheet pull-up may exist.",
                                 "severity": "WARNING"})
        if not (sda and scl):
            findings.append({"protocol": "I2C", "kind": "incomplete_bus", "detail": "Only one of SDA/SCL was found in the schematic nets.",
                             "severity": "WARNING"})
    spi_nets = find("SCK", "SCLK", "MOSI", "MISO", "NSS", "CS", "_SS")
    if spi_nets:
        buses["SPI"] = {"nets": spi_nets}
        for n in spi_nets:
            if "CS" in n.upper() or "SS" in n.upper() or "NSS" in n.upper():
                members = _pins(nets.get(n))
                if len(members) < 2:
                    findings.append({"protocol": "SPI", "kind": "unused_chip_select", "net": n,
                                     "detail": f"SPI chip-select net {n} connects to fewer than 2 pins.", "severity": "INFO"})
    tx, rx = find("TX", "TXD", "UART_TX"), find("RX", "RXD", "UART_RX")
    if tx or rx:
        buses["UART"] = {"tx": tx, "rx": rx}
        for a in tx:
            if any(b.split("_")[-1] != a.split("_")[-1] for b in rx):
                pass
        if not (tx and rx):
            findings.append({"protocol": "UART", "kind": "incomplete_bus", "detail": "Only one of TX/RX was found in the schematic nets.",
                             "severity": "WARNING"})
    voltage_map = inputs.get("voltage_domains") if isinstance(inputs.get("voltage_domains"), dict) else {}
    for net, v in voltage_map.items():
        if str(net) in nets and _num(v) is None:
            findings.append({"protocol": "generic", "kind": "invalid_voltage", "net": net,
                             "detail": f"Declared voltage domain value {v!r} is not numeric.", "severity": "WARNING"})
    if not buses:
        return _out(NOT_APPLICABLE, "No I2C, SPI or UART nets were found by name in the schematic IR.",
                    buses={}, findings=[], tested=False,
                    assumptions=["Only static topology is checked; no firmware or electrical runtime test is run."])
    state = "REVIEW" if findings else ESTIMATED
    return _out(state, f"{len(buses)} protocol bus group(s) inspected statically; {len(findings)} review item(s). Runtime is NOT_TESTED.",
                buses=buses, findings=findings, voltage_domains=voltage_map, runtime_tested=False,
                assumptions=["Bus detection uses schematic net names only; custom names are not detected.",
                             "Checks are static topology (net presence, pull-up symbol presence, chip-select fanout), not bus timing or signal-integrity tests.",
                             "Voltage-domain compatibility is only evaluated from supplied voltage_domains."])


# ------------------------------------------------------------------ F34 boot and reset analyzer
def boot_reset_analysis(job: dict, mcu_data: dict | None = None) -> dict:
    """F34: inspect reset/boot nets; compare with authoritative MCU data only when supplied."""
    sch = _schematic(job)
    nets = sch.get("nets") or {}
    if not nets:
        return _out(BLOCKED, "No schematic net list in the IR.")
    symbols = {s.get("ref"): s for s in (sch.get("symbols") or []) if isinstance(s, dict)}
    targets = [str(n) for n in nets if re.search(r"(RESET|NRST|RST|BOOT0|BOOT1|BOOT)", str(n), re.I)]
    if not targets:
        return _out(NOT_APPLICABLE, "No reset/boot net names were found in the schematic IR.", nets=[], findings=[], tested=False,
                    assumptions=["Detection uses net names only; custom net names are not detected."])
    rows = []
    findings = []
    required = (mcu_data or {}).get("requirements") if isinstance(mcu_data, dict) else None
    for n in sorted(targets):
        members = _pins(nets.get(n))
        parts = []
        for tag in members:
            ref = str(tag).rpartition(".")[0]
            sym = symbols.get(ref) or {}
            val = str(sym.get("value") or "")
            if re.match(r"^R\d", ref.upper()):
                parts.append({"kind": "resistor", "ref": ref, "value": val})
            elif re.match(r"^C\d", ref.upper()):
                parts.append({"kind": "capacitor", "ref": ref, "value": val})
            elif ref:
                parts.append({"kind": "other", "ref": ref, "value": val})
        has_pull = any(p["kind"] == "resistor" for p in parts)
        has_cap = any(p["kind"] == "capacitor" for p in parts)
        rows.append({"net": n, "pin_count": len(members), "parts": parts[:20], "has_resistor": has_pull, "has_capacitor": has_cap})
        if len(members) < 2:
            findings.append({"net": n, "kind": "single_pin_net", "detail": f"{n} connects to fewer than 2 pins; check the reset/boot circuit.",
                             "severity": "WARNING"})
        if required and isinstance(required, dict) and n in required:
            req = required[n]
            if require_pull := req.get("requires_pull"):
                if not has_pull:
                    findings.append({"net": n, "kind": "missing_pull", "detail": f"MCU data requires a pull network on {n}.", "severity": "ERROR"})
            if req.get("requires_capacitor") and not has_cap:
                findings.append({"net": n, "kind": "missing_capacitor", "detail": f"MCU data requires a capacitor on {n}.", "severity": "WARNING"})
    state = "REVIEW" if any(f["severity"] == "ERROR" for f in findings) else ESTIMATED
    return _out(state, f"{len(rows)} reset/boot net(s) inspected; {len(findings)} review item(s).",
                nets=rows, findings=findings, mcu_data_supplied=bool(mcu_data),
                assumptions=["Inspections are static from schematic nets and symbol values.",
                             "Boot strap polarity, reset timing and MCU requirements are checked only when authoritative mcu_data is supplied.",
                             "Static inspection cannot confirm startup behaviour."])


# ------------------------------------------------------------------ F44 power distribution heatmap
def power_heatmap(job: dict, cell_mm: float = 2.0) -> dict:
    """F44: geometry-based power density map; qualitative unless declared currents exist."""
    board = _board(job)
    if not board:
        return _out(BLOCKED, "No board IR, so no power heatmap can be built.")
    bbox = board.get("outline_bbox")
    if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4):
        return _out(BLOCKED, "Board outline bounding box is missing, so no grid can be placed.")
    try:
        x0, y0, x1, y1 = [float(v) for v in bbox]
    except (TypeError, ValueError):
        return _out(BLOCKED, "Board outline bounding box is invalid.")
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return _out(BLOCKED, "Board outline has zero size.")
    cell = max(0.5, min(float(cell_mm or 2.0), max(w, h) / 2))
    cols, rows_n = max(1, int(math.ceil(w / cell))), max(1, int(math.ceil(h / cell)))
    if cols * rows_n > 20000:
        return _out(BLOCKED, f"Grid {cols}x{rows_n} is too large; increase cell_mm.")
    currents = {str(k): float(v) for k, v in (_opt(job, "net_currents") or {}).items() if _num(v) is not None}
    cls = net_classification(job)
    cats = {r["net"]: r["categories"] for r in (cls.get("nets") or [])}
    power_nets = {n for n, cs in cats.items() if "power" in cs or "ground" in cs}
    declared = bool(currents)
    grid = [[0.0] * cols for _ in range(rows_n)]
    layer_tracks = [t for t in (board.get("tracks") or []) if isinstance(t, dict)]
    if not layer_tracks:
        return _out(BLOCKED, "No routed tracks in the board IR, so power density cannot be computed.")
    for t in layer_tracks:
        net = str(t.get("net") or "")
        if declared:
            if net not in currents:
                continue
            weight = abs(currents[net])
        else:
            if net not in power_nets:
                continue
            weight = 1.0
        width = _num(t.get("width"), 0.25) or 0.25
        pts = t.get("pts") or []
        for a, b in zip(pts, pts[1:]):
            try:
                ax, ay, bx, by = float(a[0]) - x0, float(a[1]) - y0, float(b[0]) - x0, float(b[1]) - y0
            except (TypeError, ValueError, IndexError):
                continue
            steps = max(1, int(math.hypot(bx - ax, by - ay) / max(cell / 4.0, 0.05)))
            for i in range(steps + 1):
                f = i / steps
                px, py = ax + (bx - ax) * f, ay + (by - ay) * f
                c = int(px // cell)
                r = int(py // cell)
                if 0 <= c < cols and 0 <= r < rows_n:
                    # proxy density: declared current (A) or qualitative unit weight, scaled by track width
                    grid[r][c] += weight * max(width, 0.05) / cell
    max_v = max((max(row) for row in grid), default=0.0)
    if max_v <= 0:
        return _out(BLOCKED, "No power/ground tracks with declared current or power classification were found in the grid.",
                    tested=False)
    hotspots = []
    for r in range(rows_n):
        for c in range(cols):
            v = grid[r][c]
            if v > 0:
                hotspots.append({"x_mm": round(x0 + (c + 0.5) * cell, 3), "y_mm": round(y0 + (r + 0.5) * cell, 3),
                                 "value": round(v, 4)})
    hotspots.sort(key=lambda h: -h["value"])
    method = "declared_current_weighted" if declared else "qualitative_power_net_density"
    return _out(ESTIMATED if declared else LIMITED,
                f"{cols}x{rows_n} grid from routed copper" + (" weighted by declared net currents." if declared else " weighted qualitatively by power/ground classification (no net_currents declared)."),
                grid={"cols": cols, "rows": rows_n, "cell_mm": round(cell, 3), "origin": [x0, y0],
                      "width_mm": round(w, 3), "height_mm": round(h, 3), "values": [[round(v, 4) for v in row] for row in grid]},
                max_density=round(max_v, 4), hotspots=hotspots[:20], method=method,
                declared_currents=currents, power_nets=sorted(power_nets),
                assumptions=["Density is a copper/current proxy per grid cell, not a temperature or IR-drop field-solver result.",
                             "When no net_currents are supplied the map is qualitative (LIMITED) and weights every power/ground track equally.",
                             "A declared-current map still uses uniform copper thickness unless declared elsewhere."])


# ------------------------------------------------------------------ F47 automated regression verification
def regression_verification(job: dict, baseline: dict | None = None, fixtures: list | None = None) -> dict:
    """F47: compare a run against a baseline and optional known-good/known-bad fixtures."""
    if not baseline:
        return _out(BLOCKED, "No baseline run was supplied, so regression verification is NOT_TESTED.", tested=False)
    cmp = compare_mod.compare_runs(baseline, job)
    fixture_rows = []
    for fx in fixtures or []:
        if not isinstance(fx, dict):
            continue
        name = str(fx.get("name") or "fixture")
        expect_gate = fx.get("expect_gate")
        expect_regression = fx.get("expect_regression")
        actual_gate = job.get("gate", "")
        actual_reg = cmp.get("regression")
        ok = True
        reasons = []
        if expect_gate is not None and str(expect_gate) != str(actual_gate):
            ok = False
            reasons.append(f"expected gate {expect_gate}, got {actual_gate}")
        if expect_regression is not None and bool(expect_regression) != bool(actual_reg):
            ok = False
            reasons.append(f"expected regression={expect_regression}, got {actual_reg}")
        fixture_rows.append({"name": name, "ok": ok, "reasons": reasons, "expected": fx,
                             "actual_gate": actual_gate, "actual_regression": actual_reg})
    fixture_fail = any(not f["ok"] for f in fixture_rows)
    state = "REGRESSION_FOUND" if (cmp.get("regression") or fixture_fail) else "NO_REGRESSION"
    return {"state": state,
            "message": f"Baseline comparison: {cmp['summary']['new']} new, {cmp['summary']['worsened']} worsened, "
                       f"{cmp['summary']['resolved']} resolved. Fixtures are never edited by this check.",
            "evidence_type": "analytically_estimated",
            "regression": bool(cmp.get("regression") or fixture_fail),
            "baseline_comparison": cmp, "fixture_checks": fixture_rows,
            "assumptions": ["Comparison matches findings by check id + title (numbers removed) + identifying refs, not by random finding id.",
                            "A changed design with identical findings is not detected as a regression by this comparison.",
                            "Fixtures are read-only expectations supplied by the user."]}
