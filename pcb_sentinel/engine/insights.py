"""Freebuff-owned deterministic insight helpers for PCB Sentinel v2.

These helpers turn an already completed verification job into searchable
evidence, a structured review, generated documentation, benchmark metrics and
a digital engineering passport. They never change verification status and they
never claim a board will work.
"""

from __future__ import annotations

from typing import Any

from .. import __version__


def _job(job: dict) -> dict:
    return job or {}


def _checks(job: dict) -> list[dict]:
    return list(job.get("checks") or [])


def _findings(job: dict) -> list[dict]:
    out: list[dict] = []
    for c in _checks(job):
        for f in c.get("findings", []) or []:
            d = dict(f)
            d.setdefault("check_name", c.get("name", ""))
            out.append(d)
    return out


def search_project(job: dict, query: str, limit: int = 50) -> list[dict]:
    """Deterministic local search over findings and IR references."""
    q = (query or "").strip().lower()
    if not q:
        return []
    out: list[dict] = []
    seen: set[str] = set()

    def add(item: dict) -> None:
        key = item.get("id") or str(item)
        if key in seen:
            return
        seen.add(key)
        if len(out) < limit:
            out.append(item)

    for f in _findings(job):
        haystack = " ".join(str(f.get(k, "")) for k in ("title", "explanation", "evidence", "category", "check_id"))
        refs = f.get("refs") or {}
        haystack += " " + " ".join(f"{k}={v}" for k, v in refs.items() if not isinstance(v, (list, dict)))
        if q in haystack.lower():
            add({
                "id": f.get("id", ""),
                "type": "finding",
                "title": f.get("title", ""),
                "state": f.get("state", ""),
                "severity": f.get("severity", ""),
                "check_id": f.get("check_id", ""),
                "evidence": f.get("evidence", ""),
                "refs": refs,
                "source_file": f.get("source_file", ""),
                "source_line": f.get("source_line"),
            })

    ir = job.get("ir_summary") or {}
    board = ir.get("board") or {}
    for net in board.get("nets", []) or []:
        if q in str(net).lower():
            add({"id": f"net:{net}", "type": "net", "title": net, "refs": {"net": net}})
    for fp in board.get("footprints", []) or []:
        ref = fp.get("ref", "")
        if q in ref.lower() or q in str(fp.get("value", "")).lower() or q in str(fp.get("fp_name", "")).lower():
            add({"id": f"footprint:{ref}", "type": "footprint", "title": ref,
                 "refs": {"ref": ref, "x": fp.get("x"), "y": fp.get("y"), "layer": fp.get("layer")}})
    for tr in board.get("tracks", []) or []:
        net = tr.get("net", "")
        if q in str(net).lower():
            add({"id": f"track:{tr.get('line')}", "type": "track", "title": f"track on {tr.get('layer')}",
                 "refs": {"net": net, "layer": tr.get("layer"), "line": tr.get("line")}})
    for via in board.get("vias", []) or []:
        if q in str(via.get("net", "")).lower():
            add({"id": f"via:{via.get('x')},{via.get('y')}", "type": "via", "title": "via",
                 "refs": {"x": via.get("x"), "y": via.get("y"), "net": via.get("net")}})
    sch = ir.get("schematic") or {}
    for sym in sch.get("symbols", []) or []:
        ref = sym.get("ref", "")
        if q in ref.lower() or q in str(sym.get("value", "")).lower() or q in str(sym.get("lib_id", "")).lower():
            add({"id": f"symbol:{ref}", "type": "symbol", "title": ref,
                 "refs": {"ref": ref, "value": sym.get("value"), "footprint": sym.get("footprint")}})
    return out[:limit]


def design_review(job: dict) -> dict:
    """Structured, evidence-grounded review. Facts are observed; suggestions are advisory."""
    findings = _findings(job)
    checks = _checks(job)
    gate = job.get("gate", "")
    gate_reason = job.get("gate_reason", "")
    coverage = job.get("coverage") or {}
    facts: list[str] = []
    facts.append(f"Release gate: {gate}" + (f" ({gate_reason})" if gate_reason else ""))
    facts.append(f"Checks: {len(checks)} selected, {sum(1 for c in checks if c.get('state') in ('PASS', 'FAIL', 'WARNING'))} ran to a conclusion.")
    facts.append(f"Findings: {len(findings)} total.")
    by_state: dict[str, int] = {}
    for f in findings:
        by_state[f.get("state", "")] = by_state.get(f.get("state", ""), 0) + 1
    facts.append("Finding states: " + ", ".join(f"{k}={v}" for k, v in sorted(by_state.items()) if v))
    facts.append("Coverage: " + ", ".join(f"{k}={v}" for k, v in coverage.items() if v is not None))

    inferences: list[str] = []
    blocked = [c for c in checks if c.get("state") in ("BLOCKED", "UNSUPPORTED", "INCONCLUSIVE", "NOT_RUN")]
    if blocked:
        inferences.append(f"{len(blocked)} check(s) did not reach a conclusion, so coverage is incomplete.")
    high = [f for f in findings if f.get("severity") in ("CRITICAL", "ERROR") and f.get("state") == "FAIL"]
    if high:
        inferences.append(f"{len(high)} critical/error failure finding(s) keep the release gate on HOLD.")
    unrouted = [f for f in findings if "unrouted" in str(f.get("title", "")).lower() or "open connection" in str(f.get("title", "")).lower()]
    if unrouted:
        inferences.append(f"{len(unrouted)} connectivity gap(s) need routing or net assignment.")
    repairable = [f for f in findings if f.get("repair_action") or f.get("repair_tier") in ("A", "B", "C")]
    if repairable:
        inferences.append(f"{len(repairable)} finding(s) have a deterministic repair suggestion.")

    suggestions: list[dict] = []
    seen_s: set[str] = set()
    for f in findings:
        fix = (f.get("suggested_fix") or "").strip()
        if fix and fix not in seen_s:
            seen_s.add(fix)
            suggestions.append({"finding_id": f.get("id", ""), "title": f.get("title", ""), "suggested_fix": fix,
                                "repair_tier": f.get("repair_tier", ""), "repair_action": f.get("repair_action", "")})
    suggestions = suggestions[:40]

    missing_evidence: list[str] = []
    for c in blocked:
        missing_evidence.append(f"{c.get('check_id')}: {c.get('state')} - {c.get('message', '')}")
    for f in findings:
        if not (f.get("evidence") or f.get("source_file")):
            missing_evidence.append(f"Finding {f.get('id', '')} has no evidence or source reference.")
    missing_evidence = missing_evidence[:60]

    return {
        "facts": facts,
        "inferences": inferences,
        "suggestions": suggestions,
        "missing_evidence": missing_evidence,
        "limits": [
            "This review is deterministic and advisory. It does not approve fabrication.",
            "AI cannot alter verification status; only recorded evidence can.",
        ],
    }


def generate_documentation(job: dict, project: dict | None = None) -> str:
    """Generate a Markdown design/verification document from job data."""
    job = _job(job)
    project = project or {}
    lines: list[str] = []
    lines.append(f"# PCB Sentinel design review - {project.get('name') or job.get('project_id', '')}")
    lines.append("")
    lines.append("- Version: PCB Sentinel " + str(job.get("version") or __version__))
    lines.append(f"- Job: {job.get('id', '')}")
    lines.append(f"- Profile: {job.get('profile', '')}")
    lines.append(f"- Manufacturer profile: {(job.get('options') or {}).get('manufacturer', '')}")
    lines.append(f"- Release gate: {job.get('gate', '')}")
    if job.get("gate_reason"):
        lines.append(f"- Gate reason: {job.get('gate_reason', '')}")
    lines.append(f"- Created: {job.get('created_at', '')}")
    lines.append(f"- Finished: {job.get('finished_at', '')}")
    lines.append("")

    lines.append("## Verification summary")
    lines.append("")
    lines.append("| Check | State | Findings | Message |")
    lines.append("| --- | --- | --- | --- |")
    for c in _checks(job):
        lines.append(f"| {c.get('check_id', '')} | {c.get('state', '')} | {len(c.get('findings', []) or [])} | {c.get('message', '')} |")
    lines.append("")

    lines.append("## Findings")
    lines.append("")
    findings = _findings(job)
    if not findings:
        lines.append("No findings recorded.")
    else:
        for f in findings:
            lines.append(f"### {f.get('title', '')}")
            lines.append(f"- ID: `{f.get('id', '')}`")
            lines.append(f"- State: {f.get('state', '')}; severity: {f.get('severity', '')}; category: {f.get('category', '')}")
            lines.append(f"- Check: {f.get('check_id', '')} ({f.get('check_name', '')})")
            if f.get("explanation"):
                lines.append(f"- Explanation: {f.get('explanation', '')}")
            if f.get("evidence"):
                lines.append(f"- Evidence: {f.get('evidence', '')}")
            if f.get("suggested_fix"):
                lines.append(f"- Suggested fix: {f.get('suggested_fix', '')}")
            if f.get("source_file") or f.get("source_line") is not None:
                lines.append(f"- Source: {f.get('source_file', '')}:{f.get('source_line', '')}")
            lines.append("")

    ir = job.get("ir_summary") or {}
    sch = ir.get("schematic") or {}
    if sch:
        lines.append("## Net table")
        lines.append("")
        lines.append("| Net | Pins |")
        lines.append("| --- | --- |")
        for net, pins in (sch.get("nets") or {}).items():
            lines.append(f"| {net} | {', '.join(pins)} |")
        lines.append("")
        lines.append("## Component table")
        lines.append("")
        lines.append("| Ref | Value | Footprint |")
        lines.append("| --- | --- | --- |")
        for sym in sch.get("symbols", []) or []:
            if sym.get("is_power"):
                continue
            lines.append(f"| {sym.get('ref', '')} | {sym.get('value', '')} | {sym.get('footprint', '')} |")
        lines.append("")

    board = ir.get("board") or {}
    if board.get("bom") is None and (ir.get("bom") or []):
        bom = ir.get("bom") or []
    else:
        bom = ir.get("bom") or []
    if bom:
        lines.append("## BOM summary")
        lines.append("")
        lines.append("| Refs | Value | Footprint | MPN | Qty |")
        lines.append("| --- | --- | --- | --- | --- |")
        for b in bom:
            lines.append(f"| {', '.join(b.get('refs', []))} | {b.get('value', '')} | {b.get('footprint', '')} | {b.get('mpn', '')} | {b.get('qty', '')} |")
        lines.append("")

    lines.append("## Coverage")
    lines.append("")
    for k, v in (job.get("coverage") or {}).items():
        lines.append(f"- {k}: {v}")
    lines.append("")

    lines.append("## Repair transactions")
    lines.append("")
    txns = job.get("repair_txns") or []
    if not txns:
        lines.append("None.")
    else:
        for t in txns:
            lines.append(f"- {t.get('id', '')}: {t.get('status', '')} ({t.get('timestamp', '')})")
    lines.append("")

    lines.append("## Test plan")
    lines.append("")
    lines.append("- Re-run the selected profile after every repair.")
    lines.append("- Confirm no FAIL becomes PASS without evidence.")
    lines.append("- Keep native ERC/DRC BLOCKED when KiCad 8+ is unavailable.")
    lines.append("- Retain report hashes and input hashes in the evidence bundle.")
    lines.append("")

    lines.append("## Limitations")
    lines.append("")
    lines.append("- Software checks do not guarantee first-time physical operation.")
    lines.append("- Missing tools, models or inputs remain BLOCKED/NOT_TESTED/INCONCLUSIVE.")
    lines.append("- Estimates are analytically estimated, not measured.")
    lines.append("")
    return "\n".join(lines)


def benchmark(job: dict) -> dict:
    """Transparent coverage and quality metrics. No opaque score."""
    job = _job(job)
    checks = _checks(job)
    findings = _findings(job)
    coverage = job.get("coverage") or {}
    ran_states = {"PASS", "FAIL", "WARNING"}
    ran = sum(1 for c in checks if c.get("state") in ran_states)
    total = len(checks) or 1
    by_state: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for f in findings:
        by_state[f.get("state", "")] = by_state.get(f.get("state", ""), 0) + 1
        by_severity[f.get("severity", "")] = by_severity.get(f.get("severity", ""), 0) + 1
    evidence_count = sum(1 for f in findings if (f.get("evidence") or f.get("source_file")))
    unresolved = sum(1 for f in findings if f.get("state") in ("FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE"))
    return {
        "metrics": {
            "checks_selected": len(checks),
            "checks_ran": ran,
            "rule_coverage": round(ran / total, 4),
            "net_connectivity_coverage": coverage.get("net_connectivity_coverage"),
            "route_geometry_coverage": coverage.get("route_geometry_coverage"),
            "simulation_coverage": coverage.get("simulation_coverage"),
            "model_coverage": coverage.get("model_coverage"),
            "findings_total": len(findings),
            "findings_by_state": by_state,
            "findings_by_severity": by_severity,
            "unresolved_findings": unresolved,
            "findings_with_evidence": evidence_count,
            "evidence_completeness": round(evidence_count / len(findings), 4) if findings else 1.0,
            "repair_options": len(job.get("repair_plan") or []),
            "repair_transactions": len(job.get("repair_txns") or []),
        },
        "formulas": {
            "rule_coverage": "checks that reached PASS/FAIL/WARNING divided by selected checks",
            "evidence_completeness": "findings with evidence or source reference divided by total findings",
            "unresolved_findings": "findings in FAIL, WARNING, BLOCKED or INCONCLUSIVE state",
        },
        "note": "These are coverage ratios and counts, not a probability that the board works.",
    }


def digital_passport(job: dict, project: dict | None = None, toolchain: dict | None = None) -> dict:
    """Build a revision-oriented digital passport from job and project data."""
    job = _job(job)
    project = project or {}
    toolchain = toolchain or job.get("toolchain") or {}
    findings = _findings(job)
    excluded = [f for f in findings if f.get("state") == "EXCLUDED"]
    return {
        "product": "PCB Sentinel",
        "version": __version__,
        "project": {
            "id": project.get("id", job.get("project_id", "")),
            "name": project.get("name", ""),
            "zip_name": project.get("zip_name", ""),
            "zip_sha256": project.get("zip_sha256", ""),
        },
        "revision": {
            "job_id": job.get("id", ""),
            "profile": job.get("profile", ""),
            "created_at": job.get("created_at", ""),
            "finished_at": job.get("finished_at", ""),
            "input_hashes": job.get("input_hashes", {}),
            "report_hashes": job.get("report_hashes", {}),
        },
        "tools": toolchain,
        "manufacturer_profile": (job.get("options") or {}).get("manufacturer", ""),
        "results": {
            "gate": job.get("gate", ""),
            "gate_reason": job.get("gate_reason", ""),
            "coverage": job.get("coverage", {}),
            "checks": [{"check_id": c.get("check_id"), "state": c.get("state"), "findings": len(c.get("findings", []) or [])}
                       for c in _checks(job)],
        },
        "evidence": {
            "findings": len(findings),
            "report_hashes": job.get("report_hashes", {}),
            "input_hashes": job.get("input_hashes", {}),
        },
        "waivers": [{"id": f.get("id"), "title": f.get("title")} for f in excluded],
        "approvals": job.get("repair_txns", []),
        "limitations": [
            "Software verification does not guarantee first-time physical operation.",
            "Missing tools or models remain BLOCKED or NOT_TESTED.",
            "Estimates are analytical and not physical measurements.",
        ],
    }
