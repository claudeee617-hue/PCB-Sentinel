"""The one place that builds SPICE decks PCB Sentinel generates itself.

Every deck here is built from parsed schematic values only: finite positive
component values, an ASCII-only comment, and a strict per-line allow-list.
Uploaded netlist text, .control blocks, .include and .lib are never copied.
"""
from __future__ import annotations

import math
import re

#: Directives that must never appear in a generated deck.
FORBIDDEN = re.compile(r"(?im)^\s*\.(control|endc|include|inc|lib|subckt|ends)\b")

_NODE = r"[A-Za-z0-9_.+-]+"
_NUM = r"[0-9.eE+-]+"
_ALLOWED_LINE = re.compile(
    rf"(\* [ -~]*"                                                     # comment, printable ASCII only
    rf"|[VRCL][12] {_NODE} {_NODE} (PULSE\({_NUM} {_NUM} {_NUM} 1n 1n {_NUM} {_NUM}\)|DC {_NUM}|AC {_NUM}|{_NUM})"
    rf"|\.tran {_NUM} {_NUM} 0 {_NUM}"
    rf"|\.op"
    rf"|\.print (?:tran v\(in\) v\(out\)|op v\(out\)))$"
)

_MAX_ID = 60


def safe_id(value) -> str:
    """Keep component/circuit references from the uploaded schematic to one harmless token."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(value))[:_MAX_ID] or "circuit"


def positive(value) -> float | None:
    """Return value as a finite positive float, or None."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    return v


def safe_num(value: float) -> str:
    """Format a number for a deck; reject non-finite or negative values."""
    v = float(value)
    if not math.isfinite(v) or v < 0:
        raise ValueError("SPICE value must be finite and non-negative")
    return f"{v:.12g}"


def deck_is_safe(netlist: str) -> bool:
    """Allow-list check of a finished deck: only lines this module generates, closed by one .end."""
    lines = netlist.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or lines[-1] != ".end":
        return False
    return all(_ALLOWED_LINE.match(line) for line in lines[:-1])


def _finite(value) -> float | None:
    return positive(value)


def passive_deck(circuit: dict, vin: float = 5.0, step_v: float = 1.0) -> str:
    """Build a self-contained deck for a detected passive circuit.

    Returns "" when the circuit type is unsupported, a value is not finite and
    positive, or the finished deck fails the safety checks.
    """
    cid = safe_id(circuit.get("id", "circuit"))
    kind = circuit.get("type")
    head = f"* PCB Sentinel generated passive testbench: {cid}\n"
    try:
        if kind in ("rc_lowpass", "rc_highpass"):
            r = _finite(circuit["R"]["value"])
            c = _finite(circuit["C"]["value"])
            if r is None or c is None:
                return ""
            tau = r * c
            tstop = max(5.0 * tau, 1e-6)
            tstep = tstop / 200.0
            src = f"V1 in 0 PULSE(0 {safe_num(step_v)} 0 1n 1n {safe_num(tstop)} {safe_num(2 * tstop)})\n"
            body = (f"R1 in out {safe_num(r)}\nC1 out 0 {safe_num(c)}\n"
                    if kind == "rc_lowpass" else
                    f"C1 in out {safe_num(c)}\nR1 out 0 {safe_num(r)}\n")
            deck = head + src + body + f".tran {safe_num(tstep)} {safe_num(tstop)} 0 {safe_num(tstep)}\n.print tran v(in) v(out)\n.end\n"
        elif kind == "rl_lowpass":
            r = _finite(circuit["R"]["value"])
            l = _finite(circuit["L"]["value"])
            if r is None or l is None:
                return ""
            tau = l / r
            tstop = max(5.0 * tau, 1e-6)
            tstep = tstop / 200.0
            deck = (head +
                    f"V1 in 0 PULSE(0 {safe_num(step_v)} 0 1n 1n {safe_num(tstop)} {safe_num(2 * tstop)})\n" +
                    f"R1 in out {safe_num(r)}\nL1 out 0 {safe_num(l)}\n" +
                    f".tran {safe_num(tstep)} {safe_num(tstop)} 0 {safe_num(tstep)}\n.print tran v(in) v(out)\n.end\n")
        elif kind == "lc_lowpass":
            l = _finite(circuit["L"]["value"])
            c = _finite(circuit["C"]["value"])
            if l is None or c is None:
                return ""
            f0 = 1.0 / (2.0 * math.pi * math.sqrt(l * c))
            tstop = max(5.0 / max(f0, 1e-9), 1e-6)
            tstep = tstop / 200.0
            deck = (head +
                    f"V1 in 0 PULSE(0 {safe_num(step_v)} 0 1n 1n {safe_num(tstop)} {safe_num(2 * tstop)})\n" +
                    f"L1 in out {safe_num(l)}\nC1 out 0 {safe_num(c)}\n" +
                    f".tran {safe_num(tstep)} {safe_num(tstop)} 0 {safe_num(tstep)}\n.print tran v(in) v(out)\n.end\n")
        elif kind == "divider":
            r1 = _finite(circuit["R1"]["value"])
            r2 = _finite(circuit["R2"]["value"])
            if r1 is None or r2 is None or not math.isfinite(float(vin)):
                return ""
            deck = (head +
                    f"V1 in 0 DC {safe_num(vin)}\nR1 in out {safe_num(r1)}\nR2 out 0 {safe_num(r2)}\n.op\n.end\n")
        else:
            return ""
    except (KeyError, TypeError):
        return ""
    if FORBIDDEN.search(deck) or not deck_is_safe(deck):
        return ""
    return deck
