"""Build safe SPICE testbenches from parsed schematic passives.

Generated netlists never include uploaded .lib/.cir files and never contain a
.control block. Component values are validated as finite positive numbers.
"""
from __future__ import annotations

import math
import re

from .checks.base import CheckContext
from .checks.simulation import _detect_circuits, _extract_passives


def _safe_node(name: str, mapping: dict[str, str]) -> str:
    if not name:
        name = "unnamed"
    if name in mapping:
        return mapping[name]
    s = re.sub(r"[^A-Za-z0-9_.+-]", "_", name)
    if not s or not s[0].isalpha() or s in ("0",):
        s = "n_" + s
    base = s
    i = 2
    while s in mapping.values():
        s = f"{base}_{i}"
        i += 1
    mapping[name] = s
    return s


def _safe_id(value) -> str:
    """Circuit ids come from component references in the uploaded schematic: keep them to one harmless token."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(value))[:60] or "circuit"


_NODE = r"[A-Za-z0-9_.+-]+"
_NUM = r"[0-9.eE+-]+"
_DECK_LINE = re.compile(
    rf"^(\* [ -~]*"                                   # comment, printable ASCII only
    rf"|[VRCL][12] {_NODE} {_NODE} (PULSE\({_NUM} {_NUM} {_NUM} 1n 1n {_NUM} {_NUM}\)|DC {_NUM}|{_NUM})"
    rf"|\.tran {_NUM} {_NUM} 0 {_NUM}"
    rf"|\.op)$"
)


def _deck_is_safe(netlist: str) -> bool:
    """Allow-list check of a finished deck: only the element, .tran/.op and a single closing .end lines we generate."""
    lines = netlist.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or lines[-1] != ".end":
        return False
    return all(_DECK_LINE.match(line) for line in lines[:-1])


def _positive(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return v


def _safe_num(value: float) -> str:
    return f"{value:.12g}"


def build_testbenches(project, options: dict | None = None) -> dict:
    options = dict(options or {})
    ctx = CheckContext(project=project, options=options)
    passives = _extract_passives(ctx)
    circuits = _detect_circuits(passives)
    step_v = _positive(options.get("step_voltage_v", 1.0))
    warnings: list[str] = []
    if step_v is None:
        step_v = 1.0
        warnings.append("Invalid step_voltage_v: using 1.0 V.")
    out: list[dict] = []
    for c in circuits:
        cid = _safe_id(c["id"])
        mapping: dict[str, str] = {}
        nodes = _safe_node(c["input"], mapping), _safe_node(c["output"], mapping)
        inp, outp = nodes[0], nodes[1]
        if inp == outp:
            warnings.append(f"{cid}: input and output nodes collide; skipped.")
            continue
        kind = c["type"]
        try:
            if kind == "rc_lowpass":
                r = _positive(c["R"]["value"]); cap = _positive(c["C"]["value"])
                if r is None or cap is None:
                    warnings.append(f"{cid}: non-positive or invalid R/C value; skipped."); continue
                tau = r * cap
                tstop = max(5 * tau, 1e-6); tstep = tstop / 200.0
                netlist = (
                    f"* PCB Sentinel generated testbench: {cid}\n"
                    f"V1 {inp} 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n"
                    f"R1 {inp} {outp} {_safe_num(r)}\n"
                    f"C1 {outp} 0 {_safe_num(cap)}\n"
                    f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n"
                    ".end\n"
                )
            elif kind == "rc_highpass":
                cap = _positive(c["C"]["value"]); r = _positive(c["R"]["value"])
                if cap is None or r is None:
                    warnings.append(f"{cid}: non-positive or invalid R/C value; skipped."); continue
                tau = r * cap
                tstop = max(5 * tau, 1e-6); tstep = tstop / 200.0
                netlist = (
                    f"* PCB Sentinel generated testbench: {cid}\n"
                    f"V1 {inp} 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n"
                    f"C1 {inp} {outp} {_safe_num(cap)}\n"
                    f"R1 {outp} 0 {_safe_num(r)}\n"
                    f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n"
                    ".end\n"
                )
            elif kind == "rl_lowpass":
                r = _positive(c["R"]["value"]); l = _positive(c["L"]["value"])
                if r is None or l is None:
                    warnings.append(f"{cid}: non-positive or invalid R/L value; skipped."); continue
                tau = l / r
                tstop = max(5 * tau, 1e-6); tstep = tstop / 200.0
                netlist = (
                    f"* PCB Sentinel generated testbench: {cid}\n"
                    f"V1 {inp} 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n"
                    f"R1 {inp} {outp} {_safe_num(r)}\n"
                    f"L1 {outp} 0 {_safe_num(l)}\n"
                    f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n"
                    ".end\n"
                )
            elif kind == "lc_lowpass":
                l = _positive(c["L"]["value"]); cap = _positive(c["C"]["value"])
                if l is None or cap is None:
                    warnings.append(f"{cid}: non-positive or invalid L/C value; skipped."); continue
                f0 = 1.0 / (2 * math.pi * math.sqrt(l * cap))
                tstop = max(5.0 / max(f0, 1e-9), 1e-6); tstep = tstop / 200.0
                netlist = (
                    f"* PCB Sentinel generated testbench: {cid}\n"
                    f"V1 {inp} 0 PULSE(0 {_safe_num(step_v)} 0 1n 1n {_safe_num(tstop)} {_safe_num(2 * tstop)})\n"
                    f"L1 {inp} {outp} {_safe_num(l)}\n"
                    f"C1 {outp} 0 {_safe_num(cap)}\n"
                    f".tran {_safe_num(tstep)} {_safe_num(tstop)} 0 {_safe_num(tstep)}\n"
                    ".end\n"
                )
            elif kind == "divider":
                r1 = _positive(c["R1"]["value"]); r2 = _positive(c["R2"]["value"])
                if r1 is None or r2 is None:
                    warnings.append(f"{cid}: non-positive or invalid R1/R2 value; skipped."); continue
                netlist = (
                    f"* PCB Sentinel generated testbench: {cid}\n"
                    f"V1 {inp} 0 DC {_safe_num(step_v)}\n"
                    f"R1 {inp} {outp} {_safe_num(r1)}\n"
                    f"R2 {outp} 0 {_safe_num(r2)}\n"
                    ".op\n"
                    ".end\n"
                )
            else:
                continue
        except (KeyError, TypeError):
            warnings.append(f"{cid}: missing component data; skipped.")
            continue
        # Safety invariant: generated decks never include .control or uploaded include files, and every line
        # must match what this module generates (an uploaded reference with a newline must not add directives).
        if (".control" in netlist.lower() or ".include" in netlist.lower() or ".lib" in netlist.lower()
                or not _deck_is_safe(netlist)):
            warnings.append(f"{cid}: rejected generated deck with forbidden directives.")
            continue
        out.append({
            "id": cid, "type": kind, "input": c["input"], "output": c["output"],
            "components": sorted({p["ref"] for p in c.values() if isinstance(p, dict) and "ref" in p}),
            "netlist": netlist,
        })
    return {"testbenches": out, "warnings": warnings, "count": len(out)}
