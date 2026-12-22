"""One-click evidence/release package (F46).

Reuses the shared insight helpers (documentation, passport, benchmark) and local
stores (reviews, audit) instead of re-implementing them. No uploaded source files
or secrets are included.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from .. import __version__
from ..models import now_iso
from . import insights as insights_mod
from . import toolkit as toolkit_mod


def build_release_package(job: dict, project: dict, data_dir: Path, report_dir: Path, out_path: Path,
                          toolchain: dict | None = None) -> Path:
    job = job or {}
    project = project or {}
    data_dir = Path(data_dir)
    report_dir = Path(report_dir)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    jid = str(job.get("id", ""))
    checks = job.get("checks") or []
    findings = [f for c in checks for f in (c.get("findings") or [])]
    diffs = "\n".join(str(t.get("diff") or "") for t in (job.get("repair_txns") or []) if t.get("diff"))
    docs_md = insights_mod.generate_documentation(job, project)
    passport = insights_mod.digital_passport(job, project, toolchain if toolchain is not None else job.get("toolchain"))
    bench = insights_mod.benchmark(job)
    reviews = toolkit_mod.reviews_list(data_dir, jid)
    audit = toolkit_mod.audit_list(data_dir, jid)
    hashes = {"input_hashes": job.get("input_hashes", {}), "report_hashes": job.get("report_hashes", {})}
    config = {"profile": job.get("profile", ""), "options": job.get("options", {}),
              "manufacturer_profile": (job.get("options") or {}).get("manufacturer", "")}
    contents = ["report/", "documentation.md", "passport.json", "benchmark.json",
                "findings.json", "config.json", "reviews.json", "audit.json", "hashes.json",
                "repairs.patch"]
    info = {
        "product": "PCB Sentinel", "version": __version__, "job_id": jid,
        "project_id": job.get("project_id", ""), "gate": job.get("gate", ""),
        "gate_reason": job.get("gate_reason", ""), "created_at": now_iso(),
        "contents": contents,
        "note": "Local evidence package. No uploaded source files or secrets are included. "
                "Software verification does not guarantee physical operation.",
    }
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("release_info.json", json.dumps(info, indent=2))
        if report_dir.exists():
            for f in sorted(report_dir.iterdir()):
                if f.is_file():
                    z.write(f, f"report/{f.name}")
        z.writestr("documentation.md", docs_md)
        z.writestr("passport.json", json.dumps(passport, indent=2))
        z.writestr("benchmark.json", json.dumps(bench, indent=2))
        z.writestr("findings.json", json.dumps(findings, indent=2, default=str))
        z.writestr("config.json", json.dumps(config, indent=2, default=str))
        z.writestr("reviews.json", json.dumps(reviews, indent=2))
        z.writestr("audit.json", json.dumps(audit, indent=2))
        z.writestr("hashes.json", json.dumps(hashes, indent=2))
        z.writestr("repairs.patch", diffs or "# No repair diff (no repairs applied)\n")
    return out_path
