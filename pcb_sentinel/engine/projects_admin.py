"""P2.4 - project/session management: rename, history export, retention cleanup, delete, support bundle.

All destructive operations are explicit (no automatic deletion) and ``cleanup`` is a dry run unless told otherwise.
Support bundles contain only what the caller selects: chosen run reports/JSON, version and toolchain info - never
project source files, environment variables or secrets.
"""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path

from .. import __version__
from ..models import now_iso

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SECRET_KEY = re.compile(r"(key|token|secret|password|authorization)", re.I)
FINISHED = ("completed", "failed", "cancelled")


def safe_id(x: str) -> str:
    if not ID_RE.match(x or ""):
        raise ValueError("invalid id")
    return x


def scrub(obj):
    """Recursively blank values whose key looks like a credential."""
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if _SECRET_KEY.search(str(k)) else scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj


def rename_project(store, pid: str, name: str) -> dict:
    name = (name or "").strip()
    if not name or len(name) > 120:
        raise ValueError("name must be 1-120 characters")
    rec = store.get_project(safe_id(pid))
    if not rec:
        raise KeyError(pid)
    rec["name"] = name
    store.save_project(rec)
    return rec


def touch_opened(store, pid: str) -> None:
    rec = store.get_project(pid)
    if rec:
        rec["last_opened_at"] = now_iso()
        store.save_project(rec)


def export_history(store, pid: str) -> dict:
    rec = store.get_project(safe_id(pid))
    if not rec:
        raise KeyError(pid)
    jobs = store.list_jobs(pid)
    return {
        "exported_at": now_iso(), "version": __version__,
        "project": {k: rec.get(k) for k in ("id", "name", "created_at", "zip_name", "zip_sha256", "status", "last_opened_at", "txns")},
        "runs": [{"id": j["id"], "profile": j.get("profile"), "status": j.get("status"), "created_at": j.get("created_at"),
                  "finished_at": j.get("finished_at"), "gate": j.get("gate"), "gate_reason": j.get("gate_reason"),
                  "coverage": j.get("coverage"), "finding_counts": (j.get("progress") or {}).get("finding_counts", {}),
                  "checks": {c["check_id"]: c.get("state") for c in j.get("checks", [])}} for j in reversed(jobs)],
    }


def delete_job(store, data_dir: Path, jid: str) -> bool:
    jid = safe_id(jid)
    if not store.get_job(jid):
        return False
    store.delete_job(jid)
    shutil.rmtree(Path(data_dir) / "jobs" / jid, ignore_errors=True)
    return True


def delete_project(store, data_dir: Path, pid: str) -> dict:
    pid = safe_id(pid)
    if not store.get_project(pid):
        raise KeyError(pid)
    jobs = store.list_jobs(pid)
    for j in jobs:
        delete_job(store, data_dir, j["id"])
    store.delete_project(pid)
    shutil.rmtree(Path(data_dir) / "projects" / pid, ignore_errors=True)
    return {"deleted_project": pid, "deleted_runs": len(jobs)}


def plan_cleanup(store, keep_last: int = 10, max_age_days: float | None = None, project_id: str | None = None) -> list[str]:
    """Finished runs to delete: older than the newest ``keep_last`` per project, and (if given) older than max_age_days."""
    import calendar
    import time
    pids = [project_id] if project_id else [p["id"] for p in store.list_projects()]
    victims: list[str] = []
    for pid in pids:
        finished = [j for j in store.list_jobs(pid) if j.get("status") in FINISHED]  # newest first
        for j in finished[max(0, keep_last):]:
            victims.append(j["id"])
        if max_age_days is not None:
            cutoff = time.time() - max_age_days * 86400
            for j in finished[:max(0, keep_last)]:
                try:
                    ts = calendar.timegm(time.strptime(j.get("created_at", ""), "%Y-%m-%dT%H:%M:%SZ"))
                except ValueError:
                    continue
                if ts < cutoff:
                    victims.append(j["id"])
    return list(dict.fromkeys(victims))


def cleanup(store, data_dir: Path, keep_last: int = 10, max_age_days: float | None = None,
            project_id: str | None = None, dry_run: bool = True) -> dict:
    victims = plan_cleanup(store, keep_last, max_age_days, project_id)
    if not dry_run:
        for jid in victims:
            delete_job(store, data_dir, jid)
    return {"dry_run": dry_run, "runs": victims, "count": len(victims), "keep_last": keep_last, "max_age_days": max_age_days}


def build_support_bundle(store, data_dir: Path, pid: str, job_ids: list[str], out_path: Path, toolchain: dict | None = None) -> Path:
    pid = safe_id(pid)
    rec = store.get_project(pid)
    if not rec:
        raise KeyError(pid)
    if not job_ids:
        raise ValueError("select at least one run to include")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    included = []
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for jid in job_ids:
            jid = safe_id(jid)
            job = store.get_job(jid)
            if not job or job.get("project_id") != pid:
                raise ValueError(f"run {jid} does not belong to this project")
            z.writestr(f"runs/{jid}/job.json", json.dumps(scrub(job), indent=2, default=str))
            rdir = Path(data_dir) / "jobs" / jid / "report"
            for name in ("report.json", "report.html", "findings.csv", "report.pdf"):
                if (rdir / name).exists():
                    z.write(rdir / name, f"runs/{jid}/{name}")
            included.append(jid)
        z.writestr("support_info.json", json.dumps({
            "created_at": now_iso(), "version": __version__, "project": {"id": pid, "name": rec.get("name"), "zip_sha256": rec.get("zip_sha256")},
            "runs": included, "toolchain": scrub(toolchain or {}),
            "excluded": "project source files, environment variables and credentials are never included",
        }, indent=2))
    return out_path
