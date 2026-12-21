"""ECO draft (F38): draft engineering-change list between two stored runs.

Reads only stored job records and IR summaries. Nothing is edited, approved or applied.
Missing IR data is reported as a warning, never filled in.
"""
from __future__ import annotations

from typing import Any

STATE = "DRAFT"


def _ir(job: dict) -> dict:
    ir = job.get("ir_summary")
    return ir if isinstance(ir, dict) else {}


def _bom_map(job: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for line in _ir(job).get("bom") or []:
        if not isinstance(line, dict):
            continue
        for ref in line.get("refs") or []:
            out[str(ref)] = {
                "value": line.get("value", ""), "footprint": line.get("footprint", ""),
                "mpn": line.get("mpn", ""),
            }
    return out


def _placement_map(job: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in _ir(job).get("placements") or []:
        if isinstance(row, dict) and row.get("ref"):
            out[str(row["ref"])] = {
                "x": row.get("x"), "y": row.get("y"), "rot": row.get("rot"), "side": row.get("side"),
            }
    return out


def _net_set(job: dict) -> set[str]:
    board = _ir(job).get("board") or {}
    return {str(n) for n in (board.get("nets") or []) if n}


def _changed(a: Any, b: Any, tol: float = 1e-3) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) > tol
    return a != b


def build_eco(job_a: dict, job_b: dict, compare: dict | None = None) -> dict:
    """Build a draft ECO between baseline run A and candidate run B."""
    from . import compare as compare_mod

    if compare is None:
        compare = compare_mod.compare_runs(job_a, job_b)
    warnings: list[str] = []
    assumptions = [
        "Draft only: no change is approved, applied or written to any source file.",
        "BOM, placement and net data come from the stored run summaries; missing data is not inferred.",
        "Verification changes come from the stored run comparison.",
    ]
    if not _ir(job_a) or not _ir(job_b):
        warnings.append("One or both runs have no stored IR summary; BOM, placement and net differences may be incomplete.")

    bom_a, bom_b = _bom_map(job_a), _bom_map(job_b)
    bom_added = [{"ref": r, "after": bom_b[r]} for r in sorted(set(bom_b) - set(bom_a))]
    bom_removed = [{"ref": r, "before": bom_a[r]} for r in sorted(set(bom_a) - set(bom_b))]
    bom_changed = []
    for r in sorted(set(bom_a) & set(bom_b)):
        before, after = bom_a[r], bom_b[r]
        fields = {k: {"before": before[k], "after": after[k]} for k in before if before[k] != after[k]}
        if fields:
            bom_changed.append({"ref": r, "fields": fields})

    pl_a, pl_b = _placement_map(job_a), _placement_map(job_b)
    pl_added = [{"ref": r, "after": pl_b[r]} for r in sorted(set(pl_b) - set(pl_a))]
    pl_removed = [{"ref": r, "before": pl_a[r]} for r in sorted(set(pl_a) - set(pl_b))]
    pl_moved = []
    for r in sorted(set(pl_a) & set(pl_b)):
        before, after = pl_a[r], pl_b[r]
        moved = any(_changed(before.get(k), after.get(k)) for k in ("x", "y", "rot", "side"))
        if moved:
            pl_moved.append({"ref": r, "before": before, "after": after})

    nets_a, nets_b = _net_set(job_a), _net_set(job_b)
    net_added = sorted(nets_b - nets_a)
    net_removed = sorted(nets_a - nets_b)
    if not nets_a and not nets_b:
        warnings.append("Neither run has stored board net names; net differences are empty.")

    changes: list[dict] = []

    def add(kind: str, action: str, obj: str, detail: str, before: Any = None, after: Any = None):
        changes.append({
            "id": f"ECO-{len(changes) + 1:03d}", "type": kind, "action": action, "object": obj,
            "detail": detail, "before": before, "after": after,
        })

    for x in bom_added:
        add("bom", "add", x["ref"], f"BOM: add {x['ref']} = {x['after'].get('value', '')} ({x['after'].get('footprint', '')})", None, x["after"])
    for x in bom_removed:
        add("bom", "remove", x["ref"], f"BOM: remove {x['ref']} = {x['before'].get('value', '')} ({x['before'].get('footprint', '')})", x["before"], None)
    for x in bom_changed:
        parts = [f"{k}: {v['before']!r} -> {v['after']!r}" for k, v in x["fields"].items()]
        add("bom", "modify", x["ref"], f"BOM: {x['ref']} " + ", ".join(parts), {k: v["before"] for k, v in x["fields"].items()}, {k: v["after"] for k, v in x["fields"].items()})
    for x in pl_added:
        add("placement", "add", x["ref"], f"Placement: add {x['ref']} at ({x['after'].get('x')}, {x['after'].get('y')})", None, x["after"])
    for x in pl_removed:
        add("placement", "remove", x["ref"], f"Placement: remove {x['ref']}", x["before"], None)
    for x in pl_moved:
        parts = []
        for k in ("x", "y", "rot", "side"):
            if _changed(x["before"].get(k), x["after"].get(k)):
                parts.append(f"{k}: {x['before'].get(k)} -> {x['after'].get(k)}")
        add("placement", "modify", x["ref"], f"Placement: {x['ref']} " + ", ".join(parts), x["before"], x["after"])
    for n in net_added:
        add("net", "add", n, f"Net added: {n}", None, n)
    for n in net_removed:
        add("net", "remove", n, f"Net removed: {n}", n, None)

    ver = {
        "new_findings": compare.get("new_findings", []),
        "resolved_findings": compare.get("resolved_findings", []),
        "worsened_findings": compare.get("worsened_findings", []),
        "improved_findings": compare.get("improved_findings", []),
        "check_state_changes": compare.get("check_state_changes", []),
    }
    for f in ver["new_findings"]:
        add("verification", "add", f.get("check_id", ""), f"New finding: {f.get('title', '')}", None, f.get("state"))
    for f in ver["resolved_findings"]:
        add("verification", "remove", f.get("check_id", ""), f"Resolved finding: {f.get('title', '')}", f.get("state"), None)
    for f in ver["worsened_findings"]:
        after = f.get("after", {})
        before = f.get("before", {})
        add("verification", "modify", after.get("check_id", ""), f"Worsened finding: {after.get('title', '')}", before.get("state"), after.get("state"))
    for c in ver["check_state_changes"]:
        add("verification", "modify", c.get("check_id", ""), f"Check {c.get('check_id')}: {c.get('before')} -> {c.get('after')}", c.get("before"), c.get("after"))

    tr = compare.get("gate_transition", {})
    return {
        "state": STATE,
        "note": "Draft generated from two stored verification runs. It is not an approved change order.",
        "a": {"job_id": job_a.get("id", ""), "gate": job_a.get("gate", "")},
        "b": {"job_id": job_b.get("id", ""), "gate": job_b.get("gate", "")},
        "gate_transition": tr,
        "summary": {
            "total_changes": len(changes),
            "bom_changes": len(bom_added) + len(bom_removed) + len(bom_changed),
            "placement_changes": len(pl_added) + len(pl_removed) + len(pl_moved),
            "net_changes": len(net_added) + len(net_removed),
            "verification_changes": sum(1 for c in changes if c["type"] == "verification"),
        },
        "bom_changes": {"added": bom_added, "removed": bom_removed, "changed": bom_changed},
        "placement_changes": {"added": pl_added, "removed": pl_removed, "moved": pl_moved},
        "net_changes": {"added": net_added, "removed": net_removed},
        "verification_changes": ver,
        "changes": changes,
        "warnings": warnings,
        "assumptions": assumptions,
    }
