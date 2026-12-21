"""P2 specialist engineering adapters: thermal, SI/PI and RF.

All results here are closed-form analytical estimates, never field-solver or
electromagnetic simulations. Every check states its inputs, assumptions and confidence.
Missing inputs return BLOCKED; values are never guessed. EMC compliance stays unsupported.
"""
from __future__ import annotations

import math

from ...ir import (
    FAIL, PASS, WARNING, BLOCKED, NOT_APPLICABLE, INFO, ANALYTICALLY_ESTIMATED,
)
from ...models import Finding
from ..geometry import point_in_poly
from .analysis import is_ground_net, is_power_net
from .base import Check, aggregate_state, finding, register
from .simulation import parse_value

_C0 = 299_792_458.0


def _finite_pos(value, default=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) and v > 0 else default


def _microstrip_z0(w_mm: float, h_mm: float, t_mm: float, er: float) -> float:
    return 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h_mm / (0.8 * w_mm + t_mm))


def _stripline_z0(w_mm: float, h_mm: float, t_mm: float, er: float) -> float:
    return 60.0 / math.sqrt(er) * math.log(1.9 * (2.0 * h_mm + t_mm) / (0.8 * w_mm + t_mm))


def _er_eff_microstrip(w_mm: float, h_mm: float, er: float) -> float:
    # Hammerstad-Jensen quasi-static effective permittivity approximation.
    ratio = max(w_mm / h_mm, 1e-6)
    return (er + 1.0) / 2.0 + (er - 1.0) / 2.0 / math.sqrt(1.0 + 12.0 / ratio)


def _copper_area_near(board, fp, radius_mm: float) -> float:
    """Rough copper spreading area: footprint pads + track area whose midpoint is within radius."""
    area = 0.0
    for p in fp.pads:
        if p.w > 0 and p.h > 0:
            area += p.w * p.h
    for t in board.tracks:
        if not t.pts:
            continue
        mx, my = (t.pts[0][0] + t.pts[-1][0]) / 2.0, (t.pts[0][1] + t.pts[-1][1]) / 2.0
        if math.hypot(mx - fp.x, my - fp.y) <= radius_mm and t.width > 0:
            area += t.length() * t.width
    return area


def _return_path_gap(board, track) -> tuple[bool, list[str]]:
    copper = list(board.copper_layers)
    if track.layer not in copper:
        return True, []
    idx = copper.index(track.layer)
    adj = [copper[i] for i in (idx - 1, idx + 1) if 0 <= i < len(copper)]
    if not adj:
        return True, []
    mx, my = (track.pts[0][0] + track.pts[-1][0]) / 2.0, (track.pts[0][1] + track.pts[-1][1]) / 2.0
    for z in board.zones:
        if z.keepout or not z.filled:
            continue
        for layer in adj:
            for poly in z.filled.get(layer, []):
                if point_in_poly(mx, my, poly):
                    return True, adj
    return False, adj


@register
class ThermalCheck(Check):
    id = "thermal"
    name = "Thermal specialist adapter (power, copper area, junction estimate)"
    category = "thermal"
    evidence_type = ANALYTICALLY_ESTIMATED

    def plan_units(self, ctx):
        return max(1, len(ctx.board.footprints)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        raw = ctx.options.get("power_dissipation_w") or ctx.options.get("component_power_w")
        if not isinstance(raw, dict) or not raw:
            return self.result(BLOCKED, [finding(
                self.id, "Thermal analysis skipped: no component power data", state=BLOCKED, severity=WARNING,
                category="thermal", explanation="Provide options.power_dissipation_w as a map {ref: watts}.",
                why_it_matters="Junction temperature cannot be estimated without power dissipation for each part.",
                evidence="options.power_dissipation_w is missing", confidence="high")],
                "BLOCKED: provide options.power_dissipation_w", {"missing": ["options.power_dissipation_w"]},
                units=1, artifacts=["pcb"])
        ambient = _finite_pos(ctx.options.get("ambient_c", 25.0), 25.0)
        max_j = _finite_pos(ctx.options.get("max_junction_c", 125.0), 125.0)
        h_conv = _finite_pos(ctx.options.get("convection_h_w_m2k", 10.0), 10.0)
        radius = _finite_pos(ctx.options.get("thermal_copper_radius_mm", 5.0), 5.0)
        theta_ja_map = ctx.options.get("theta_ja_c_per_w") if isinstance(ctx.options.get("theta_ja_c_per_w"), dict) else {}
        theta_jc_map = ctx.options.get("theta_jc_c_per_w") if isinstance(ctx.options.get("theta_jc_c_per_w"), dict) else {}
        area_map = ctx.options.get("thermal_copper_area_mm2") if isinstance(ctx.options.get("thermal_copper_area_mm2"), dict) else {}
        fps = b.refs()
        findings: list[Finding] = []
        analyzed = 0
        max_tj = None
        assumptions = [
            f"ambient {ambient:g} C", f"max junction {max_j:g} C",
            f"natural convection h={h_conv:g} W/(m2*K) unless theta_ja/theta_jc supplied",
            "copper area is pad area + track area within the radius; no board stackup or airflow model",
        ]
        for ref, raw_p in raw.items():
            fp = fps.get(str(ref))
            if fp is None:
                findings.append(finding(
                    self.id, f"Thermal input references unknown part {ref}", state=WARNING, severity=WARNING,
                    category="thermal", explanation=f"No footprint {ref} on the PCB; power value ignored.",
                    why_it_matters="Power data that does not map to a component is not analysed.",
                    evidence="board footprint list", confidence="high"))
                continue
            p = _finite_pos(raw_p, None)
            if p is None:
                findings.append(finding(
                    self.id, f"Thermal input ignored for {ref}: power must be a finite positive number",
                    state=WARNING, severity=WARNING, category="thermal",
                    explanation=f"Value {raw_p!r} is not usable.", evidence="options.power_dissipation_w",
                    confidence="high"))
                continue
            area_mm2 = _finite_pos(area_map.get(ref), None) or _copper_area_near(b, fp, radius)
            if ref in theta_ja_map and _finite_pos(theta_ja_map.get(ref), None):
                r_ja = float(theta_ja_map[ref])
                method = f"user-supplied theta_ja={r_ja:g} C/W"
                confidence = "medium"
            else:
                r_jc = _finite_pos(theta_jc_map.get(ref), 0.0) or 0.0
                area_m2 = max(area_mm2, 1e-6) * 1e-6
                r_ca = 1.0 / (h_conv * area_m2)
                r_ja = r_jc + r_ca
                method = (f"theta_jc={r_jc:g} C/W + 1/(h*A); h={h_conv:g} W/(m2*K), "
                          f"estimated copper area A={area_mm2:.1f} mm2 (R_ca={r_ca:.1f} C/W)")
                confidence = "low"
            tj = ambient + p * r_ja
            analyzed += 1
            max_tj = tj if max_tj is None else max(max_tj, tj)
            state = WARNING if tj > max_j else PASS
            findings.append(finding(
                self.id, f"Estimated junction temperature {ref}: {tj:.1f} C at {p:g} W", state=state,
                severity=WARNING if state == WARNING else INFO, category="thermal",
                explanation=(f"Tj = T_ambient ({ambient:g} C) + P ({p:g} W) * R_theta_ja ({r_ja:.1f} C/W) = {tj:.1f} C. "
                             f"Method: {method}. Compare with the limit {max_j:g} C."),
                why_it_matters="Excess junction temperature reduces lifetime and can cause thermal shutdown or damage.",
                refs={"ref": ref, "x": fp.x, "y": fp.y},
                observed=round(tj, 2), expected=max_j, unit="C",
                evidence=f"analytical 1D thermal estimate; {method}", evidence_type=ANALYTICALLY_ESTIMATED,
                suggested_fix="Reduce power, add copper/thermal vias or airflow, or use a part with lower R_theta.",
                confidence=confidence, artifact="pcb"))
        if analyzed == 0:
            state = aggregate_state(findings, BLOCKED)
            msg = "No usable power values; thermal estimate not run"
        else:
            state = aggregate_state(findings, PASS)
            msg = f"{analyzed} part(s) estimated; max Tj {max_tj:.1f} C (threshold {max_j:g} C)"
        metrics = {"parts_analyzed": analyzed, "max_tj_c": round(max_tj, 2) if max_tj is not None else None,
                   "max_junction_c": max_j, "ambient_c": ambient, "assumptions": assumptions,
                   "evidence_type": ANALYTICALLY_ESTIMATED, "limitations": ["no CFD/FEA solver", "steady state only", "copper area is an approximation"]}
        return self.result(state, findings, msg, metrics, units=max(1, analyzed), artifacts=["pcb"])


@register
class SipiCheck(Check):
    id = "sipi"
    name = "SI/PI specialist adapter (impedance, return path, decoupling, IR drop)"
    category = "signal_integrity"
    evidence_type = ANALYTICALLY_ESTIMATED

    def plan_units(self, ctx):
        return max(1, len(ctx.board.tracks)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        findings: list[Finding] = []
        missing: list[str] = []
        o = ctx.options
        stack = o.get("stackup") if isinstance(o.get("stackup"), dict) else None
        hs_nets = [str(n) for n in (o.get("high_speed_nets") or []) if n]
        currents = o.get("net_currents") if isinstance(o.get("net_currents"), dict) else None
        if not stack:
            missing.append("options.stackup {er,h_mm,t_mm,type}")
        if not hs_nets:
            missing.append("options.high_speed_nets")
        if not currents:
            missing.append("options.net_currents")
        by_net: dict[str, list] = {}
        for t in b.tracks:
            if t.net_name:
                by_net.setdefault(t.net_name, []).append(t)

        impedance_count = 0
        return_count = 0
        if stack and hs_nets:
            er = _finite_pos(stack.get("er", 4.3), 4.3)
            h = _finite_pos(stack.get("h_mm", 0.2), 0.2)
            t_mm = _finite_pos(stack.get("t_mm", 0.035), 0.035)
            stype = str(stack.get("type", "microstrip")).lower()
            target = _finite_pos(o.get("target_impedance_ohm", stack.get("target_impedance_ohm")), None)
            for net in hs_nets:
                ts = by_net.get(net, [])
                if not ts:
                    findings.append(finding(
                        self.id, f"SI/PI: no tracks found for configured high-speed net {net}", state=WARNING,
                        severity=WARNING, category="signal_integrity",
                        explanation="The net is listed in options.high_speed_nets but has no routed tracks.",
                        why_it_matters="Impedance and return path cannot be checked for unrouted nets.",
                        refs={"net": net}, confidence="high"))
                    continue
                widths = [t.width for t in ts if t.width > 0]
                if not widths:
                    continue
                w = sum(widths) / len(widths)
                z0 = _stripline_z0(w, h, t_mm, er) if stype == "stripline" else _microstrip_z0(w, h, t_mm, er)
                impedance_count += 1
                state = PASS
                if target:
                    dev = abs(z0 - target) / target
                    if dev > 0.10:
                        state = WARNING
                findings.append(finding(
                    self.id, f"SI/PI: estimated impedance on {net}: {z0:.1f} ohm", state=state,
                    severity=WARNING if state == WARNING else INFO, category="signal_integrity",
                    explanation=f"{stype} closed-form estimate: er={er:g}, h={h:g} mm, t={t_mm:g} mm, average width {w:.3f} mm (target {target or 'not set'}).",
                    why_it_matters="Impedance away from the target causes reflections and insertion loss.",
                    refs={"net": net}, observed=round(z0, 2), expected=target, unit="ohm",
                    evidence="quasi-static microstrip/stripline formula; not a field solver; average width used",
                    evidence_type=ANALYTICALLY_ESTIMATED, suggested_fix="Adjust trace width or stackup, then verify with a field solver and fab stackup.",
                    confidence="low", artifact="pcb"))
                for tr in ts:
                    ok, adj = _return_path_gap(b, tr)
                    return_count += 1
                    if not ok:
                        mx, my = (tr.pts[0][0] + tr.pts[-1][0]) / 2.0, (tr.pts[0][1] + tr.pts[-1][1]) / 2.0
                        findings.append(finding(
                            self.id, f"SI/PI: no reference plane under {net} on {tr.layer}", state=WARNING,
                            severity=WARNING, category="signal_integrity",
                            explanation=f"Track midpoint ({mx:.1f}, {my:.1f}) has no filled zone on adjacent layers {adj}.",
                            why_it_matters="A broken return path raises loop inductance, crosstalk and emissions.",
                            refs={"net": net, "x": mx, "y": my, "layer": tr.layer},
                            evidence="point-in-filled-zone test on adjacent copper layers", evidence_type=ANALYTICALLY_ESTIMATED,
                            suggested_fix="Keep a continuous reference plane under the trace or reroute it.",
                            confidence="medium", artifact="pcb", source_file=b.file, source_line=tr.line))

        # Decoupling analysis (runs without extra options; radius defaults to 10 mm).
        radius = _finite_pos(o.get("decoupling_radius_mm", 10.0), 10.0)
        caps = [(fp, {p.net_name for p in fp.pads if p.net_name}) for fp in b.footprints if fp.ref.upper().startswith("C")]
        ics = [f for f in b.footprints if (f.ref.upper().startswith(("U", "IC")) or len(f.pads) >= 5) and not f.ref.upper().startswith("J")]
        power_pins = decoupled = 0
        for fp in ics:
            for p in fp.pads:
                if not p.net_name or not is_power_net(p.net_name) or is_ground_net(p.net_name):
                    continue
                power_pins += 1
                near = any(p.net_name in cn and any(is_ground_net(n) for n in cn) and
                           math.hypot(cfp.x - p.x, cfp.y - p.y) <= radius for cfp, cn in caps)
                if near:
                    decoupled += 1
                else:
                    findings.append(finding(
                        self.id, f"SI/PI: no decoupling capacitor within {radius:g} mm of {fp.ref}.{p.number} ({p.net_name})",
                        state=WARNING, severity=WARNING, category="signal_integrity",
                        explanation=f"No capacitor between {p.net_name} and ground is within {radius:g} mm of the power pad.",
                        why_it_matters="A distant or missing decoupling capacitor raises supply impedance and noise.",
                        refs={"ref": fp.ref, "pin": p.number, "net": p.net_name, "x": p.x, "y": p.y},
                        evidence="Euclidean distance from IC power pad to capacitor connecting the same rail and ground",
                        evidence_type=ANALYTICALLY_ESTIMATED, suggested_fix="Place a decoupling capacitor close to the power pin and check its return vias.",
                        repair_tier="B", confidence="medium", artifact="pcb", source_file=b.file, source_line=p.line))

        # PDN / IR drop from supplied per-net currents.
        vd_count = 0
        rho = 1.72e-8
        t_mm = _finite_pos(o.get("copper_thickness_mm", 0.035), 0.035)
        limit = _finite_pos(o.get("max_voltage_drop_v", 0.25), 0.25)
        if currents:
            for net, raw_cur in currents.items():
                cur = _finite_pos(raw_cur, None)
                ts = by_net.get(str(net), [])
                if cur is None or not ts:
                    continue
                length_m = sum(t.length() for t in ts) / 1000.0
                widths = [t.width for t in ts if t.width > 0]
                if not widths:
                    continue
                w_mm = sum(widths) / len(widths)
                r = rho * length_m / ((w_mm / 1000.0) * (t_mm / 1000.0))
                vd = cur * r
                vd_count += 1
                j_a_mm2 = cur / max(w_mm * t_mm, 1e-9)
                state = WARNING if vd > limit else PASS
                findings.append(finding(
                    self.id, f"SI/PI: estimated IR drop on {net}: {vd * 1000:.1f} mV at {cur:g} A", state=state,
                    severity=WARNING if state == WARNING else INFO, category="signal_integrity",
                    explanation=(f"1D resistance rho*L/(w*t): total length {length_m * 1000:.1f} mm, average width {w_mm:.2f} mm, "
                                 f"copper {t_mm:g} mm, current {cur:g} A gives R={r:.4f} ohm and dV={vd:.4f} V; "
                                 f"average current density ~{j_a_mm2:.1f} A/mm2. Limit set to {limit:g} V."),
                    why_it_matters="Excess IR drop can push a rail below the load minimum voltage.",
                    refs={"net": str(net)}, observed=round(vd, 4), expected=limit, unit="V",
                    evidence="uniform-current 1D resistance estimate; ignores vias, planes, copper temperature and current crowding",
                    evidence_type=ANALYTICALLY_ESTIMATED, suggested_fix="Widen the track, add copper pour/plane or reduce current.",
                    repair_tier="B", confidence="low", artifact="pcb"))

        if missing:
            findings.append(finding(
                self.id, "SI/PI adapter is missing required input data", state=BLOCKED, severity=WARNING,
                category="signal_integrity", explanation="Missing inputs: " + "; ".join(missing) + ". Partial results are still shown.",
                why_it_matters="Without these inputs the related SI/PI analysis cannot run; it is not treated as a pass.",
                evidence="options inspection", confidence="high"))
        state = aggregate_state(findings, PASS)
        metrics = {
            "impedance_estimates": impedance_count, "return_path_checks": return_count,
            "decoupled_pins": decoupled, "power_pins": power_pins, "ir_drop_estimates": vd_count,
            "missing_inputs": missing, "evidence_type": ANALYTICALLY_ESTIMATED,
            "limitations": ["closed-form transmission-line and 1D resistance estimates only",
                            "no field solver, no s-parameters and no full-wave EM simulation"],
        }
        msg = (f"{impedance_count} impedance estimate(s), {return_count} return-path check(s), "
               f"{decoupled}/{power_pins} power pins decoupled, {vd_count} IR-drop estimate(s)")
        if missing:
            msg += "; missing: " + ", ".join(missing)
        return self.result(state, findings, msg, metrics, units=max(1, len(b.tracks)), artifacts=["pcb"])


@register
class RfCheck(Check):
    id = "rf"
    name = "RF specialist adapter (impedance, electrical length, matching overview)"
    category = "rf"
    evidence_type = ANALYTICALLY_ESTIMATED

    def plan_units(self, ctx):
        return max(1, len(ctx.board.tracks)) if ctx.board else 1

    def run(self, ctx):
        b = ctx.board
        if b is None:
            return self.result(NOT_APPLICABLE, [], "No PCB file in project")
        o = ctx.options
        stack = o.get("rf_stackup") if isinstance(o.get("rf_stackup"), dict) else (o.get("stackup") if isinstance(o.get("stackup"), dict) else None)
        rf_nets = [str(n) for n in (o.get("rf_nets") or []) if n]
        freq = _finite_pos(o.get("rf_frequency_hz"), None)
        missing = []
        if not stack:
            missing.append("options.rf_stackup or options.stackup {er,h_mm,t_mm,type}")
        if not rf_nets:
            missing.append("options.rf_nets")
        if not freq:
            missing.append("options.rf_frequency_hz")
        if missing:
            return self.result(BLOCKED, [finding(
                self.id, "RF adapter is missing required input data", state=BLOCKED, severity=WARNING,
                category="rf", explanation="Missing inputs: " + "; ".join(missing) + ". RF estimates were not run.",
                why_it_matters="RF impedance and electrical length need frequency and stackup data; no values are guessed.",
                evidence="options inspection", confidence="high")],
                "BLOCKED: " + ", ".join(missing), {"missing_inputs": missing,
                    "limitations": ["no full-wave EM solver, no S-parameter or radiation analysis", "EMC compliance is not supported"]},
                units=1, artifacts=["pcb"])

        er = _finite_pos(stack.get("er", 4.3), 4.3)
        h = _finite_pos(stack.get("h_mm", 0.2), 0.2)
        t_mm = _finite_pos(stack.get("t_mm", 0.035), 0.035)
        stype = str(stack.get("type", "microstrip")).lower()
        target = _finite_pos(o.get("rf_target_impedance_ohm", o.get("target_impedance_ohm", 50.0)), 50.0)
        max_len_deg = _finite_pos(o.get("rf_max_electrical_length_deg", 90.0), 90.0)
        by_net: dict[str, list] = {}
        for tr in b.tracks:
            if tr.net_name:
                by_net.setdefault(tr.net_name, []).append(tr)
        findings: list[Finding] = []
        lines = []
        impedance_count = 0
        for net in rf_nets:
            ts = by_net.get(net, [])
            if not ts:
                findings.append(finding(
                    self.id, f"RF: no tracks found for RF net {net}", state=WARNING, severity=WARNING, category="rf",
                    explanation="The RF net has no routed tracks on the PCB.",
                    why_it_matters="Impedance and electrical length cannot be estimated for an unrouted net.",
                    refs={"net": net}, evidence="track scan", confidence="high"))
                continue
            widths = [x.width for x in ts if x.width > 0]
            if not widths:
                continue
            w = sum(widths) / len(widths)
            z0 = _stripline_z0(w, h, t_mm, er) if stype == "stripline" else _microstrip_z0(w, h, t_mm, er)
            impedance_count += 1
            if stype == "stripline":
                er_eff = er
            else:
                er_eff = _er_eff_microstrip(w, h, er)
            length_mm = sum(x.length() for x in ts)
            wavelength_mm = (_C0 / (freq * math.sqrt(er_eff))) * 1000.0
            elec_deg = 360.0 * length_mm / wavelength_mm if wavelength_mm > 0 else 0.0
            delay_ns = (length_mm / 1000.0) / (_C0 / math.sqrt(er_eff)) * 1e9
            width_spread = (max(widths) - min(widths)) / max(w, 1e-9)
            state = PASS
            if abs(z0 - target) / target > 0.10 or elec_deg > max_len_deg or width_spread > 0.20:
                state = WARNING
            findings.append(finding(
                self.id, f"RF: {net} estimated Z0 {z0:.1f} ohm, length {length_mm:.1f} mm ({elec_deg:.1f} deg at {freq / 1e6:g} MHz)",
                state=state, severity=WARNING if state == WARNING else INFO, category="rf",
                explanation=(f"Quasi-static {stype} estimate: er={er:g}, er_eff={er_eff:.2f}, h={h:g} mm, t={t_mm:g} mm, "
                             f"average width {w:.3f} mm, target {target:g} ohm. Electrical length {elec_deg:.1f} deg, "
                             f"one-way delay {delay_ns:.3f} ns, width spread {width_spread * 100:.1f}%. Limit {max_len_deg:g} deg."),
                why_it_matters="RF impedance mismatch, long lines or width changes cause reflections and loss.",
                refs={"net": net, "length_mm": round(length_mm, 2), "electrical_length_deg": round(elec_deg, 2)},
                observed=round(z0, 2), expected=target, unit="ohm",
                evidence="closed-form quasi-static transmission-line estimate; not an EM solver",
                evidence_type=ANALYTICALLY_ESTIMATED, suggested_fix="Tune width/stackup, shorten the line or add a validated matching network.",
                confidence="low", artifact="pcb"))
            for tr in ts:
                ok, adj = _return_path_gap(b, tr)
                if not ok:
                    mx, my = (tr.pts[0][0] + tr.pts[-1][0]) / 2.0, (tr.pts[0][1] + tr.pts[-1][1]) / 2.0
                    findings.append(finding(
                        self.id, f"RF: no reference plane under {net} on {tr.layer}", state=WARNING,
                        severity=WARNING, category="rf",
                        explanation=f"Track midpoint ({mx:.1f}, {my:.1f}) has no filled zone on adjacent layers {adj}.",
                        why_it_matters="A gap in the RF return path changes impedance and increases radiation/EMI risk.",
                        refs={"net": net, "x": mx, "y": my, "layer": tr.layer},
                        evidence="point-in-filled-zone test on adjacent copper layers",
                        evidence_type=ANALYTICALLY_ESTIMATED, suggested_fix="Keep a continuous ground plane under the RF line and stitch vias at both ends.",
                        confidence="medium", artifact="pcb"))
            lines.append({"net": net, "z0_ohm": round(z0, 2), "length_mm": round(length_mm, 2),
                          "electrical_length_deg": round(elec_deg, 2), "delay_ns": round(delay_ns, 3)})

            # Matching network overview: first-order reactance of passives connected to this RF net.
            matching = []
            sch = ctx.sch
            if sch is not None:
                for (ref, pin), net_name in sch.pin_to_net.items():
                    if net_name != net or not ref or not sch:
                        continue
                    sym = next((s for s in sch.symbols if s.ref == ref and not s.is_power), None)
                    if not sym or len(sym.pins) != 2:
                        continue
                    upper = ref.upper()
                    kind = "R" if upper.startswith("R") else ("C" if upper.startswith("C") else ("L" if upper.startswith("L") else ""))
                    if not kind:
                        continue
                    val = parse_value(sym.value, kind)
                    if val is None or not math.isfinite(val) or val <= 0:
                        continue
                    other_net = next((sch.pin_to_net.get((ref, p.number)) for p in sym.pins if p.number != pin), None)
                    if all(m["ref"] == ref for m in matching):
                        continue
                    if kind == "R":
                        react = val
                        role = "resistance"
                    elif kind == "C":
                        react = -1.0 / (2.0 * math.pi * freq * val)
                        role = "capacitive reactance"
                    else:
                        react = 2.0 * math.pi * freq * val
                        role = "inductive reactance"
                    matching.append({"ref": ref, "kind": kind, "value": sym.value, "reactance_ohm": round(react, 3),
                                     "role": role, "shunt": bool(other_net and is_ground_net(other_net))})
            if matching:
                desc = ", ".join(f"{m['ref']} ({m['kind']}={m['value']}, {'shunt' if m['shunt'] else 'series'}, X~{m['reactance_ohm']} ohm)" for m in matching)
                findings.append(finding(
                    self.id, f"RF: {len(matching)} matching/termination passive(s) on {net}", state=INFO,
                    severity=INFO, category="rf",
                    explanation=f"First-order reactance at {freq / 1e6:g} MHz: {desc}. This is not an S-parameter or full matching-network solution.",
                    why_it_matters="It shows which components shape the RF path and their approximate reactance at the operating frequency.",
                    refs={"net": net, "components": [m["ref"] for m in matching]},
                    evidence="schematic passives connected to the RF net; X_L=2*pi*f*L, X_C=-1/(2*pi*f*C)",
                    evidence_type=ANALYTICALLY_ESTIMATED, confidence="low", artifact="schematic"))
            else:
                findings.append(finding(
                    self.id, f"RF: no matching/termination passive found on {net}", state=WARNING, severity=WARNING,
                    category="rf", explanation="No series/shunt R, L or C was found connected to this net in the schematic.",
                    why_it_matters="A direct RF connection may not be matched to the target impedance; verify the intended network.",
                    refs={"net": net}, evidence="schematic passives scan", confidence="low"))

        state = aggregate_state(findings, PASS)
        if state == INFO:
            state = PASS
        metrics = {"rf_nets": rf_nets, "frequency_hz": freq, "impedance_estimates": impedance_count,
                   "lines": lines, "target_impedance_ohm": target,
                   "evidence_type": ANALYTICALLY_ESTIMATED,
                   "limitations": ["closed-form quasi-static estimates only; no full-wave EM simulation",
                                   "matching network overview is first-order and not an S-parameter solution",
                                   "radiation, coupling and EMC compliance are not analysed"]}
        return self.result(state, findings,
                           f"{impedance_count} RF line(s) estimated at {freq / 1e6:g} MHz; analytical only, no EM solver",
                           metrics, units=max(1, len(b.tracks)), artifacts=["pcb"])
