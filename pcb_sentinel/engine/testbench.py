"""Build safe SPICE testbenches from parsed schematic passives.

Deck generation and safety checks live in ``engine/deck.py``; this module only
picks circuits from the parsed project and reports what it skipped.
"""
from __future__ import annotations

from . import deck as deck_mod
from .checks.base import CheckContext
from .checks.simulation import _detect_circuits, _extract_passives

#: Kept as a module attribute: existing callers and tests use these names.
_deck_is_safe = deck_mod.deck_is_safe
_safe_id = deck_mod.safe_id


def build_testbenches(project, options: dict | None = None) -> dict:
    options = dict(options or {})
    ctx = CheckContext(project=project, options=options)
    passives = _extract_passives(ctx)
    circuits = _detect_circuits(passives)
    step_v = deck_mod.positive(options.get("step_voltage_v", 1.0))
    warnings: list[str] = []
    if step_v is None:
        step_v = 1.0
        warnings.append("Invalid step_voltage_v: using 1.0 V.")
    out: list[dict] = []
    for c in circuits:
        cid = deck_mod.safe_id(c["id"])
        netlist = deck_mod.passive_deck(c, step_v=step_v)
        if not netlist:
            warnings.append(f"{cid}: unsupported topology, invalid value or unsafe deck; skipped.")
            continue
        out.append({
            "id": cid, "type": c["type"], "input": c["input"], "output": c["output"],
            "components": sorted({p["ref"] for p in c.values() if isinstance(p, dict) and "ref" in p}),
            "netlist": netlist,
        })
    return {"testbenches": out, "warnings": warnings, "count": len(out)}
