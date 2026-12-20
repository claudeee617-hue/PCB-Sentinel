"""P2.2 - revision comparison: run A (baseline) vs run B (candidate).

Works on plain job/report dicts (``job["checks"][i]["findings"]``), so it accepts a stored job,
a ``report.json`` or a live ``Job.to_dict()``. Finding ids are random per run, so findings are matched by
a stable fingerprint (check id + title with numbers removed + identifying refs), never by id.
"""
from __future__ import annotations

import json
import re

GATE_RANK = {"": 0, "SOFTWARE CHECKS PASSED": 1, "REVIEW REQUIRED": 2, "HOLD": 3}
STATE_RANK = {"PASS": 0, "NOT_APPLICABLE": 0, "INFO": 0, "WARNING": 1, "INCONCLUSIVE": 1, "UNSUPPORTED": 1,
              "NOT_RUN": 1, "BLOCKED": 2, "FAIL": 3}
SEV_RANK = {"INFO": 0, "WARNING": 1, "ERROR": 2, "CRITICAL": 3}
_COORD_KEYS = {"x", "y", "x1", "y1", "x2", "y2", "line"}


def fingerprint(f: dict) -> str:
    title = re.sub(r"[-+]?\d+(\.\d+)?", "#", str(f.get("title", "")))
    refs = {k: v for k, v in (f.get("refs") or {}).items()
            if k not in _COORD_KEYS and isinstance(v, (str, int, bool))}
    return f"{f.get('check_id', '')}|{title}|{json.dumps(refs, sort_keys=True)}"


def _findings(job: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for c in job.get("checks", []):
        for f in c.get("findings", []):
            fp = fingerprint(f)
            n = 2
            base = fp
            while fp in out:  # identical fingerprints on one run stay distinct
                fp = f"{base}#{n}"
                n += 1
            out[fp] = dict(f, check_name=c.get("name", ""))
    return out


def _brief(f: dict) -> dict:
    return {k: f.get(k) for k in ("id", "check_id", "check_name", "title", "state", "severity", "refs",
                                  "observed", "expected", "unit")}


def _is_issue(f: dict) -> bool:
    return f.get("state") in ("FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE", "UNSUPPORTED")


def _worse(a: dict, b: dict) -> bool:
    if STATE_RANK.get(b.get("state"), 0) > STATE_RANK.get(a.get("state"), 0):
        return True
    if SEV_RANK.get(b.get("severity"), 0) > SEV_RANK.get(a.get("severity"), 0) and _is_issue(b):
        return True
    ao, bo, ex = a.get("observed"), b.get("observed"), b.get("expected")
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (ao, bo, ex)) and _is_issue(b):
        return abs(bo - ex) > abs(ao - ex) * 1.05  # moved >5% further from the expected value
    return False


def _better(a: dict, b: dict) -> bool:
    return (STATE_RANK.get(b.get("state"), 0) < STATE_RANK.get(a.get("state"), 0)
            or SEV_RANK.get(b.get("severity"), 0) < SEV_RANK.get(a.get("severity"), 0))


def compare_runs(a: dict, b: dict) -> dict:
    fa, fb = _findings(a), _findings(b)
    new, resolved, worsened, improved, unchanged = [], [], [], [], []
    for fp, f in fb.items():
        if fp not in fa:
            if _is_issue(f):
                new.append(_brief(f))
            continue
        old = fa[fp]
        if _worse(old, f):
            worsened.append({"before": _brief(old), "after": _brief(f)})
        elif _better(old, f):
            improved.append({"before": _brief(old), "after": _brief(f)})
        elif _is_issue(f):
            unchanged.append(_brief(f))
    for fp, f in fa.items():
        if fp not in fb and _is_issue(f):
            resolved.append(_brief(f))

    ca = {c["check_id"]: c.get("state", "") for c in a.get("checks", [])}
    cb = {c["check_id"]: c.get("state", "") for c in b.get("checks", [])}
    check_changes = [{"check_id": k, "before": ca.get(k, "(absent)"), "after": cb.get(k, "(absent)")}
                     for k in sorted(set(ca) | set(cb)) if ca.get(k) != cb.get(k)]
    newly_missing = [c["check_id"] for c in check_changes
                     if c["after"] in ("BLOCKED", "NOT_RUN", "UNSUPPORTED", "INCONCLUSIVE")
                     and c["before"] not in ("BLOCKED", "NOT_RUN", "UNSUPPORTED", "INCONCLUSIVE")]

    covA, covB = a.get("coverage") or {}, b.get("coverage") or {}
    coverage = {}
    for k in sorted(set(covA) | set(covB)):
        va, vb = covA.get(k), covB.get(k)
        if isinstance(va, (int, float)) or isinstance(vb, (int, float)):
            coverage[k] = {"before": va, "after": vb,
                           "delta": round(vb - va, 4) if isinstance(va, (int, float)) and isinstance(vb, (int, float)) else None}

    ga, gb = a.get("gate", ""), b.get("gate", "")
    if GATE_RANK.get(gb, 0) > GATE_RANK.get(ga, 0):
        direction = "worse"
    elif GATE_RANK.get(gb, 0) < GATE_RANK.get(ga, 0):
        direction = "better"
    else:
        direction = "same"
    regression = bool(new or worsened or newly_missing) or direction == "worse"
    return {
        "a": {"job_id": a.get("id") or a.get("job_id", ""), "gate": ga, "profile": a.get("profile", "")},
        "b": {"job_id": b.get("id") or b.get("job_id", ""), "gate": gb, "profile": b.get("profile", "")},
        "gate_transition": {"before": ga, "after": gb, "direction": direction},
        "summary": {"new": len(new), "resolved": len(resolved), "worsened": len(worsened),
                    "improved": len(improved), "unchanged": len(unchanged)},
        "regression": regression,
        "new_findings": new, "resolved_findings": resolved, "worsened_findings": worsened,
        "improved_findings": improved, "unchanged_findings": unchanged,
        "check_state_changes": check_changes, "newly_missing_inputs": newly_missing,
        "coverage_change": coverage,
        "note": "Findings are matched by check id + title (numbers removed) + identifying refs, not by random finding id. "
                "Geometry/net changes show up as new or resolved findings; a changed design with identical findings is not detected here.",
    }
