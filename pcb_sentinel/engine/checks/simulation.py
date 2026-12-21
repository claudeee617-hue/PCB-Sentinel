"""Virtual electrical validation: passive circuit extraction, ngspice adapter, analytical estimates."""
from __future__ import annotations

import math
import os
import re
import shutil
import tempfile

from ...ir import (
    PASS, WARNING, BLOCKED, INCONCLUSIVE, NOT_APPLICABLE, INFO, SIMULATED, ANALYTICALLY_ESTIMATED,
)
from ...models import Finding
from .base import Check, CheckContext, aggregate_state, finding, register, run_tool
from .analysis import is_ground_net, is_power_net

_SUFFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "R": 1.0, "r": 1.0}


def parse_value(text: str, kind: str) -> float | None:
    """Parse values like 10k, 4.7k, 100nF, 4u7, 1M, 0R into base units (ohm, farad, henry)."""
    if not text:
        return None
    s = text.strip().replace(" ", "")
    s = re.sub(r"(?i)(ohms?|Ω|f|h)$", "", s) if kind in ("C", "L") else re.sub(r"(?i)(ohms?|Ω)$", "", s)
    m = re.match(r"^(\d+(?:\.\d+)?)([pnuµmkKMGRr]?)(\d*)$", s)
    if not m:
        return None
    num = float(m.group(1))
    suf = m.group(2)
    tail = m.group(3)
    if tail and suf in ("p", "n", "u", "µ", "m", "k", "M", "R", "r"):
        # 4u7 style
        num = float(f"{m.group(1)}.{tail}")
    mult = _SUFFIX.get(suf, 1.0)
    return num * mult


def _extract_passives(ctx: CheckContext):
    sch = ctx.sch
    if sch is None:
        return []
    out = []
    for s in sch.symbols:
        if s.is_power:
            continue
        ref = s.ref.upper()
        kind = None
        if ref.startswith("R") and ref[1:2].isdigit():
            kind = "R"
        elif ref.startswith("C") and ref[1:2].isdigit():
            kind = "C"
        elif ref.startswith("L") and ref[1:2].isdigit():
            kind = "L"
        if not kind:
            continue
        if len(s.pins) != 2:
            continue
        n1 = sch.pin_to_net.get((s.ref, s.pins[0].number))
        n2 = sch.pin_to_net.get((s.ref, s.pins[1].number))
        if not n1 or not n2 or n1 == n2:
            continue
        val = parse_value(s.value, kind)
        if val is None or not math.isfinite(val) or val <= 0:
            continue
        out.append({"ref": s.ref, "kind": kind, "value": val, "raw": s.value, "n1": n1, "n2": n2, "sym": s})
    return out


def _detect_circuits(passives):
    circuits = []
    used = set()
    by_net: dict[str, list] = {}
    for p in passives:
        by_net.setdefault(p["n1"], []).append(p)
        by_net.setdefault(p["n2"], []).append(p)

    def other(p, net):
        return p["n2"] if p["n1"] == net else p["n1"]

    def is_gnd(n):
        return is_ground_net(n)

    def is_rail(n):
        return is_power_net(n)

    # RC low-pass / high-pass, RL, LC, voltage divider
    for p in passives:
        if p["ref"] in used:
            continue
        for in_net, out_net in ((p["n1"], p["n2"]), (p["n2"], p["n1"])):
            if is_gnd(in_net) or is_gnd(out_net):
                continue
            if p["kind"] == "R":
                # RC low-pass: R series, C from out to ground
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "C" or q["ref"] in used:
                        continue
                    if is_gnd(other(q, out_net)):
                        circuits.append({"type": "rc_lowpass", "id": f"rc_lp_{p['ref']}_{q['ref']}", "input": in_net,
                                         "output": out_net, "R": p, "C": q})
                        used.update([p["ref"], q["ref"]])
                        break
                if p["ref"] in used:
                    break
                # RL low-pass
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "L" or q["ref"] in used:
                        continue
                    if is_gnd(other(q, out_net)):
                        circuits.append({"type": "rl_lowpass", "id": f"rl_lp_{p['ref']}_{q['ref']}", "input": in_net,
                                         "output": out_net, "R": p, "L": q})
                        used.update([p["ref"], q["ref"]])
                        break
                if p["ref"] in used:
                    break
                # voltage divider: R from in to out, R2 from out to ground
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "R" or q["ref"] in used:
                        continue
                    if is_gnd(other(q, out_net)):
                        circuits.append({"type": "divider", "id": f"div_{p['ref']}_{q['ref']}", "input": in_net,
                                         "output": out_net, "R1": p, "R2": q})
                        used.update([p["ref"], q["ref"]])
                        break
                if p["ref"] in used:
                    break
            elif p["kind"] == "C":
                # RC high-pass: C series, R from out to ground
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "R" or q["ref"] in used:
                        continue
                    if is_gnd(other(q, out_net)):
                        circuits.append({"type": "rc_highpass", "id": f"rc_hp_{p['ref']}_{q['ref']}", "input": in_net,
                                         "output": out_net, "C": p, "R": q})
                        used.update([p["ref"], q["ref"]])
                        break
                if p["ref"] in used:
                    break
            elif p["kind"] == "L":
                # LC low-pass: L series, C from out to ground
                for q in by_net.get(out_net, []):
                    if q is p or q["kind"] != "C" or q["ref"] in used:
                        continue
                    if is_gnd(other(q, out_net)):
                        circuits.append({"type": "lc_lowpass", "id": f"lc_lp_{p['ref']}_{q['ref']}", "input": in_net,
                                         "output": out_net, "L": p, "C": q})
                        used.update([p["ref"], q["ref"]])
                        break
                if p["ref"] in used:
                    break
    return circuits


_FORBIDDEN_SPICE_RE = re.compile(r"(?im)^\s*\.(control|include|lib|inc)\b")
_ABORT_MARKERS = ("timestep too small", "singular matrix", "doanalyses", "gmin stepping failed",
                  "source stepping failed", "simulation(s) aborted", "convergence")


def _safe_num(v: float) -> str:
    v = float(v)
    if not math.isfinite(v) or v < 0:
        raise ValueError("SPICE value must be finite and non-negative")
    return f"{v:.12g}"


def build_passive_netlist(circuit: dict, vin: float = 5.0, step_v: float = 1.0) -> str:
    """Generate a passive testbench deck. Never includes uploaded .lib/.cir or .control."""
    cid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(circuit.get("id", "circuit")))[:60]
    kind = circuit.get("type")
    head = f"* PCB Sentinel generated passive testbench: {cid}\n"
    if kind in ("rc_lowpass", "rc_highpass"):
        r = float(circuit["R"]["value"]); c = float(circuit["C"]["value"])
        if not (math.isfinite(r) and r > 0 and math.isfinite(c) and c > 0):
            return ""
        tau = r * c
        tstop = max(5.0 * tau, 1e-6); tstep = tstop / 200.0
        src = f"V1 in 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n"
        if kind == "rc_lowpass":
            body = f"R1 in out {_safe_num(r)}\nC1 out 0 {_safe_num(c)}\n"
        else:
            body = f"C1 in out {_safe_num(c)}\nR1 out 0 {_safe_num(r)}\n"
        deck = head + src + body + f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n.print tran v(in) v(out)\n.end\n"
    elif kind == "rl_lowpass":
        r = float(circuit["R"]["value"]); l = float(circuit["L"]["value"])
        if not (math.isfinite(r) and r > 0 and math.isfinite(l) and l > 0):
            return ""
        tau = l / r
        tstop = max(5.0 * tau, 1e-6); tstep = tstop / 200.0
        deck = (head +
                f"V1 in 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n" +
                f"R1 in out {_safe_num(r)}\nL1 out 0 {_safe_num(l)}\n" +
                f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n.print tran v(in) v(out)\n.end\n")
    elif kind == "lc_lowpass":
        l = float(circuit["L"]["value"]); c = float(circuit["C"]["value"])
        if not (math.isfinite(l) and l > 0 and math.isfinite(c) and c > 0):
            return ""
        f0 = 1.0 / (2.0 * math.pi * math.sqrt(l * c))
        tstop = max(5.0 / max(f0, 1e-9), 1e-6); tstep = tstop / 200.0
        deck = (head +
                f"V1 in 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n" +
                f"L1 in out {_safe_num(l)}\nC1 out 0 {_safe_num(c)}\n" +
                f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n.print tran v(in) v(out)\n.end\n")
    elif kind == "divider":
        r1 = float(circuit["R1"]["value"]); r2 = float(circuit["R2"]["value"])
        if not (math.isfinite(r1) and r1 > 0 and math.isfinite(r2) and r2 > 0 and math.isfinite(float(vin))):
            return ""
        deck = (head +
                f"V1 in 0 DC {_safe_num(vin)}\nR1 in out {_safe_num(r1)}\nR2 out 0 {_safe_num(r2)}\n.op\n.end\n")
    else:
        return ""
    if _FORBIDDEN_SPICE_RE.search(deck):
        return ""
    return deck


def _failure_kind(text: str) -> str:
    low = text.lower()
    return "convergence" if any(m in low for m in _ABORT_MARKERS) else "failed"


def _ngspice_circuit(tool_path: str, circuit: dict, vin: float = 5.0, step_v: float = 1.0, timeout: float = 60.0):
    """Run a generated passive deck with ngspice. Returns (ok, waveform, log, failure_kind)."""
    netlist = build_passive_netlist(circuit, vin=vin, step_v=step_v)
    if not netlist:
        return False, None, "generated netlist rejected by safety validation", "rejected"
    tmp = tempfile.mkdtemp(prefix="pcb_sentinel_spice_")
    try:
        cir = os.path.join(tmp, "tb.cir")
        log_path = os.path.join(tmp, "ngspice.log")
        with open(cir, "w", encoding="utf-8") as f:
            f.write(netlist)
        rc, so, se = run_tool([tool_path, "-b", "-o", log_path, cir], timeout=timeout)
        log = ""
        if os.path.exists(log_path):
            try:
                log = open(log_path, encoding="utf-8", errors="replace").read()
            except OSError:
                log = ""
        combined = "\n".join(x for x in (log, so, se) if x)
        low = combined.lower()
        aborted = any(m in low for m in _ABORT_MARKERS)
        if rc != 0 or aborted or not log:
            kind = _failure_kind(combined) if (aborted or rc != 0) else "failed"
            if not combined.strip():
                combined = f"ngspice exited with code {rc} and no output"
            return False, None, combined[-1200:], kind
        if circuit.get("type") == "divider":
            m = re.search(r"(?m)^\s*out\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*$", log)
            if not m:
                return False, None, "ngspice operating point produced no v(out) value: " + log[-500:], "failed"
            vout = float(m.group(1))
            return True, {"time": [0.0, 1.0], "signals": {"v(in)": [vin, vin], "v(out)": [vout, vout]}}, log[-400:], ""
        times, vin_vals, vout_vals = [], [], []
        in_table = False
        for line in log.splitlines():
            if re.match(r"\s*Index\s+time\b", line):
                in_table = True
                continue
            if not in_table:
                continue
            parts = line.split()
            if len(parts) < 4:
                continue
            try:
                int(parts[0])
                t = float(parts[1]); vi = float(parts[2]); vo = float(parts[3])
            except ValueError:
                continue
            times.append(t); vin_vals.append(vi); vout_vals.append(vo)
            if len(times) >= 5000:
                break
        if not times:
            return False, None, "ngspice produced no waveform data: " + log[-500:], "failed"
        return True, {"time": times, "signals": {"v(in)": vin_vals, "v(out)": vout_vals}}, log[-400:], ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _analytical_rc_lowpass(circuit: dict, vin: float):
    r = circuit["R"]["value"]
    c = circuit["C"]["value"]
    tau = r * c
    tstop = 5 * tau
    n = 101
    times = [tstop * i / (n - 1) for i in range(n)]
    vout = [vin * (1 - math.exp(-t / tau)) for t in times]
    vin_vals = [vin] * n
    return {"time": times, "signals": {"v(in)": vin_vals, "v(out)": vout}}


@register
class SimulationCheck(Check):
    id = "simulation"
    name = "Virtual electrical validation (passive circuits, ngspice + analytical)"
    category = "simulation"
    critical = False
    evidence_type = ANALYTICALLY_ESTIMATED

    def plan_units(self, ctx):
        if not ctx.sch:
            return 1
        return max(1, len(_extract_passives(ctx)) + 1)

    def run(self, ctx):
        sch = ctx.sch
        if sch is None:
            return self.result(NOT_APPLICABLE, [], "No schematic file in project")
        passives = _extract_passives(ctx)
        circuits = _detect_circuits(passives)
        findings: list[Finding] = []
        waveforms: dict = {}
        ng = ctx.toolchain.get("ngspice", {})
        ng_ok = bool(ng.get("available"))
        vin = float(ctx.options.get("supply_voltage_v", 5.0))
        step_v = float(ctx.options.get("step_voltage_v", 1.0))
        simulated = 0
        estimated = 0
        ng_failed = False
        ng_failures: list[dict] = []
        try:
            timeout = float(ctx.options.get("spice_timeout_s", 60))
        except (TypeError, ValueError):
            timeout = 60.0
        timeout = min(max(timeout, 1.0), 120.0)

        for c in circuits:
            cid = c["id"]
            if c["type"] == "rc_lowpass":
                r, cap = c["R"], c["C"]
                tau = r["value"] * cap["value"]
                fc = 1.0 / (2 * math.pi * tau)
                metrics = {"tau_s": tau, "fc_hz": fc, "R_ohm": r["value"], "C_f": cap["value"]}
                wf = _analytical_rc_lowpass(c, step_v)
                estimated += 1
                waveforms[cid] = {
                    "title": f"RC low-pass {r['ref']}={r['raw']}, {cap['ref']}={cap['raw']} ({c['input']} -> {c['output']})",
                    "source": ANALYTICALLY_ESTIMATED, "evidence_type": ANALYTICALLY_ESTIMATED,
                    "time": wf["time"], "signals": wf["signals"],
                    "metrics": metrics, "assumptions": [f"Step input {step_v} V, source impedance 0 ohm, ideal R and C."],
                }
                findings.append(finding(
                    self.id, f"RC low-pass on {c['output']}: fc = {fc:.1f} Hz, tau = {tau * 1000:.3f} ms",
                    state=PASS, severity=INFO, category="simulation",
                    explanation=f"{r['ref']}={r['raw']} from {c['input']} to {c['output']}, {cap['ref']}={cap['raw']} to ground. Cut-off frequency {fc:.1f} Hz, time constant {tau * 1000:.3f} ms.",
                    why_it_matters="This shows the predicted filter behaviour and settling time.",
                    refs={"circuit": cid, "nets": [c["input"], c["output"]], "refs": [r["ref"], cap["ref"]]},
                    observed=round(fc, 2), unit="Hz",
                    evidence="analytical first-order RC step response",
                    evidence_type=ANALYTICALLY_ESTIMATED, confidence="medium"))
            elif c["type"] == "rc_highpass":
                cap, r = c["C"], c["R"]
                tau = r["value"] * cap["value"]
                fc = 1.0 / (2 * math.pi * tau)
                estimated += 1
                waveforms[cid] = {
                    "title": f"RC high-pass {cap['ref']}={cap['raw']}, {r['ref']}={r['raw']} ({c['input']} -> {c['output']})",
                    "source": ANALYTICALLY_ESTIMATED, "evidence_type": ANALYTICALLY_ESTIMATED,
                    "time": [5 * tau * i / 100 for i in range(101)],
                    "signals": {"v(out)": [step_v * math.exp(-(5 * tau * i / 100) / tau) for i in range(101)]},
                    "metrics": {"tau_s": tau, "fc_hz": fc},
                    "assumptions": [f"Step input {step_v} V, ideal C and R."],
                }
                findings.append(finding(
                    self.id, f"RC high-pass on {c['output']}: fc = {fc:.1f} Hz", state=PASS, severity=INFO,
                    category="simulation",
                    explanation=f"{cap['ref']}={cap['raw']} in series, {r['ref']}={r['raw']} to ground. Cut-off frequency {fc:.1f} Hz.",
                    why_it_matters="This shows the predicted high-pass corner frequency.",
                    refs={"circuit": cid, "nets": [c["input"], c["output"]], "refs": [cap["ref"], r["ref"]]},
                    observed=round(fc, 2), unit="Hz",
                    evidence="analytical first-order RC high-pass response", evidence_type=ANALYTICALLY_ESTIMATED,
                    confidence="medium"))
            elif c["type"] == "rl_lowpass":
                r, l = c["R"], c["L"]
                tau = l["value"] / r["value"]
                fc = r["value"] / (2 * math.pi * l["value"])
                estimated += 1
                waveforms[cid] = {
                    "title": f"RL low-pass {r['ref']}={r['raw']}, {l['ref']}={l['raw']} ({c['input']} -> {c['output']})",
                    "source": ANALYTICALLY_ESTIMATED, "evidence_type": ANALYTICALLY_ESTIMATED,
                    "time": [5 * tau * i / 100 for i in range(101)],
                    "signals": {"v(out)": [step_v * (1 - math.exp(-(5 * tau * i / 100) / tau)) for i in range(101)]},
                    "metrics": {"tau_s": tau, "fc_hz": fc},
                    "assumptions": [f"Step input {step_v} V, ideal R and L."],
                }
                findings.append(finding(
                    self.id, f"RL low-pass on {c['output']}: fc = {fc:.1f} Hz", state=PASS, severity=INFO,
                    category="simulation",
                    explanation=f"{r['ref']}={r['raw']} in series, {l['ref']}={l['raw']} to ground. Cut-off frequency {fc:.1f} Hz.",
                    why_it_matters="This shows the predicted RL filter corner frequency.",
                    refs={"circuit": cid, "nets": [c["input"], c["output"]], "refs": [r["ref"], l["ref"]]},
                    observed=round(fc, 2), unit="Hz",
                    evidence="analytical first-order RL step response", evidence_type=ANALYTICALLY_ESTIMATED,
                    confidence="medium"))
            elif c["type"] == "lc_lowpass":
                l, cap = c["L"], c["C"]
                f0 = 1.0 / (2 * math.pi * math.sqrt(l["value"] * cap["value"]))
                estimated += 1
                waveforms[cid] = {
                    "title": f"LC low-pass {l['ref']}={l['raw']}, {cap['ref']}={cap['raw']} ({c['input']} -> {c['output']})",
                    "source": ANALYTICALLY_ESTIMATED, "evidence_type": ANALYTICALLY_ESTIMATED,
                    "time": [i / 100 * (5 / f0) for i in range(101)],
                    "signals": {"v(out)": [step_v * (1 - math.cos(2 * math.pi * f0 * (i / 100 * (5 / f0)))) for i in range(101)]},
                    "metrics": {"f0_hz": f0},
                    "assumptions": [f"Step input {step_v} V, ideal lossless L and C."],
                }
                findings.append(finding(
                    self.id, f"LC low-pass on {c['output']}: f0 = {f0:.1f} Hz", state=PASS, severity=INFO,
                    category="simulation",
                    explanation=f"{l['ref']}={l['raw']} in series, {cap['ref']}={cap['raw']} to ground. Resonant frequency {f0:.1f} Hz.",
                    why_it_matters="This shows the predicted LC resonance and ringing frequency.",
                    refs={"circuit": cid, "nets": [c["input"], c["output"]], "refs": [l["ref"], cap["ref"]]},
                    observed=round(f0, 2), unit="Hz",
                    evidence="analytical lossless LC resonance", evidence_type=ANALYTICALLY_ESTIMATED,
                    confidence="medium"))
            elif c["type"] == "divider":
                r1, r2 = c["R1"], c["R2"]
                vout = vin * r2["value"] / (r1["value"] + r2["value"])
                estimated += 1
                waveforms[cid] = {
                    "title": f"Voltage divider {r1['ref']}={r1['raw']}, {r2['ref']}={r2['raw']} ({c['input']} -> {c['output']})",
                    "source": ANALYTICALLY_ESTIMATED, "evidence_type": ANALYTICALLY_ESTIMATED,
                    "time": [0.0, 1.0], "signals": {"v(out)": [vout, vout]},
                    "metrics": {"vout_v": vout, "vin_v": vin},
                    "assumptions": [f"DC input {vin} V, no load on {c['output']}."],
                }
                findings.append(finding(
                    self.id, f"Voltage divider on {c['output']}: {vout:.3f} V from {vin:g} V input", state=PASS,
                    severity=INFO, category="simulation",
                    explanation=f"{r1['ref']}={r1['raw']} from {c['input']} to {c['output']}, {r2['ref']}={r2['raw']} to ground. Output {vout:.3f} V with no load.",
                    why_it_matters="This shows the expected DC bias level.",
                    refs={"circuit": cid, "nets": [c["input"], c["output"]], "refs": [r1["ref"], r2["ref"]]},
                    observed=round(vout, 4), expected=round(vin, 4), unit="V",
                    evidence="analytical resistive divider (unloaded)", evidence_type=ANALYTICALLY_ESTIMATED,
                    confidence="high"))
        # Real ngspice run for every detected passive circuit when available.
        if ng_ok:
            for c in circuits:
                cid = c["id"]
                ok, wf, log, kind = _ngspice_circuit(ng["path"], c, vin=vin, step_v=step_v, timeout=timeout)
                w = waveforms.get(cid)
                if ok and wf and w is not None:
                    simulated += 1
                    estimated = max(0, estimated - 1)
                    w["time"] = wf["time"]
                    w["signals"] = wf["signals"]
                    w["source"] = SIMULATED
                    w["evidence_type"] = SIMULATED
                    w["assumptions"] = ["Generated passive testbench, ideal R/C/L values from schematic, no PCB parasitics."]
                    if c["type"] == "divider":
                        w["metrics"]["vout_v"] = wf["signals"]["v(out)"][0]
                    f = next((f for f in reversed(findings) if f.refs.get("circuit") == cid), None)
                    if f is not None:
                        f.evidence = "ngspice operating point simulation" if c["type"] == "divider" else "ngspice transient simulation"
                        f.evidence_type = SIMULATED
                        f.confidence = "high"
                        if c["type"] == "divider":
                            f.observed = round(wf["signals"]["v(out)"][0], 4)
                else:
                    ng_failed = True
                    ng_failures.append({"circuit": cid, "kind": kind, "message": log[:500]})
                    if w is not None:
                        w["simulation_error"] = {"kind": kind, "message": log[:500]}
                    findings.append(finding(
                        self.id, f"ngspice {kind} failure for {cid}", state=BLOCKED, severity=WARNING,
                        category="simulation",
                        explanation=f"ngspice could not complete the generated testbench ({kind}). The analytical estimate is shown instead.",
                        why_it_matters="The SPICE result is unavailable; do not treat the analytical estimate as a simulation result.",
                        refs={"circuit": cid}, evidence=log[:500], confidence="high"))
        # model coverage for active components
        active = [s for s in sch.symbols if not s.is_power and s.ref.upper().startswith(("U", "Q", "D", "T", "M", "IC"))]
        model_text = "\n".join(ctx.project.spice_models.values())
        model_names = set(re.findall(r"(?im)^\s*\.(?:model|subckt)\s+(\S+)", model_text))
        active_with_model = 0
        for s in active:
            candidates = {s.value.strip(), s.lib_id.split(":")[-1], s.ref}
            if any(c and any(c.lower() == mn.lower() for mn in model_names) for c in candidates):
                active_with_model += 1
            else:
                findings.append(finding(
                    self.id, f"No SPICE model for {s.ref} ({s.value or s.lib_id})", state=INCONCLUSIVE,
                    severity=WARNING, category="simulation",
                    explanation=f"No .model or .subckt matching '{s.value}' or '{s.lib_id}' was found in project SPICE files.",
                    why_it_matters="Active circuits cannot be simulated without validated device models; no model is invented.",
                    refs={"ref": s.ref, "x": s.x, "y": s.y},
                    suggested_fix="Add the manufacturer SPICE model to the project and reference it.",
                    repair_tier="C", confidence="high", artifact="schematic", source_line=s.line))
        # ngspice missing -> BLOCKED when there is something to simulate
        if circuits and not ng_ok:
            findings.append(finding(
                self.id, "SPICE simulation not run: ngspice is not installed", state=BLOCKED, severity=WARNING,
                category="simulation",
                explanation=f"{len(circuits)} eligible circuit(s) were found. ngspice was not found, so only analytical estimates were computed.",
                why_it_matters="Analytical estimates use simplified ideal models and do not replace SPICE simulation.",
                evidence=ng.get("note", ""), confidence="high"))
        if not circuits and not active:
            return self.result(NOT_APPLICABLE, [], "No eligible passive circuits or active components found",
                               {"eligible_circuits": 0, "simulated": 0, "analytical": 0,
                                "active_components": 0, "active_with_model": 0}, units=1)
        ctx.cache["waveforms"] = waveforms
        state = aggregate_state(findings, PASS)
        if ng_failed and state == PASS:
            state = BLOCKED
        eligible = len(circuits) + len(active)
        metrics = {
            "eligible_circuits": len(circuits), "simulated": simulated, "analytical": estimated,
            "active_components": len(active), "active_with_model": active_with_model,
            "model_coverage": round(active_with_model / len(active), 3) if active else None,
            "simulation_coverage": round(simulated / len(circuits), 3) if circuits else 0.0,
            "ngspice_available": ng_ok,
            "ngspice_failures": len(ng_failures),
            "ngspice_failure_kinds": sorted({x["kind"] for x in ng_failures}),
            "ngspice_failure_details": ng_failures,
            "spice_timeout_s": timeout,
        }
        msg = f"{len(circuits)} circuit(s): {simulated} simulated with ngspice, {estimated} analytically estimated"
        if ng_failures:
            msg += f"; {len(ng_failures)} ngspice failure(s) ({', '.join(sorted({x['kind'] for x in ng_failures}))})"
        if not ng_ok and circuits:
            msg += "; ngspice missing (SPICE BLOCKED)"
        return self.result(state, findings, msg, metrics, units=max(1, eligible), artifacts=["schematic"])
