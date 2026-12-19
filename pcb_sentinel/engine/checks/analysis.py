"""Power integrity heuristics and high-speed checks."""
from __future__ import annotations

import math
import re

from ...ir import (
    PASS, WARNING, NOT_APPLICABLE, INFO, ANALYTICALLY_ESTIMATED,
)
from ...models import Finding
from .base import Check, aggregate_state, finding, register

_POWER_RE = re.compile(r"^(gnd|agnd|dgnd|pgnd|vss|vee|vcc|vdd|vbat|vin|vbus|v\+|\+\d|\d+v\d|\d+v\d+|3v3|5v|1v8|2v5|12v|24v|pwr)", re.I)
_GROUND_RE = re.compile(r"^(gnd|agnd|dgnd|pgnd|vss|vee|0v|earth)$", re.I)


def is_power_net(name: str) -> bool:
    return bool(name) and bool(_POWER_RE.match(name.strip()))


def is_ground_net(name: str) -> bool:
    return bool(name) and bool(_GROUND_RE.match(name.strip()))


@register
class PowerIntegrityCheck(Check):
    id = "power_integrity"
    name = "Power integrity heuristics (decoupling, voltage drop)"
    category = "power"
    evidence_type = ANALYTICALLY_ESTIMATED

    def plan_units(self, ctx):
        return max(1, len(ctx.board.footprints)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        findings: list[Finding] = []
        radius = float(ctx.options.get("decoupling_radius_mm", 10.0))
        caps = []
        for fp in b.footprints:
            if fp.ref.upper().startswith("C"):
                nets = {p.net_name for p in fp.pads if p.net_name}
                caps.append((fp, nets))
        ics = [f for f in b.footprints if f.ref.upper().startswith(("U", "IC")) or len(f.pads) >= 5]
        ics = [f for f in ics if not f.ref.upper().startswith("J")]
        power_pins = 0
        decoupled = 0
        missing = 0
        for fp in ics:
            for p in fp.pads:
                if not is_power_net(p.net_name) or is_ground_net(p.net_name):
                    continue
                power_pins += 1
                ok = False
                for cfp, cnets in caps:
                    if p.net_name not in cnets:
                        continue
                    if not any(is_ground_net(n) for n in cnets):
                        continue
                    if math.hypot(cfp.x - p.x, cfp.y - p.y) <= radius:
                        ok = True
                        break
                if ok:
                    decoupled += 1
                else:
                    missing += 1
                    findings.append(finding(
                        self.id, f"No decoupling capacitor near {fp.ref} pin {p.number} ({p.net_name})",
                        state=WARNING, severity=WARNING, category="power",
                        explanation=f"No capacitor between {p.net_name} and ground is within {radius:g} mm of {fp.ref}.{p.number} at ({p.x:.1f}, {p.y:.1f}).",
                        why_it_matters="A distant decoupling capacitor is less effective and can cause supply noise or instability.",
                        refs={"ref": fp.ref, "pin": p.number, "net": p.net_name, "x": p.x, "y": p.y},
                        evidence="distance from IC power pad to nearest capacitor connecting the same rail to ground",
                        suggested_fix="Place a decoupling capacitor close to the power pin.", repair_tier="B",
                        confidence="medium", artifact="pcb", source_file=b.file, source_line=p.line))
        # voltage drop estimates only when current data is supplied
        currents = ctx.options.get("net_currents") or {}
        t_mm = float(ctx.options.get("copper_thickness_mm", 0.035))
        rho = 1.72e-8
        vd_estimates = 0
        if not currents:
            findings.append(finding(
                self.id, "Voltage-drop estimate skipped: no current data supplied", state=NOT_APPLICABLE,
                severity=INFO, category="power",
                explanation="No per-net current values were provided in the run options (net_currents).",
                why_it_matters="Voltage drop cannot be estimated without load current and copper thickness assumptions.",
                evidence="options.net_currents is empty", confidence="high"))
        else:
            for net, cur in currents.items():
                try:
                    cur = float(cur)
                except (TypeError, ValueError):
                    continue
                tracks = [t for t in b.tracks if t.net_name == net]
                if not tracks or cur <= 0:
                    continue
                length_m = sum(t.length() for t in tracks) / 1000.0
                width_m = sum(t.width for t in tracks) / len(tracks) / 1000.0
                if width_m <= 0:
                    continue
                r = rho * length_m / (width_m * (t_mm / 1000.0))
                vd = cur * r
                vd_estimates += 1
                limit = float(ctx.options.get("max_voltage_drop_v", 0.25))
                state = WARNING if vd > limit else PASS
                findings.append(finding(
                    self.id, f"Estimated voltage drop on {net}: {vd * 1000:.1f} mV at {cur:g} A",
                    state=state, severity=WARNING if state == WARNING else INFO, category="power",
                    explanation=f"Total track length {length_m * 1000:.1f} mm, average width {width_m * 1000:.2f} mm, copper thickness {t_mm} mm, current {cur:g} A gives R ≈ {r:.4f} Ω and ΔV ≈ {vd:.4f} V.",
                    why_it_matters="High voltage drop can make the rail fall below the load's minimum voltage.",
                    refs={"net": net}, observed=round(vd, 4), expected=limit, unit="V",
                    evidence="1D resistance estimate rho*L/(w*t) with uniform current; ignores vias, planes and temperature",
                    suggested_fix="Widen the track, add copper pour or reduce current.", repair_tier="B",
                    confidence="low"))
        state = aggregate_state(findings, PASS)
        metrics = {"ics": len(ics), "power_pins": power_pins, "decoupled_pins": decoupled,
                   "missing_decoupling": missing, "voltage_drop_estimates": vd_estimates,
                   "decoupling_radius_mm": radius}
        msg = f"{decoupled}/{power_pins} IC power pins have a nearby decoupling capacitor"
        if not currents:
            msg += "; voltage-drop estimate skipped (no current data)"
        return self.result(state, findings, msg, metrics, units=max(1, len(b.footprints)), artifacts=["pcb"])


def _microstrip_z0(w_mm: float, h_mm: float, t_mm: float, er: float) -> float:
    return 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h_mm / (0.8 * w_mm + t_mm))


def _stripline_z0(w_mm: float, h_mm: float, t_mm: float, er: float) -> float:
    return 60.0 / math.sqrt(er) * math.log(1.9 * (2 * h_mm + t_mm) / (0.8 * w_mm + t_mm))


@register
class HighSpeedCheck(Check):
    id = "highspeed"
    name = "High-speed checks (differential pairs, skew, impedance, return path)"
    category = "highspeed"
    evidence_type = ANALYTICALLY_ESTIMATED

    def plan_units(self, ctx):
        return max(1, len(ctx.board.tracks)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        findings: list[Finding] = []
        tracks_by_net: dict[str, list] = {}
        for t in b.tracks:
            if t.net_name:
                tracks_by_net.setdefault(t.net_name, []).append(t)
        # differential pairs
        pairs = []
        explicit = ctx.options.get("diff_pairs")
        if isinstance(explicit, list):
            for item in explicit:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    pairs.append((str(item[0]), str(item[1])))
        else:
            names = set(tracks_by_net)
            for n in sorted(names):
                m = re.match(r"^(.*?)(?:_P|_N|\+|-)$", n)
                if not m:
                    continue
                base = m.group(1)
                for suffix in ("_P", "_N", "+", "-"):
                    pass
                other = None
                if n.endswith("_P"):
                    other = base + "_N"
                elif n.endswith("_N"):
                    other = base + "_P"
                elif n.endswith("+"):
                    other = base + "-"
                elif n.endswith("-"):
                    other = base + "+"
                if other and other in names and n < other:
                    pairs.append((n, other))
        skew_tol = float(ctx.options.get("diff_pair_skew_tolerance_mm", 1.0))
        skew_violations = 0
        for pn, nn in pairs:
            lp = sum(t.length() for t in tracks_by_net.get(pn, []))
            ln = sum(t.length() for t in tracks_by_net.get(nn, []))
            if lp <= 0 or ln <= 0:
                continue
            skew = abs(lp - ln)
            state = WARNING if skew > skew_tol else PASS
            if state == WARNING:
                skew_violations += 1
            findings.append(finding(
                self.id, f"Differential pair {pn}/{nn} length skew {skew:.2f} mm",
                state=state, severity=WARNING if state == WARNING else INFO, category="highspeed",
                explanation=f"{pn} length {lp:.2f} mm, {nn} length {ln:.2f} mm, skew {skew:.2f} mm (tolerance {skew_tol:g} mm).",
                why_it_matters="Length skew converts differential signals into common-mode noise and can cause timing errors.",
                refs={"nets": [pn, nn], "lengths_mm": [round(lp, 2), round(ln, 2)]},
                observed=round(skew, 3), expected=skew_tol, unit="mm",
                evidence="sum of track lengths per net (vias and pad lengths not included)",
                suggested_fix="Add length tuning to the shorter net.", repair_tier="B", confidence="medium"))
        # impedance estimate only with stack-up data
        stack = ctx.options.get("stackup")
        impedance_estimates = 0
        if not isinstance(stack, dict):
            findings.append(finding(
                self.id, "Impedance estimate skipped: stack-up and dielectric data not supplied", state=NOT_APPLICABLE,
                severity=INFO, category="highspeed",
                explanation="Provide options.stackup with er, h_mm, t_mm and type (microstrip or stripline) to estimate impedance.",
                why_it_matters="Impedance cannot be estimated reliably without stack-up data.",
                evidence="options.stackup is missing", confidence="high"))
        else:
            er = float(stack.get("er", 4.3))
            h = float(stack.get("h_mm", 0.2))
            t_mm = float(stack.get("t_mm", 0.035))
            stype = str(stack.get("type", "microstrip")).lower()
            target = stack.get("target_impedance_ohm") or ctx.options.get("target_impedance_ohm")
            nets = ctx.options.get("high_speed_nets") or sorted(tracks_by_net)
            for net in nets:
                ts = tracks_by_net.get(net, [])
                if not ts:
                    continue
                w = sum(t.width for t in ts) / len(ts)
                if w <= 0 or h <= 0:
                    continue
                z0 = _stripline_z0(w, h, t_mm, er) if stype == "stripline" else _microstrip_z0(w, h, t_mm, er)
                impedance_estimates += 1
                state = PASS
                if target:
                    dev = abs(z0 - float(target)) / float(target)
                    if dev > 0.10:
                        state = WARNING
                findings.append(finding(
                    self.id, f"Estimated impedance on {net}: {z0:.1f} ohm",
                    state=state, severity=WARNING if state == WARNING else INFO, category="highspeed",
                    explanation=f"{stype} estimate with er={er}, h={h} mm, t={t_mm} mm, average width {w:.3f} mm.",
                    why_it_matters="Impedance away from the target causes reflections and signal integrity loss.",
                    refs={"net": net}, observed=round(z0, 2), expected=float(target) if target else None, unit="ohm",
                    evidence="closed-form microstrip/stripline approximation; not a field solver",
                    suggested_fix="Adjust track width or stack-up to reach the target impedance.", repair_tier="C",
                    confidence="low"))
        # return path and via stub for configured high-speed nets
        hs_nets = ctx.options.get("high_speed_nets")
        return_checks = 0
        if not hs_nets:
            findings.append(finding(
                self.id, "Return-path and via-stub analysis skipped: no high-speed nets configured", state=NOT_APPLICABLE,
                severity=INFO, category="highspeed",
                explanation="Provide options.high_speed_nets (list of net names) to run return-path and via-stub checks.",
                why_it_matters="Return-path risk depends on which nets are high-speed; guessing would create noise.",
                evidence="options.high_speed_nets is missing", confidence="high"))
        else:
            copper = b.copper_layers
            for net in hs_nets:
                for t in tracks_by_net.get(net, []):
                    if t.layer not in copper:
                        continue
                    idx = copper.index(t.layer)
                    adj = [copper[i] for i in (idx - 1, idx + 1) if 0 <= i < len(copper)]
                    if not adj:
                        continue
                    mx, my = (t.x1 + t.x2) / 2, (t.y1 + t.y2) / 2
                    from ..geometry import point_in_poly
                    covered = False
                    for z in b.zones:
                        if z.keepout or not z.filled:
                            continue
                        for layer in adj:
                            for poly in z.filled.get(layer, []):
                                if point_in_poly(mx, my, poly):
                                    covered = True
                                    break
                            if covered:
                                break
                        if covered:
                            break
                    return_checks += 1
                    if not covered:
                        findings.append(finding(
                            self.id, f"No reference plane under high-speed net {net} on {t.layer}", state=WARNING,
                            severity=WARNING, category="highspeed",
                            explanation=f"Track midpoint ({mx:.1f}, {my:.1f}) on {t.layer} has no filled zone on adjacent layers {adj}.",
                            why_it_matters="A broken return path increases loop inductance, crosstalk and EMI.",
                            refs={"net": net, "x": mx, "y": my, "layer": t.layer},
                            evidence="point-in-filled-zone test on adjacent copper layers",
                            suggested_fix="Add or extend a reference plane under the trace or reroute it.",
                            repair_tier="B", confidence="medium"))
                for v in b.vias:
                    if v.net_name == net and len(copper) >= 4 and v.kind == "through":
                        findings.append(finding(
                            self.id, f"Through via on high-speed net {net} has stub risk", state=WARNING,
                            severity=WARNING, category="highspeed",
                            explanation=f"Via at ({v.x:.1f}, {v.y:.1f}) passes through all {len(copper)} layers.",
                            why_it_matters="Unused via barrel length acts as a stub and causes reflections at high frequency.",
                            refs={"net": net, "x": v.x, "y": v.y, "layer": v.layers[0] if v.layers else None},
                            evidence="through via on a 4+ layer board", suggested_fix="Use a blind via or back-drill the stub.",
                            repair_tier="C", confidence="low"))
        state = aggregate_state(findings, PASS)
        metrics = {"diff_pairs": len(pairs), "skew_violations": skew_violations,
                   "impedance_estimates": impedance_estimates, "return_path_checks": return_checks}
        return self.result(state, findings, f"{len(pairs)} differential pair(s), {impedance_estimates} impedance estimate(s)",
                           metrics, units=max(1, len(b.tracks)), artifacts=["pcb"])
