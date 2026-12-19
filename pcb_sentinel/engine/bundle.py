"""Result bundle ZIP: repaired working copy (if any), reports, manifest, diffs and README."""
from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

from ..models import now_iso


def build_bundle(job, project: dict, project_dir: Path, source_dir: Path, report_dir: Path, out_path: Path) -> Path:
    project_dir = Path(project_dir)
    report_dir = Path(report_dir)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    working_rel = project.get("working_dir") or ""
    active_dir = project_dir / working_rel if working_rel else source_dir
    if not active_dir.exists():
        active_dir = source_dir
    applied = [t for t in job.repair_txns if t.get("status") == "applied"]
    lines = [
        "# PCB Sentinel result bundle",
        "",
        f"Generated: {now_iso()}",
        f"Project: {project.get('name', '')} ({job.project_id})",
        f"Job: {job.id}",
        f"Profile: {job.profile}",
        f"Release gate: {job.gate}",
        f"Gate reason: {job.gate_reason}",
        "",
        "## What was checked",
        "",
    ]
    for c in job.checks:
        lines.append(f"- {c.name} (`{c.check_id}`): {c.state} - {c.message}")
    lines += ["", "## What changed", ""]
    if applied:
        for t in applied:
            lines.append(f"- Transaction {t['id']} ({t['timestamp']}): " + "; ".join(a["title"] for a in t.get("actions", [])))
            for n in t.get("notes", []):
                lines.append(f"  - {n}")
        lines.append("")
        lines.append("The original uploaded archive and source tree were not modified. The `project/` folder contains the repaired working copy.")
    else:
        lines.append("- No repairs were applied. The `project/` folder contains the original source tree.")
    lines += ["", "## Tools and versions", ""]
    for name, t in (job.toolchain or {}).items():
        lines.append(f"- {name}: " + (f"{t.get('version', '')} ({t.get('path', '')})" if t.get("available") else f"NOT available - {t.get('note', '')}"))
    lines += ["", "## What remains unverified", ""]
    lines += [
        "- Software checks cannot guarantee that the fabricated board will work.",
        "- Checks marked BLOCKED, UNSUPPORTED, INCONCLUSIVE or NOT_RUN were not completed; see the report.",
        "- Simulation results depend on models and assumptions; analytical estimates are approximations.",
        "- Physical measurements, solder joints, thermal behaviour and EMC compliance are out of scope.",
        "",
        "## Bundle contents",
        "",
        "- `report.html`, `report.pdf`, `report.json`, `findings.csv`: verification report and findings.",
        "- `manifest.json`: input file manifest with SHA-256 hashes.",
        "- `repairs/`: repair transactions, diffs and regression results.",
        "- `project/`: native project files (repaired working copy if repairs were applied).",
        "",
    ]
    readme = "\n".join(lines)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.md", readme)
        manifest_data = {
            "job_id": job.id, "project_id": job.project_id, "generated_at": now_iso(),
            "input_hashes": job.input_hashes, "gate": job.gate,
            "repairs_applied": [t["id"] for t in applied],
        }
        zf.writestr("manifest.json", json.dumps(manifest_data, indent=2))
        for name in ("report.html", "report.pdf", "report.json", "findings.csv"):
            p = report_dir / name
            if p.exists():
                zf.write(p, f"reports/{name}")
        zf.writestr("repairs/transactions.json", json.dumps([
            {k: v for k, v in t.items() if k not in ("before_checks", "after_checks")} for t in job.repair_txns
        ], indent=2, default=str))
        diff_text = "\n".join(t.get("diff", "") for t in job.repair_txns if t.get("diff"))
        zf.writestr("repairs/diff.patch", diff_text or "# No diff (no repairs applied)\n")
        zf.writestr("repairs/regression.json", json.dumps([
            {"id": t["id"], "status": t["status"], "regression": t.get("regression", {}),
             "before_gate": t.get("before_gate"), "after_gate": t.get("after_gate")} for t in job.repair_txns
        ], indent=2, default=str))
        for root, dirs, files in os.walk(active_dir):
            dirs.sort()
            for fn in sorted(files):
                p = Path(root) / fn
                rel = p.relative_to(active_dir).as_posix()
                zf.write(p, f"project/{rel}")
    return out_path
