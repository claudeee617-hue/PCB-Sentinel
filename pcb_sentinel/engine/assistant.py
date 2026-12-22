"""P2.1 - optional "Ask Sentinel" contextual assistant (local, free, offline).

Hard rules (kept by construction):
  * OFF by default. Enabled only with PCB_SENTINEL_ASSISTANT=local.
  * Read-only: functions here take a job dict and return text; nothing writes status, gate or repairs.
  * Local mode is deterministic, offline, and needs no key, model, network or paid service.
  * There is no paid/cloud provider mode. Every answer comes from the run's recorded findings.
"""
from __future__ import annotations

import os
import re

DISCLAIMER = ("Explanation only. The deterministic engine decides status and release gate; this assistant cannot "
              "change them, apply repairs or approve fabrication.")
SEV = {"CRITICAL": 0, "ERROR": 1, "WARNING": 2, "INFO": 3}
ISSUE_STATES = ("FAIL", "WARNING")
MISSING_STATES = ("BLOCKED", "INCONCLUSIVE", "NOT_RUN", "UNSUPPORTED")
STARTERS = ["Why is this HOLD?", "What are the first three fixes?", "Explain finding F-…",
            "Which nets are disconnected?", "What evidence is missing?", "Summarize this run for my team."]
MAX_QUESTION_CHARS = 2000


def mode() -> str:
    return "local" if os.environ.get("PCB_SENTINEL_ASSISTANT", "off").strip().lower() == "local" else "off"


def status() -> dict:
    m = mode()
    return {"enabled": m != "off", "mode": m, "starter_prompts": STARTERS,
            "privacy": ("off: nothing runs. local: answers are generated on this machine from the run's findings. "
                        "No network call and no paid service is used."),
            "read_only": True}


def _findings(job: dict) -> list[dict]:
    out = []
    for c in job.get("checks", []):
        for f in c.get("findings", []):
            out.append(dict(f, check_name=c.get("name", "")))
    return out


def _issues(job: dict) -> list[dict]:
    fs = [f for f in _findings(job) if f.get("state") in ISSUE_STATES]
    return sorted(fs, key=lambda f: (SEV.get(f.get("severity", "INFO"), 9), f.get("state") != "FAIL", f.get("check_id", "")))


def _refs(f: dict) -> str:
    r = {k: v for k, v in (f.get("refs") or {}).items() if k not in ("x", "y")}
    return ", ".join(f"{k}={v}" for k, v in r.items())


def _line(f: dict) -> str:
    where = _refs(f)
    return f"[{f.get('id')}] {f.get('severity')} {f.get('state')} - {f.get('title')}" + (f" ({where})" if where else "")


def _result(text: str, refs: list[str], source: str = "local", uncertainty: str = "") -> dict:
    return {"answer": text, "references": refs, "source": source,
            "uncertainty": uncertainty or "Based only on this run's recorded findings and tool states.",
            "disclaimer": DISCLAIMER}


def answer_local(job: dict, question: str) -> dict:
    q = question.lower().strip()
    issues = _issues(job)
    fid = re.search(r"\bF-[0-9a-f]{6,}\b", question, re.I)
    if fid:
        f = next((x for x in _findings(job) if x.get("id", "").lower() == fid.group(0).lower()), None)
        if not f:
            return _result(f"No finding {fid.group(0)} exists in this run.", [], "local")
        parts = [_line(f), f.get("explanation", ""), f"Why it matters: {f.get('why_it_matters', '')}" if f.get("why_it_matters") else "",
                 f"Observed {f.get('observed')} vs expected {f.get('expected')} {f.get('unit', '')}".strip() if f.get("observed") is not None else "",
                 f"Evidence ({f.get('evidence_type')}): {f.get('evidence', '')}", f"Suggested fix: {f.get('suggested_fix', '')}" if f.get("suggested_fix") else "",
                 f"Confidence: {f.get('confidence', '?')}"]
        return _result("\n".join(p for p in parts if p), [f["id"]], "local",
                       "Heuristic finding; verify against the design." if f.get("confidence") in ("low", "medium") else "")
    if "disconnect" in q or "unconnected" in q or "open" in q and "net" in q:
        hits = [f for f in issues if re.search(r"unconnected|open|disconnect|isolated|dangling", f.get("title", ""), re.I)
                or "connect" in f.get("category", "")]
        if not hits:
            return _result("No unconnected/open-net findings are recorded in this run.", [], "local",
                           "Absence of findings is only as good as the connectivity checks that ran; see coverage.")
        return _result("Connectivity problems in this run:\n" + "\n".join(_line(f) for f in hits[:15]), [f["id"] for f in hits[:15]], "local")
    if "missing" in q or "evidence" in q or "not tested" in q or "blocked" in q:
        miss = [c for c in job.get("checks", []) if c.get("state") in MISSING_STATES]
        if not miss:
            return _result("Every selected check produced a result (none BLOCKED, INCONCLUSIVE, NOT_RUN or UNSUPPORTED).", [], "local")
        return _result("Evidence that is missing (these are NOT passes):\n" + "\n".join(
            f"- {c['check_id']} {c.get('name')}: {c['state']} - {c.get('message', '')}" for c in miss), [], "local")
    if "first" in q or "fix" in q or "next" in q:
        top = issues[:3]
        if not top:
            return _result("There are no FAIL/WARNING findings to fix in this run.", [], "local")
        return _result("Fix these first:\n" + "\n".join(f"{i}. {_line(f)}\n   Fix: {f.get('suggested_fix') or 'no automatic suggestion recorded'}"
                                                         for i, f in enumerate(top, 1)), [f["id"] for f in top], "local")
    if "why" in q or "hold" in q or "review" in q or "gate" in q:
        blockers = [f for f in issues if f.get("state") == "FAIL" and f.get("severity") in ("CRITICAL", "ERROR")]
        txt = f"Release gate is {job.get('gate')}. {job.get('gate_reason', '')}"
        if blockers:
            txt += f"\nBlocking findings ({len(blockers)}):\n" + "\n".join(_line(f) for f in blockers[:8])
        return _result(txt, [f["id"] for f in blockers[:8]], "local")
    # default / summary
    c = (job.get("progress") or {}).get("finding_counts", {})
    cov = job.get("coverage") or {}
    txt = (f"Summary: gate {job.get('gate')} ({job.get('profile')} profile). Findings: {c.get('FAIL', 0)} FAIL, {c.get('WARNING', 0)} WARNING, "
           f"{c.get('BLOCKED', 0)} BLOCKED, {c.get('INCONCLUSIVE', 0)} INCONCLUSIVE. "
           + ("Coverage: " + ", ".join(f"{k}={v}" for k, v in cov.items() if isinstance(v, (int, float))) + ". " if cov else "")
           + "Top issues:\n" + "\n".join(_line(f) for f in issues[:3]))
    return _result(txt, [f["id"] for f in issues[:3]], "local")


def ask(job: dict, question: str) -> dict:
    if mode() == "off":
        raise PermissionError("Ask Sentinel is off. Set PCB_SENTINEL_ASSISTANT=local to enable the offline assistant.")
    if not question.strip():
        raise ValueError("question is empty")
    if len(question) > MAX_QUESTION_CHARS:
        raise ValueError(f"question is too long (limit {MAX_QUESTION_CHARS} characters)")
    return answer_local(job, question)
