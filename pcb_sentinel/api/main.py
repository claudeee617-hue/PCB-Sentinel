"""FastAPI application: local-first API and dashboard server."""
from __future__ import annotations

import asyncio
import time
import json
import os
import re
import shutil
import threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__, datasheet as datasheet_mod
from ..engine import adapters as adapters_mod
from ..engine import assistant as assistant_mod
from ..engine import bundle as bundle_mod
from ..engine import compare as compare_mod
from ..engine import congestion as congestion_mod
from ..engine import eco as eco_mod
from ..engine import panel as panel_mod
from ..engine import projects_admin as admin_mod
from ..engine import release as release_mod
from ..engine import repair as repair_mod
from ..engine import testbench as testbench_mod
from ..engine import specialists as specialists_mod
from ..engine import toolkit as toolkit_mod
from ..engine import reports as reports_mod
from ..engine.checks import REGISTRY
from ..engine.orchestrator import (
    STAGES, build_ir_summary, run_job,
)
from ..engine.profiles import MANUFACTURER_PROFILES, PROFILES, DEFAULT_MANUFACTURER
from ..engine import insights as insights_mod
from .. import profiles_store
from ..intake import (
    ArchiveRejected, build_manifest, discover_candidates, extract_zip_safe, inspect_zip, sha256_file,
)
from ..models import Job, new_id, now_iso
from ..parsers import load_project
from ..security import HourlyLimit, LeaseLimit, build_security_headers, check_request, dir_size_bytes
from ..store import Store, job_from_dict
from ..tools import detect_toolchain, run_toolchain_self_test

DATA_DIR = Path(os.environ.get("PCB_SENTINEL_DATA", Path.cwd() / "data")).resolve()
STORE = Store(DATA_DIR)
RUNNING: dict[str, dict] = {}
RUNNING_LOCK = threading.Lock()

MAX_CONCURRENT_JOBS = max(1, int(os.environ.get("PCB_SENTINEL_MAX_CONCURRENT_JOBS", "2")))
MAX_QUEUED_JOBS = max(0, int(os.environ.get("PCB_SENTINEL_MAX_QUEUED_JOBS", "8")))
JOB_SEMAPHORE = threading.Semaphore(MAX_CONCURRENT_JOBS)
QUEUED_COUNT = {"n": 0}
QUEUED_LOCK = threading.Lock()

IMPORT_LIMIT = HourlyLimit("PCB_SENTINEL_MAX_IMPORTS_PER_HOUR", 60)
JOB_LIMIT = HourlyLimit("PCB_SENTINEL_MAX_JOBS_PER_HOUR", 120)
STREAM_MAX_SECONDS = 900.0  # hard lifetime of one event stream; the dashboard reconnects or polls
STREAMS = LeaseLimit("PCB_SENTINEL_MAX_STREAMS", 20, "PCB_SENTINEL_MAX_STREAMS_PER_JOB", 4, ttl_s=STREAM_MAX_SECONDS + 30)


TESTBENCH_LIMIT = HourlyLimit("PCB_SENTINEL_MAX_TESTBENCHES_PER_HOUR", 120)
TOOLCHAIN_SELF_TEST_LIMIT = HourlyLimit("PCB_SENTINEL_MAX_TOOLCHAIN_SELF_TESTS_PER_HOUR", 20)


DATASHEET_LIMIT = HourlyLimit("PCB_SENTINEL_MAX_DATASHEET_UPLOADS_PER_HOUR", 60)
MAX_DATA_BYTES = int(float(os.environ.get("PCB_SENTINEL_MAX_DATA_MB", "10240")) * 1024 * 1024)
MAX_OPTIONS_BYTES = 64 * 1024


def _rate_limited(limit: HourlyLimit, what: str) -> None:
    wait = limit.take()
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many {what} in the last hour; try again later.",
                            headers={"Retry-After": str(int(wait))})


def _allowed_origins() -> list[str]:
    raw = os.environ.get("PCB_SENTINEL_CORS_ORIGINS", "")
    out: list[str] = []
    if raw.strip():
        out.extend(o.strip() for o in raw.split(",") if o.strip())
    # Local-first defaults: same machine, common dev ports.
    for host in ("localhost", "127.0.0.1"):
        for port in ("", "3000", "5173", "8000", "8080"):
            origin = f"http://{host}" + (f":{port}" if port else "")
            if origin not in out:
                out.append(origin)
    return out


app = FastAPI(title="PCB Sentinel", version=__version__)
app.add_middleware(
    CORSMiddleware, allow_origins=_allowed_origins(), allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
)


_HEADERS_CACHE: tuple[int, dict[str, str]] | None = None


def _security_headers() -> dict[str, str]:
    """Hardening headers; recomputed when the built index.html changes (its inline script hashes go into the CSP)."""
    global _HEADERS_CACHE
    index = _DIST / "index.html"
    try:
        stamp = index.stat().st_mtime_ns
    except OSError:
        stamp = -1
    if _HEADERS_CACHE is None or _HEADERS_CACHE[0] != stamp:
        html = index.read_text(encoding="utf-8", errors="replace") if stamp != -1 else None
        _HEADERS_CACHE = (stamp, build_security_headers(html))
    return _HEADERS_CACHE[1]


@app.middleware("http")
async def network_guard(request: Request, call_next):
    refusal = check_request(request.method, request.url.path, request.headers, _allowed_origins())
    if refusal:
        status, detail = refusal
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else {}
        response = JSONResponse(status_code=status, content={"detail": detail}, headers=headers)
    else:
        response = await call_next(request)
    for name, value in _security_headers().items():
        response.headers.setdefault(name, value)
    return response


def _project_dir(pid: str) -> Path:
    return DATA_DIR / "projects" / pid


def _job_dir(jid: str) -> Path:
    return DATA_DIR / "jobs" / jid


def _project_summary(rec: dict) -> dict:
    cand = rec.get("selected_candidate") or {}
    return {
        "id": rec["id"], "name": rec["name"], "created_at": rec["created_at"],
        "status": rec["status"], "zip_name": rec.get("zip_name", ""),
        "zip_sha256": rec.get("zip_sha256", ""), "files": len(rec.get("manifest", [])),
        "selected_candidate": cand.get("name", ""), "working_dir": rec.get("working_dir", ""),
        "import": rec.get("import", {}), "last_opened_at": rec.get("last_opened_at", ""),
    }


def _job_summary(job: dict) -> dict:
    return {
        "id": job["id"], "project_id": job["project_id"], "profile": job["profile"],
        "status": job["status"], "created_at": job["created_at"], "finished_at": job.get("finished_at", ""),
        "gate": job.get("gate", ""), "gate_reason": job.get("gate_reason", ""),
        "progress": job.get("progress", {}), "coverage": job.get("coverage", {}),
        "checks": [{"check_id": c["check_id"], "name": c["name"], "state": c["state"],
                    "findings": len(c.get("findings", [])), "message": c.get("message", "")}
                   for c in job.get("checks", [])],
        "repair_plan_count": len(job.get("repair_plan", [])),
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "product": "PCB Sentinel", "version": __version__, "time": now_iso()}


@app.get("/api/toolchain")
def toolchain():
    return detect_toolchain()


@app.post("/api/toolchain/self-test")
async def toolchain_self_test():
    _rate_limited(TOOLCHAIN_SELF_TEST_LIMIT, "toolchain self-tests")
    return await run_in_threadpool(run_toolchain_self_test)


@app.get("/api/queue")
def queue_status():
    with RUNNING_LOCK:
        running = [jid for jid, e in RUNNING.items() if e.get("thread") is not None and getattr(e["thread"], "is_alive", lambda: False)()]
    with QUEUED_LOCK:
        queued = QUEUED_COUNT["n"]
    return {"max_concurrent": MAX_CONCURRENT_JOBS, "max_queued": MAX_QUEUED_JOBS,
            "running": len(running), "running_ids": running, "queued": queued}


@app.get("/api/profiles")
def profiles():
    return {
        "profiles": {k: {"description": v["description"], "checks": v["checks"]} for k, v in PROFILES.items()},
        "manufacturers": profiles_store.all_profiles(DATA_DIR),
        "default_manufacturer": DEFAULT_MANUFACTURER,
        "default_profile": "Deep" if "Deep" in PROFILES else next(iter(PROFILES)),
        "checks": [{"id": c.id, "name": c.name, "category": c.category, "description": c.description,
                    "critical": c.critical, "profiles": list(c.profiles)} for c in REGISTRY.values()],
        "stages": [{"id": s[0], "name": s[1]} for s in STAGES],
    }


def _ingest_upload(tmp: Path, pdir: Path, filename: str) -> tuple[dict | None, JSONResponse | None]:
    """Blocking part of an import (validate, extract, classify). Runs in a worker thread."""
    ok, reason, details = inspect_zip(tmp)
    if not ok:
        shutil.rmtree(pdir, ignore_errors=True)
        return None, JSONResponse(status_code=400, content={"detail": f"Archive rejected: {reason}", "reason": reason, "details": details})
    source_dir = pdir / "source"
    try:
        extracted, rejected = extract_zip_safe(tmp, source_dir)
    except ArchiveRejected as e:
        shutil.rmtree(pdir, ignore_errors=True)
        return None, JSONResponse(status_code=400, content={"detail": f"Archive rejected: {e.reason}", "reason": e.reason, "details": e.details})
    os.chmod(tmp, 0o444)
    manifest = build_manifest(source_dir)
    candidates = discover_candidates(source_dir, manifest)
    types: dict[str, int] = {}
    for m in manifest:
        types[m["type"]] = types.get(m["type"], 0) + 1
    optional = ["kicad_schematic", "kicad_pcb", "gerber", "excellon_drill", "bom", "placement", "step_model", "wrl_model"]
    missing_optional = [t for t in optional if types.get(t, 0) == 0]
    rec = {
        "id": pdir.name, "name": (candidates[0]["name"] if candidates else Path(filename).stem),
        "created_at": now_iso(), "zip_name": filename, "zip_sha256": sha256_file(tmp),
        "source_dir": "source", "manifest": manifest, "candidates": candidates,
        "selected_candidate": candidates[0] if len(candidates) == 1 else None,
        "status": "ready" if len(candidates) == 1 else ("needs_selection" if len(candidates) > 1 else "no_project"),
        "working_dir": "", "txns": [],
        "import": {
            "files": len(manifest), "types": types, "missing_optional": missing_optional,
            "rejected_entries": rejected, "candidates": len(candidates),
            "capabilities": {
                "schematic": types.get("kicad_schematic", 0) > 0,
                "pcb": types.get("kicad_pcb", 0) > 0,
                "gerber": types.get("gerber", 0) > 0,
                "drill": types.get("excellon_drill", 0) > 0,
                "bom": types.get("bom", 0) > 0,
                "placement": types.get("placement", 0) > 0,
                "models3d": (types.get("step_model", 0) + types.get("wrl_model", 0)) > 0,
            },
        },
    }
    return rec, None


@app.post("/api/projects/import")
async def import_project(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Upload one complete project ZIP file.")
    _rate_limited(IMPORT_LIMIT, "imports")
    if await run_in_threadpool(dir_size_bytes, DATA_DIR) > MAX_DATA_BYTES:
        raise HTTPException(status_code=507, detail="Data directory is over its size quota; delete old projects first.")
    pid = new_id("P-")
    pdir = _project_dir(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    tmp = pdir / "upload.zip"
    size = 0
    with open(tmp, "wb") as out:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > 100 * 1024 * 1024:
                out.close()
                tmp.unlink(missing_ok=True)
                shutil.rmtree(pdir, ignore_errors=True)
                raise HTTPException(status_code=400, detail="Archive exceeds the 100 MB compressed size limit.")
            out.write(chunk)
    rec, error = await run_in_threadpool(_ingest_upload, tmp, pdir, file.filename)
    if error is not None:
        return error
    STORE.save_project(rec)
    return {"project": _project_summary(rec), "candidates": rec["candidates"], "manifest": rec["manifest"],
            "status": rec["status"], "import": rec["import"]}


class SelectBody(BaseModel):
    candidate_id: str


@app.post("/api/projects/{pid}/select")
def select_candidate(pid: str, body: SelectBody):
    rec = STORE.get_project(pid)
    if not rec:
        raise HTTPException(404, "Project not found")
    cand = next((c for c in rec["candidates"] if c["id"] == body.candidate_id), None)
    if not cand:
        raise HTTPException(404, "Candidate not found")
    rec["selected_candidate"] = cand
    rec["name"] = cand["name"]
    rec["status"] = "ready"
    STORE.save_project(rec)
    return {"project": _project_summary(rec), "candidate": cand}


@app.get("/api/projects")
def list_projects():
    return {"projects": [_project_summary(r) for r in STORE.list_projects()]}


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    rec = STORE.get_project(pid)
    if not rec:
        raise HTTPException(404, "Project not found")
    jobs = [_job_summary(j) for j in STORE.list_jobs(pid)]
    admin_mod.touch_opened(STORE, pid)
    rec = STORE.get_project(pid) or rec
    return {"project": rec, "jobs": jobs}


class JobBody(BaseModel):
    profile: str = "Standard"
    manufacturer: str = DEFAULT_MANUFACTURER
    options: dict = {}


@app.post("/api/projects/{pid}/jobs")
def create_job(pid: str, body: JobBody):
    rec = STORE.get_project(pid)
    if not rec:
        raise HTTPException(404, "Project not found")
    if rec["status"] == "needs_selection" or not rec.get("selected_candidate"):
        raise HTTPException(400, "Select a project candidate before running verification.")
    if body.profile not in PROFILES:
        raise HTTPException(400, f"Unknown profile: {body.profile}")
    if body.manufacturer not in MANUFACTURER_PROFILES:
        raise HTTPException(400, f"Unknown manufacturer profile: {body.manufacturer}")
    options = dict(body.options or {})
    if len(json.dumps(options, default=str)) > MAX_OPTIONS_BYTES:
        raise HTTPException(400, "Job options are too large (limit 64 KB).")
    _rate_limited(JOB_LIMIT, "verification jobs")
    options["manufacturer"] = body.manufacturer
    job = Job(project_id=pid, profile=body.profile, options=options)
    job.status = "queued"
    STORE.save_job(job.to_dict())
    STORE.append_event(job.id, {"type": "queued", "job_id": job.id})

    pdir = _project_dir(pid)
    active_rel = rec.get("working_dir") or rec.get("source_dir", "source")
    active_dir = pdir / active_rel
    if not active_dir.exists():
        active_dir = pdir / rec.get("source_dir", "source")
    if rec.get("working_dir"):
        manifest = build_manifest(active_dir)
    else:
        manifest = rec["manifest"]
    candidate = rec["selected_candidate"]
    # Bounded queue: reject early when overloaded.
    with QUEUED_LOCK:
        active = sum(1 for e in RUNNING.values() if e.get("thread") is not None and getattr(e["thread"], "is_alive", lambda: False)())
        if active + QUEUED_COUNT["n"] >= MAX_CONCURRENT_JOBS + MAX_QUEUED_JOBS:
            raise HTTPException(status_code=503, detail="Too many jobs queued; try again later.")
        QUEUED_COUNT["n"] += 1
    cancel_ev = threading.Event()
    with RUNNING_LOCK:
        RUNNING[job.id] = {"cancel": cancel_ev, "thread": None}

    def on_event(ev: dict):
        STORE.append_event(job.id, ev)
        if ev.get("type") in ("stage", "check", "done", "queued"):
            STORE.save_job(job.to_dict())

    def worker():
        acquired = False
        try:
            if cancel_ev.is_set():
                job.status = "cancelled"
                STORE.save_job(job.to_dict())
                return
            JOB_SEMAPHORE.acquire()
            acquired = True
            report_dir = _job_dir(job.id) / "report"
            run_job(job, pdir, active_dir, manifest, candidate, options=options,
                    on_event=on_event, cancel_cb=cancel_ev.is_set,
                    toolchain=detect_toolchain(), report_dir=report_dir)
        finally:
            if acquired:
                JOB_SEMAPHORE.release()
            STORE.save_job(job.to_dict())
            with RUNNING_LOCK:
                RUNNING.pop(job.id, None)
            with QUEUED_LOCK:
                if QUEUED_COUNT["n"] > 0:
                    QUEUED_COUNT["n"] -= 1

    th = threading.Thread(target=worker, name=f"job-{job.id}", daemon=True)
    with RUNNING_LOCK:
        RUNNING[job.id]["thread"] = th
    th.start()
    return {"job_id": job.id, "status": "queued"}


@app.get("/api/jobs")
def list_jobs(project_id: str | None = None):
    return {"jobs": [_job_summary(j) for j in STORE.list_jobs(project_id)]}


@app.get("/api/jobs/{jid}")
def get_job(jid: str):
    job = STORE.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    return {"job": job}


@app.get("/api/jobs/{jid}/events")
def job_events(jid: str, after: int = 0):
    if not STORE.get_job(jid):
        raise HTTPException(404, "Job not found")
    return {"events": STORE.get_events(jid, after)}


@app.get("/api/jobs/{jid}/stream")
async def job_stream(jid: str, after: int = 0):
    if not STORE.get_job(jid):
        raise HTTPException(404, "Job not found")
    lease = STREAMS.acquire(jid)
    if lease is None:
        raise HTTPException(status_code=429, detail="Too many open event streams; poll /api/jobs/{id}/events instead.",
                            headers={"Retry-After": "5"})

    async def gen():
        try:
            last = after
            idle = 0
            deadline = time.monotonic() + STREAM_MAX_SECONDS
            while time.monotonic() < deadline:
                events = STORE.get_events(jid, last)
                for ev in events:
                    last = ev["seq"]
                    yield f"data: {json.dumps(ev, default=str)}\n\n"
                    if ev.get("type") == "done":
                        return
                if not events:
                    idle += 1
                    job = STORE.get_job(jid)
                    if job and job.get("status") in ("completed", "failed", "cancelled"):
                        yield f"data: {json.dumps({'type': 'done', 'job': {'id': jid, 'status': job['status']}})}\n\n"
                        return
                    if idle > 600:
                        return
                await asyncio.sleep(0.25)
        finally:
            STREAMS.release(lease)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/jobs/{jid}/cancel")
def cancel_job(jid: str):
    with RUNNING_LOCK:
        entry = RUNNING.get(jid)
    if not entry:
        raise HTTPException(400, "Job is not running")
    entry["cancel"].set()
    return {"status": "cancelling"}


@app.get("/api/jobs/{jid}/findings")
def job_findings(jid: str, state: str | None = None, severity: str | None = None, check_id: str | None = None):
    job = STORE.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    out = []
    for c in job.get("checks", []):
        for f in c.get("findings", []):
            if state and f.get("state") != state:
                continue
            if severity and f.get("severity") != severity:
                continue
            if check_id and f.get("check_id") != check_id:
                continue
            d = dict(f)
            d["check_name"] = c.get("name", "")
            out.append(d)
    return {"findings": out, "count": len(out)}


@app.get("/api/jobs/{jid}/ir")
def job_ir(jid: str):
    job = STORE.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    return {"ir": job.get("ir_summary", {})}


@app.get("/api/jobs/{jid}/waveforms")
def job_waveforms(jid: str):
    job = STORE.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    return {"waveforms": job.get("waveforms", {})}


@app.get("/api/jobs/{jid}/testbenches")
def job_testbenches(jid: str):
    """Generate safe passive-circuit SPICE testbenches from the parsed schematic."""
    job_d = STORE.get_job(jid)
    if not job_d:
        raise HTTPException(404, "Job not found")
    _rate_limited(TESTBENCH_LIMIT, "testbench generations")
    rec = STORE.get_project(job_d["project_id"])
    if not rec:
        raise HTTPException(404, "Project not found")
    pdir = _project_dir(rec["id"])
    active_rel = rec.get("working_dir") or rec.get("source_dir", "source")
    active_dir = pdir / active_rel
    if not active_dir.exists():
        active_dir = pdir / rec.get("source_dir", "source")
    manifest = build_manifest(active_dir) if rec.get("working_dir") else rec["manifest"]
    ctx = load_project(active_dir, manifest, rec["selected_candidate"], project_id=rec["id"])
    return testbench_mod.build_testbenches(ctx, job_d.get("options", {}))


class ApplyBody(BaseModel):
    action_ids: list[str]
    approve: bool = False


@app.post("/api/jobs/{jid}/repairs/apply")
def apply_repairs(jid: str, body: ApplyBody):
    job_d = STORE.get_job(jid)
    if not job_d:
        raise HTTPException(404, "Job not found")
    if job_d.get("status") != "completed":
        raise HTTPException(400, "Repairs can only be applied after a completed job.")
    rec = STORE.get_project(job_d["project_id"])
    if not rec:
        raise HTTPException(404, "Project not found")
    job = job_from_dict(job_d)
    pdir = _project_dir(rec["id"])
    active_rel = rec.get("working_dir") or rec.get("source_dir", "source")
    active_dir = pdir / active_rel
    if not active_dir.exists():
        active_dir = pdir / rec.get("source_dir", "source")
    manifest = build_manifest(active_dir) if rec.get("working_dir") else rec["manifest"]
    tc = detect_toolchain()
    try:
        txn = repair_mod.apply_repairs(
            pdir, active_dir, manifest, rec["selected_candidate"], job, body.action_ids,
            body.approve, tc, options=job.options, previous_working_dir=rec.get("working_dir", ""),
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    job.repair_txns.append(txn)
    if txn["status"] == "applied":
        rec["working_dir"] = txn["work_dir"]
        rec.setdefault("txns", []).append({"id": txn["id"], "job_id": jid, "status": "applied", "timestamp": txn["timestamp"]})
        # update job to the revalidated state
        job.checks = [repair_mod._check_from_dict(d) for d in txn["after_checks"]]
        job.gate = txn["after_gate"]
        job.gate_reason = txn.get("after_gate_reason", "")
        job.coverage = txn.get("coverage_after", job.coverage)
        work_root = pdir / txn["work_dir"]
        new_manifest = build_manifest(work_root)
        new_ctx = load_project(work_root, new_manifest, rec["selected_candidate"], project_id=rec["id"])
        job.ir_summary = build_ir_summary(new_ctx, job.waveforms)
        for a in job.repair_plan:
            if a["id"] in set(body.action_ids):
                a["status"] = "applied"
    STORE.save_job(job.to_dict())
    STORE.save_project(rec)
    return {"transaction": {k: v for k, v in txn.items() if k not in ("before_checks", "after_checks")},
            "job": _job_summary(job.to_dict())}


class UndoBody(BaseModel):
    txn_id: str


@app.post("/api/jobs/{jid}/repairs/undo")
def undo(jid: str, body: UndoBody):
    job_d = STORE.get_job(jid)
    if not job_d:
        raise HTTPException(404, "Job not found")
    job = job_from_dict(job_d)
    try:
        txn = repair_mod.undo_repair(job, body.txn_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    rec = STORE.get_project(job.project_id)
    if rec:
        rec["working_dir"] = txn.get("previous_working_dir", "")
        rec.setdefault("txns", []).append({"id": txn["id"], "job_id": jid, "status": "undone", "timestamp": now_iso()})
        STORE.save_project(rec)
    STORE.save_job(job.to_dict())
    return {"transaction": {k: v for k, v in txn.items() if k not in ("before_checks", "after_checks")},
            "job": _job_summary(job.to_dict())}


@app.get("/api/jobs/{jid}/report")
def get_report(jid: str, format: str = Query("html")):
    job = STORE.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    names = {"html": ("report.html", "text/html"), "json": ("report.json", "application/json"),
             "csv": ("findings.csv", "text/csv"), "pdf": ("report.pdf", "application/pdf")}
    if format not in names:
        raise HTTPException(400, "format must be html, json, csv or pdf")
    fname, media = names[format]
    path = _job_dir(jid) / "report" / fname
    if not path.exists():
        raise HTTPException(404, "Report not generated yet")
    return FileResponse(path, media_type=media, filename=f"pcb-sentinel-{jid}-{fname}")


@app.get("/api/jobs/{jid}/bundle")
def get_bundle(jid: str):
    job_d = STORE.get_job(jid)
    if not job_d:
        raise HTTPException(404, "Job not found")
    if job_d.get("status") != "completed":
        raise HTTPException(400, "Bundle is available after the job completes.")
    rec = STORE.get_project(job_d["project_id"])
    if not rec:
        raise HTTPException(404, "Project not found")
    job = job_from_dict(job_d)
    pdir = _project_dir(rec["id"])
    source_dir = pdir / rec.get("source_dir", "source")
    report_dir = _job_dir(jid) / "report"
    if not (report_dir / "report.html").exists():
        ctx = load_project(source_dir, rec["manifest"], rec["selected_candidate"], project_id=rec["id"])
        job.report_hashes = reports_mod.write_reports(job, ctx, report_dir)
        STORE.save_job(job.to_dict())
    out = _job_dir(jid) / "result_bundle.zip"
    bundle_mod.build_bundle(job, rec, pdir, source_dir, report_dir, out)
    return FileResponse(out, media_type="application/zip", filename=f"pcb-sentinel-{jid}-result.zip")


# ---------------------------------------------------------------- P2: compare, assistant, adapters, project management
def _need_job(jid: str) -> dict:
    job = STORE.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/compare")
def compare_runs(a: str, b: str):
    """Run A (baseline) vs run B (candidate): new/resolved/worsened findings, coverage and gate transition."""
    return compare_mod.compare_runs(_need_job(a), _need_job(b))


@app.get("/api/jobs/{jid}/congestion")
def job_congestion(jid: str, cell_mm: float = Query(congestion_mod.DEFAULT_CELL_MM)):
    """Read-only routing congestion grid from the parsed board IR."""
    job = _need_job(jid)
    board = (job.get("ir_summary") or {}).get("board")
    try:
        return {"congestion": congestion_mod.compute_heatmap(board, {"cell_mm": cell_mm})}
    except ValueError as e:
        raise HTTPException(400, str(e))
@app.get("/api/eco")
def get_eco(a: str, b: str):
    """Draft engineering-change list between baseline run A and candidate run B. Read-only."""
    return eco_mod.build_eco(_need_job(a), _need_job(b))


@app.get("/api/assistant/status")
def assistant_status():
    return assistant_mod.status()


class AskBody(BaseModel):
    question: str


@app.post("/api/jobs/{jid}/assistant")
def ask_sentinel(jid: str, body: AskBody):
    job = _need_job(jid)
    try:
        return assistant_mod.ask(job, body.question)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/jobs/{jid}/adapters")
def job_adapters(jid: str):
    job = _need_job(jid)
    return {"adapters": adapters_mod.adapter_registry(job.get("options", {}), job.get("toolchain", {}))}


# ---------------------------------------------------------------- P1.6: secure datasheet PDF extraction
def _datasheet_dir(jid: str) -> Path:
    return _job_dir(jid) / "datasheets"


def _datasheet_path(jid: str, did: str) -> Path | None:
    if not re.fullmatch(r"DS-[A-Za-z0-9]{4,32}", did or ""):
        return None
    return _datasheet_dir(jid) / f"{did}.json"


@app.post("/api/jobs/{jid}/datasheets/extract")
async def datasheet_extract(jid: str, file: UploadFile = File(...)):
    """Validate and parse an uploaded datasheet PDF locally. Raw bytes are discarded."""
    job = _need_job(jid)
    _rate_limited(DATASHEET_LIMIT, "datasheet extractions")
    data = await file.read(datasheet_mod.MAX_PDF_BYTES + 1)
    if len(data) > datasheet_mod.MAX_PDF_BYTES:
        raise HTTPException(413, f"PDF is larger than the {datasheet_mod.MAX_PDF_BYTES // (1024 * 1024)} MB upload limit.")
    bom = (job.get("ir_summary") or {}).get("bom") or []
    try:
        result = await run_in_threadpool(
            datasheet_mod.extract_uploaded_pdf, file.filename or "", file.content_type or "", data, bom=bom)
    except datasheet_mod.DatasheetRejected as e:
        raise HTTPException(e.status_code, e.reason)
    did = new_id("DS-")
    result["id"] = did
    result["job_id"] = jid
    result["created_at"] = now_iso()
    ddir = _datasheet_dir(jid)
    ddir.mkdir(parents=True, exist_ok=True)
    (ddir / f"{did}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return {"datasheet": result}


@app.get("/api/jobs/{jid}/datasheets")
def datasheet_list(jid: str):
    _need_job(jid)
    ddir = _datasheet_dir(jid)
    out: list[dict] = []
    if ddir.is_dir():
        for p in sorted(ddir.glob("DS-*.json"), reverse=True):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return {"datasheets": out}


@app.get("/api/jobs/{jid}/datasheets/{did}")
def datasheet_get(jid: str, did: str):
    _need_job(jid)
    p = _datasheet_path(jid, did)
    if not p or not p.is_file():
        raise HTTPException(404, "Datasheet extraction not found")
    return {"datasheet": json.loads(p.read_text(encoding="utf-8"))}


class DatasheetVerifyBody(BaseModel):
    verified: bool = False
    note: str = ""


@app.post("/api/jobs/{jid}/datasheets/{did}/verify")
def datasheet_verify(jid: str, did: str, body: DatasheetVerifyBody):
    _need_job(jid)
    p = _datasheet_path(jid, did)
    if not p or not p.is_file():
        raise HTTPException(404, "Datasheet extraction not found")
    rec = json.loads(p.read_text(encoding="utf-8"))
    rec["manual_verification"] = {"verified": bool(body.verified), "note": body.note.strip()[:1000], "at": now_iso()}
    rec["verified"] = bool(body.verified)
    p.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return {"datasheet": rec}


@app.get("/api/jobs/{jid}/panelization")
def job_panelization(
    jid: str,
    count_x: int = Query(1),
    count_y: int = Query(1),
    rail_mm: float = Query(panel_mod.DEFAULT_RAIL_MM),
    gap_mm: float = Query(panel_mod.DEFAULT_GAP_MM),
    max_panel_mm: float | None = Query(None),
    fiducials: bool = Query(True),
    tooling_holes: bool = Query(True),
):
    """Read-only panel preview from the parsed board outline. Never changes board files."""
    job = _need_job(jid)
    board = (job.get("ir_summary") or {}).get("board")
    try:
        plan = panel_mod.plan_panel(board, {
            "count_x": count_x, "count_y": count_y, "rail_mm": rail_mm, "gap_mm": gap_mm,
            "max_panel_mm": max_panel_mm, "fiducials": fiducials, "tooling_holes": tooling_holes,
        })
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"panelization": plan}


class RenameBody(BaseModel):
    name: str


@app.post("/api/projects/{pid}/rename")
def rename_project(pid: str, body: RenameBody):
    try:
        return {"project": _project_summary(admin_mod.rename_project(STORE, pid, body.name))}
    except KeyError:
        raise HTTPException(404, "Project not found")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{pid}/history/export")
def export_history(pid: str):
    try:
        return admin_mod.export_history(STORE, pid)
    except KeyError:
        raise HTTPException(404, "Project not found")
    except ValueError as e:
        raise HTTPException(400, str(e))


def _is_running(jid: str) -> bool:
    with RUNNING_LOCK:
        return jid in RUNNING


@app.delete("/api/jobs/{jid}")
def delete_job(jid: str):
    if _is_running(jid):
        raise HTTPException(409, "Job is still running; cancel it first.")
    try:
        if not admin_mod.delete_job(STORE, DATA_DIR, jid):
            raise HTTPException(404, "Job not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"deleted_job": jid}


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    if any(_is_running(j["id"]) for j in STORE.list_jobs(pid)):
        raise HTTPException(409, "A run is still active for this project; cancel it first.")
    try:
        return admin_mod.delete_project(STORE, DATA_DIR, pid)
    except KeyError:
        raise HTTPException(404, "Project not found")
    except ValueError as e:
        raise HTTPException(400, str(e))


class CleanupBody(BaseModel):
    keep_last: int = 10
    max_age_days: float | None = None
    project_id: str | None = None
    dry_run: bool = True


@app.post("/api/maintenance/cleanup")
def maintenance_cleanup(body: CleanupBody):
    """Retention cleanup of finished runs. Dry run by default: nothing is deleted unless dry_run=false."""
    if body.keep_last < 0:
        raise HTTPException(400, "keep_last must be >= 0")
    # Only finished runs (completed/failed/cancelled) are ever candidates, so running jobs are never touched.
    return admin_mod.cleanup(STORE, DATA_DIR, body.keep_last, body.max_age_days, body.project_id, body.dry_run)


class SupportBody(BaseModel):
    job_ids: list[str]


@app.post("/api/projects/{pid}/support-bundle")
def support_bundle(pid: str, body: SupportBody):
    try:
        admin_mod.safe_id(pid)
        out = DATA_DIR / "support" / f"{pid}-support.zip"
        admin_mod.build_support_bundle(STORE, DATA_DIR, pid, body.job_ids, out, detect_toolchain())
    except KeyError:
        raise HTTPException(404, "Project not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return FileResponse(out, media_type="application/zip", filename=f"pcb-sentinel-{pid}-support.zip")




# ---------------------------------------------------------------- design advisors, reviews, local stores, release prep
def _tool_job(jid: str) -> dict:
    return _need_job(jid)


@app.get("/api/jobs/{jid}/routing-advisor")
def routing_advisor(jid: str, trace_width_mm: float = Query(0.25)):
    return {"routing_advisor": toolkit_mod.routing_advisor(_tool_job(jid), {"trace_width_mm": trace_width_mm})}


@app.get("/api/jobs/{jid}/trace-optimizer")
def trace_optimizer(jid: str):
    return {"trace_optimizer": toolkit_mod.trace_optimizer(_tool_job(jid))}


@app.get("/api/jobs/{jid}/unrouted-recovery")
def unrouted_recovery(jid: str):
    return {"unrouted_recovery": toolkit_mod.unrouted_recovery(_tool_job(jid))}


@app.get("/api/jobs/{jid}/gerber-compare")
def gerber_compare(jid: str):
    return {"gerber_compare": toolkit_mod.gerber_compare(_tool_job(jid))}


@app.get("/api/jobs/{jid}/drill-intelligence")
def drill_intelligence(jid: str, via_max_diameter_mm: float | None = Query(None)):
    return {"drill_intelligence": toolkit_mod.drill_intelligence(_tool_job(jid), via_max_diameter_mm)}


@app.get("/api/jobs/{jid}/assembly-feasibility")
def assembly_feasibility(jid: str):
    return {"assembly_feasibility": toolkit_mod.assembly_feasibility(_tool_job(jid))}


@app.get("/api/jobs/{jid}/component-risk")
def component_risk(jid: str):
    return {"component_risk": toolkit_mod.component_risk(_tool_job(jid))}


@app.get("/api/jobs/{jid}/mcu-pin-conflicts")
def mcu_pin_conflicts(jid: str):
    return {"mcu_pin_conflicts": toolkit_mod.mcu_pin_conflicts(_tool_job(jid))}


class FirmwareBody(BaseModel):
    firmware: dict | None = None


@app.post("/api/jobs/{jid}/firmware")
def firmware_integration(jid: str, body: FirmwareBody):
    return {"firmware": toolkit_mod.firmware_integration(_tool_job(jid), body.firmware)}


class FirmwareTraceBody(BaseModel):
    pinmap: dict | None = None


@app.post("/api/jobs/{jid}/firmware-trace")
def firmware_trace(jid: str, body: FirmwareTraceBody):
    return {"firmware_trace": toolkit_mod.hardware_firmware_trace(_tool_job(jid), body.pinmap)}


@app.get("/api/jobs/{jid}/stack")
def layer_stack(jid: str):
    return {"stack": toolkit_mod.layer_stack(_tool_job(jid))}


@app.get("/api/jobs/{jid}/models3d")
def component_3d(jid: str):
    return {"models3d": toolkit_mod.component_3d(_tool_job(jid))}


@app.get("/api/jobs/{jid}/exploded")
def exploded_assembly(jid: str):
    return {"exploded": toolkit_mod.exploded_assembly(_tool_job(jid))}


@app.get("/api/jobs/{jid}/signal-animation")
def signal_animation(jid: str, net: str = Query("")):
    return {"signal_animation": toolkit_mod.signal_animation(_tool_job(jid), net)}


@app.get("/api/jobs/{jid}/net-explorer")
def net_explorer(jid: str, net: str = Query("")):
    return {"net_explorer": toolkit_mod.net_explorer(_tool_job(jid), net)}


@app.get("/api/jobs/{jid}/bom-assistant")
def bom_assistant(jid: str):
    return {"bom_assistant": toolkit_mod.bom_assistant(_tool_job(jid), None)}


@app.post("/api/jobs/{jid}/bom-assistant")
def bom_assistant_compare(jid: str, body: dict | None = None):
    meta = (body or {}).get("metadata") if isinstance(body, dict) else None
    return {"bom_assistant": toolkit_mod.bom_assistant(_tool_job(jid), meta if isinstance(meta, dict) else {})}


@app.get("/api/projects/{pid}/timeline")
def project_timeline(pid: str):
    try:
        admin_mod.safe_id(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not STORE.get_project(pid):
        raise HTTPException(404, "Project not found")
    return {"timeline": toolkit_mod.revision_timeline(STORE.list_jobs(pid))}


class ReviewBody(BaseModel):
    author: str
    verdict: str
    comment: str = ""


@app.get("/api/jobs/{jid}/reviews")
def list_reviews(jid: str):
    _need_job(jid)
    return {"reviews": toolkit_mod.reviews_list(DATA_DIR, jid)}


@app.post("/api/jobs/{jid}/reviews")
def add_review(jid: str, body: ReviewBody):
    _need_job(jid)
    try:
        return {"reviews": toolkit_mod.review_add(DATA_DIR, jid, body.author, body.verdict, body.comment)}
    except ValueError as e:
        raise HTTPException(400, str(e))


class AssignmentBody(BaseModel):
    finding_id: str
    assignee: str
    status: str = "open"
    note: str = ""


@app.get("/api/jobs/{jid}/assignments")
def list_assignments(jid: str):
    _need_job(jid)
    return {"assignments": toolkit_mod.assignments_list(DATA_DIR, jid)}


@app.post("/api/jobs/{jid}/assignments")
def set_assignment(jid: str, body: AssignmentBody):
    _need_job(jid)
    try:
        return {"assignments": toolkit_mod.assignment_set(DATA_DIR, jid, body.finding_id, body.assignee, body.status, body.note)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/jobs/{jid}/audit")
def job_audit(jid: str):
    _need_job(jid)
    return {"audit": toolkit_mod.audit_list(DATA_DIR, jid)}


class LifecycleBody(BaseModel):
    mpn: str
    status: str
    source: str
    revision: str = ""
    note: str = ""


@app.get("/api/lifecycle")
def lifecycle_list():
    return toolkit_mod.lifecycle_list(DATA_DIR)


@app.post("/api/lifecycle")
def lifecycle_set(body: LifecycleBody):
    try:
        return toolkit_mod.lifecycle_set(DATA_DIR, body.mpn, body.status, body.source, body.revision, body.note)
    except ValueError as e:
        raise HTTPException(400, str(e))


class AlternativesBody(BaseModel):
    target: dict | None = None
    candidates: list[dict] | None = None


@app.post("/api/alternatives")
def alternatives_compare(body: AlternativesBody):
    return {"alternatives": toolkit_mod.alternatives(body.target, body.candidates)}


@app.get("/api/jobs/{jid}/quote-prep")
def quote_prep(jid: str):
    return {"quote_prep": toolkit_mod.quote_prep(_tool_job(jid))}


class VoiceBody(BaseModel):
    text: str


@app.post("/api/jobs/{jid}/voice")
def voice_command(jid: str, body: VoiceBody):
    try:
        return {"voice": toolkit_mod.voice_command(_tool_job(jid), body.text)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/jobs/{jid}/release-package")
def release_package(jid: str):
    """F46: one-click evidence/release package built from shared insight helpers."""
    job = _tool_job(jid)
    project = STORE.get_project(job.get("project_id", "")) or {}
    out = release_mod.build_release_package(job, project, DATA_DIR, DATA_DIR / "jobs" / jid / "report",
                                           DATA_DIR / "releases" / f"{jid}-release.zip", job.get("toolchain") or detect_toolchain())
    return FileResponse(out, media_type="application/zip", filename=f"pcb-sentinel-{jid}-release.zip")


# ---------------------------------------------------------------- specialists (F01-F05/F08/F11-F15/F24/F25/F28/F33/F34/F44/F47)
@app.get("/api/jobs/{jid}/net-classification")
def net_classification(jid: str):
    return {"net_classification": specialists_mod.net_classification(_tool_job(jid))}


@app.get("/api/jobs/{jid}/net-criticality")
def net_criticality(jid: str, body: dict | None = None):
    job = _tool_job(jid)
    return {"net_criticality": specialists_mod.net_criticality(job, body or None)}


@app.post("/api/jobs/{jid}/copper-resistance")
def copper_resistance(jid: str, body: dict | None = None):
    return {"copper_resistance": specialists_mod.copper_resistance(_tool_job(jid), body or {})}


@app.get("/api/jobs/{jid}/via-reliability")
def via_reliability(jid: str):
    return {"via_reliability": specialists_mod.via_reliability(_tool_job(jid))}


@app.get("/api/jobs/{jid}/return-path")
def return_path(jid: str):
    return {"return_path": specialists_mod.return_path_analyzer(_tool_job(jid))}


@app.get("/api/jobs/{jid}/differential-pairs")
def differential_pairs(jid: str):
    return {"differential_pairs": specialists_mod.differential_pair_auditor(_tool_job(jid))}


@app.get("/api/jobs/{jid}/testbench-generator")
def testbench_generator(jid: str):
    return {"testbench_generator": specialists_mod.testbench_generator(_tool_job(jid))}


@app.post("/api/jobs/{jid}/monte-carlo")
def monte_carlo(jid: str, body: dict | None = None):
    return {"monte_carlo": specialists_mod.monte_carlo(_tool_job(jid), body or {})}


@app.post("/api/jobs/{jid}/worst-case")
def worst_case(jid: str, body: dict | None = None):
    return {"worst_case": specialists_mod.worst_case_analysis(_tool_job(jid), body or {})}


@app.post("/api/jobs/{jid}/power-on-sequence")
def power_on_sequence(jid: str, body: dict | None = None):
    seq = (body or {}).get("sequence") if isinstance(body, dict) else body
    return {"power_on_sequence": specialists_mod.power_on_sequence(_tool_job(jid), seq)}


@app.post("/api/jobs/{jid}/thermal-stress")
def thermal_stress(jid: str, body: dict | None = None):
    return {"thermal_stress": specialists_mod.thermal_stress(_tool_job(jid), body or {})}


@app.post("/api/jobs/{jid}/footprint-datasheet")
def footprint_datasheet(jid: str, body: dict | None = None):
    return {"footprint_datasheet": specialists_mod.footprint_datasheet_compare(_tool_job(jid), body or None)}


@app.post("/api/jobs/{jid}/derating")
def derating(jid: str, body: dict | None = None):
    return {"derating": specialists_mod.derating_dashboard(_tool_job(jid), body or None)}


@app.get("/api/jobs/{jid}/root-cause")
def root_cause(jid: str):
    return {"root_cause": specialists_mod.root_cause_analysis(_tool_job(jid))}


@app.post("/api/jobs/{jid}/protocol-audit")
def protocol_audit(jid: str, body: dict | None = None):
    return {"protocol_audit": specialists_mod.protocol_audit(_tool_job(jid), body or {})}


@app.post("/api/jobs/{jid}/boot-reset")
def boot_reset(jid: str, body: dict | None = None):
    return {"boot_reset": specialists_mod.boot_reset_analysis(_tool_job(jid), body or None)}


@app.get("/api/jobs/{jid}/power-heatmap")
def power_heatmap(jid: str, cell_mm: float = Query(2.0)):
    return {"power_heatmap": specialists_mod.power_heatmap(_tool_job(jid), cell_mm)}


@app.post("/api/jobs/{jid}/regression-verification")
def regression_verification(jid: str, body: dict | None = None):
    job = _tool_job(jid)
    body = body or {}
    bid = str(body.get("baseline_job_id") or "")
    baseline = _need_job(bid) if bid else None
    return {"regression_verification": specialists_mod.regression_verification(job, baseline, body.get("fixtures"))}


# ---------------------------------------------------------------- F16/F26/F27/F29/F49/F50: local insights
@app.get("/api/manufacturer-profiles")
def list_manufacturer_profiles():
    return {"manufacturers": profiles_store.all_profiles(DATA_DIR), "built_in": sorted(MANUFACTURER_PROFILES)}


class ManufacturerProfileBody(BaseModel):
    name: str
    profile: dict = {}


@app.post("/api/manufacturer-profiles")
def save_manufacturer_profile(body: ManufacturerProfileBody):
    try:
        if body.name in MANUFACTURER_PROFILES:
            raise ValueError("built-in profiles cannot be overwritten")
        manufacturers = profiles_store.upsert(DATA_DIR, body.name, body.profile)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"manufacturers": manufacturers, "built_in": sorted(MANUFACTURER_PROFILES)}


@app.delete("/api/manufacturer-profiles/{name}")
def delete_manufacturer_profile(name: str):
    try:
        manufacturers = profiles_store.delete(DATA_DIR, name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"manufacturers": manufacturers, "built_in": sorted(MANUFACTURER_PROFILES)}


@app.get("/api/jobs/{jid}/search")
def job_search(jid: str, q: str = ""):
    """F26: deterministic local search over findings and IR objects."""
    job = _need_job(jid)
    return {"query": q, "results": insights_mod.search_project(job, q)}


@app.get("/api/jobs/{jid}/review")
def job_review(jid: str):
    """F27: structured evidence-grounded design review (facts, inferences, suggestions)."""
    return {"review": insights_mod.design_review(_need_job(jid))}


@app.get("/api/jobs/{jid}/documentation")
def job_documentation(jid: str, format: str = Query("md")):
    """F29: generated Markdown/JSON design + verification document."""
    job = _need_job(jid)
    project = STORE.get_project(job.get("project_id", "")) or {}
    md = insights_mod.generate_documentation(job, project)
    if format == "json":
        return JSONResponse({"format": "markdown", "markdown": md})
    return PlainTextResponse(md, media_type="text/markdown; charset=utf-8")


@app.get("/api/jobs/{jid}/benchmark")
def job_benchmark(jid: str):
    """F49: transparent coverage/quality metrics with formulas."""
    return {"benchmark": insights_mod.benchmark(_need_job(jid))}


@app.get("/api/jobs/{jid}/passport")
def job_passport(jid: str):
    """F50: revision-oriented digital engineering passport."""
    job = _need_job(jid)
    project = STORE.get_project(job.get("project_id", "")) or {}
    return {"passport": insights_mod.digital_passport(job, project, job.get("toolchain") or detect_toolchain())}

# Serve the built dashboard if present
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="dashboard")
else:
    @app.get("/")
    def root():
        return PlainTextResponse("PCB Sentinel API is running. Build the dashboard with: cd frontend && npm install && npm run build")
