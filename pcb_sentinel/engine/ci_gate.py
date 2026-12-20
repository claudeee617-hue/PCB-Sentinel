"""P2.3 - CI release-gate thresholds. Deterministic; never upgrades a result."""
from __future__ import annotations

# --fail-on levels: the run fails CI when its gate is at least this severe.
FAIL_LEVELS = {"never": 99, "hold": 3, "review": 2, "not-approved": 1}
_GATE_RANK = {"HOLD": 3, "REVIEW REQUIRED": 2, "SOFTWARE CHECKS PASSED": 1}


def evaluate(gate: str, fail_on: str = "hold", compare: dict | None = None, fail_on_regression: bool = False) -> dict:
    if fail_on not in FAIL_LEVELS:
        raise ValueError(f"fail_on must be one of {sorted(FAIL_LEVELS)}")
    rank = _GATE_RANK.get(gate, 3)  # unknown / empty gate is treated as the most severe
    reasons = []
    if rank >= FAIL_LEVELS[fail_on]:
        reasons.append(f"gate '{gate or 'unknown'}' meets fail-on threshold '{fail_on}'")
    if fail_on_regression and compare is not None and compare.get("regression"):
        s = compare["summary"]
        reasons.append(f"regression vs baseline: {s['new']} new, {s['worsened']} worsened findings, "
                       f"gate {compare['gate_transition']['before']} -> {compare['gate_transition']['after']}")
    return {"passed": not reasons, "gate": gate, "fail_on": fail_on, "reasons": reasons,
            "exit_code": 0 if not reasons else 2}


def markdown_summary(job: dict, result: dict, compare: dict | None = None) -> str:
    c = job.get("progress", {}).get("finding_counts", {})
    lines = [f"## PCB Sentinel: {'PASSED CI threshold' if result['passed'] else 'FAILED CI threshold'}",
             f"**Release gate:** {job.get('gate', '?')} - {job.get('gate_reason', '')}", "",
             "| FAIL | WARNING | BLOCKED | INCONCLUSIVE |", "|---|---|---|---|",
             f"| {c.get('FAIL', 0)} | {c.get('WARNING', 0)} | {c.get('BLOCKED', 0)} | {c.get('INCONCLUSIVE', 0)} |", ""]
    if compare:
        s = compare["summary"]
        lines += [f"**vs baseline:** {s['new']} new, {s['resolved']} resolved, {s['worsened']} worsened; "
                  f"gate {compare['gate_transition']['before']} -> {compare['gate_transition']['after']}", ""]
    for r in result["reasons"]:
        lines.append(f"- {r}")
    lines.append("\n_Software checks only - not a fabrication approval. BLOCKED / NOT TESTED items are not passes._")
    return "\n".join(lines)
