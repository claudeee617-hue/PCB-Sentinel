"""SQLite metadata store for projects, jobs and job events."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .models import Job, Stage, CheckResult, Finding


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "sentinel.db"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, project_id TEXT, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (job_id TEXT, seq INTEGER, data TEXT, PRIMARY KEY (job_id, seq));
                """
            )
            self._conn.commit()

    # projects
    def save_project(self, rec: dict) -> None:
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO projects (id, data) VALUES (?, ?)",
                               (rec["id"], json.dumps(rec, default=str)))
            self._conn.commit()

    def get_project(self, pid: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM projects WHERE id = ?", (pid,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_projects(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM projects ORDER BY rowid DESC").fetchall()
        return [json.loads(r[0]) for r in rows]

    def delete_project(self, pid: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
            self._conn.commit()

    # jobs
    def delete_job(self, jid: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM events WHERE job_id = ?", (jid,))
            self._conn.execute("DELETE FROM jobs WHERE id = ?", (jid,))
            self._conn.commit()

    def save_job(self, job: dict) -> None:
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO jobs (id, project_id, data) VALUES (?, ?, ?)",
                               (job["id"], job.get("project_id", ""), json.dumps(job, default=str)))
            self._conn.commit()

    def get_job(self, jid: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM jobs WHERE id = ?", (jid,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_jobs(self, project_id: str | None = None) -> list[dict]:
        with self._lock:
            if project_id:
                rows = self._conn.execute("SELECT data FROM jobs WHERE project_id = ? ORDER BY rowid DESC", (project_id,)).fetchall()
            else:
                rows = self._conn.execute("SELECT data FROM jobs ORDER BY rowid DESC").fetchall()
        return [json.loads(r[0]) for r in rows]

    # events
    def append_event(self, job_id: str, ev: dict) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COALESCE(MAX(seq), 0) FROM events WHERE job_id = ?", (job_id,)).fetchone()
            seq = int(row[0]) + 1
            self._conn.execute("INSERT INTO events (job_id, seq, data) VALUES (?, ?, ?)",
                               (job_id, seq, json.dumps(ev, default=str)))
            self._conn.commit()
        return seq

    def get_events(self, job_id: str, after: int = 0) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq, data FROM events WHERE job_id = ? AND seq > ? ORDER BY seq", (job_id, after)
            ).fetchall()
        out = []
        for seq, data in rows:
            ev = json.loads(data)
            ev["seq"] = seq
            out.append(ev)
        return out


def job_from_dict(d: dict) -> Job:
    job = Job(
        id=d.get("id", ""), project_id=d.get("project_id", ""), profile=d.get("profile", "Standard"),
        status=d.get("status", "queued"), created_at=d.get("created_at", ""), started_at=d.get("started_at", ""),
        finished_at=d.get("finished_at", ""), progress=d.get("progress", {}), gate=d.get("gate", ""),
        gate_reason=d.get("gate_reason", ""), toolchain=d.get("toolchain", {}), options=d.get("options", {}),
        error=d.get("error", ""), input_hashes=d.get("input_hashes", {}), report_hashes=d.get("report_hashes", {}),
        repair_txns=d.get("repair_txns", []), repair_plan=d.get("repair_plan", []),
        coverage=d.get("coverage", {}), waveforms=d.get("waveforms", {}), ir_summary=d.get("ir_summary", {}),
    )
    job.stages = [Stage(**s) for s in d.get("stages", [])]
    checks = []
    for c in d.get("checks", []):
        findings = [Finding(**{k: v for k, v in f.items() if k in Finding.__dataclass_fields__}) for f in c.get("findings", [])]
        checks.append(CheckResult(
            check_id=c.get("check_id", ""), name=c.get("name", ""), state=c.get("state", "NOT_RUN"),
            category=c.get("category", "general"), message=c.get("message", ""), findings=findings,
            metrics=c.get("metrics", {}), planned_units=c.get("planned_units", 1),
            completed_units=c.get("completed_units", 1), duration_ms=c.get("duration_ms", 0.0),
            artifacts=c.get("artifacts", []), evidence_type=c.get("evidence_type", "static_geometry"),
        ))
    job.checks = checks
    return job
