"""Report generation: JSON, HTML, CSV and a minimal PDF writer with hashes."""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from pathlib import Path

from .. import __version__
from ..models import RESULT_STATES, SEVERITY_ORDER, now_iso

LIMITATIONS = [
    "All results come from software checks on the supplied files. They do not guarantee that the fabricated board will work.",
    "A check that was not run is never shown as PASS. BLOCKED, UNSUPPORTED, INCONCLUSIVE and NOT_RUN are separate states.",
    "Simulation results depend on the models, parameters and test conditions. Analytical estimates use simplified formulas.",
    "Raster images and PDF files are supporting evidence only. They are never treated as authoritative connectivity or dimensions.",
    "3D collision checks use bounding boxes of STEP/WRL geometry and are approximations.",
    "Manufacturing compliance is reported only against the selected fabrication profile.",
    "The release gate stays REVIEW REQUIRED when critical checks are blocked, unsupported, inconclusive or not run.",
]


def build_report_data(job, ctx=None) -> dict:
    findings = []
    for c in job.checks:
        for f in c.findings:
            d = f.to_dict()
            d["check_name"] = c.name
            findings.append(d)
    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.get("severity", "INFO"), 9), f.get("check_id", "")))
    counts = {s: 0 for s in RESULT_STATES}
    for c in job.checks:
        counts[c.state] = counts.get(c.state, 0) + 1
    fcounts = {s: 0 for s in RESULT_STATES}
    for f in findings:
        fcounts[f["state"]] = fcounts.get(f["state"], 0) + 1
    project = {}
    if ctx is not None:
        project = {
            "name": ctx.candidate.get("name", ""),
            "root": ctx.project_dir or ".",
            "files": ctx.candidate.get("files", {}),
            "design_hashes": ctx.design_hashes,
            "schematic_version": ctx.schematic.version if ctx.schematic else "",
            "pcb_version": ctx.board.version if ctx.board else "",
            "manufacturer_profile": ctx.candidate.get("_manufacturer", ""),
        }
    return {
        "product": "PCB Sentinel",
        "version": __version__,
        "generated_at": now_iso(),
        "job_id": job.id,
        "project_id": job.project_id,
        "project": project,
        "profile": job.profile,
        "options": job.options,
        "status": job.status,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "gate": job.gate,
        "gate_reason": job.gate_reason,
        "toolchain": job.toolchain,
        "input_hashes": job.input_hashes,
        "coverage": job.coverage,
        "progress": job.progress,
        "check_counts": counts,
        "finding_counts": fcounts,
        "checks": [c.to_dict() for c in job.checks],
        "findings": findings,
        "repair_plan": job.repair_plan,
        "repair_txns": [
            {k: v for k, v in t.items() if k not in ("before_checks", "after_checks")}
            for t in job.repair_txns
        ],
        "waveforms": {k: {"title": v.get("title"), "source": v.get("source"), "metrics": v.get("metrics"),
                          "assumptions": v.get("assumptions"), "samples": len(v.get("time", []))}
                      for k, v in (job.waveforms or {}).items()},
        "limitations": LIMITATIONS,
    }


def _pct(v) -> str:
    if v is None:
        return "n/a"
    return f"{v * 100:.1f}%"


def render_html(report: dict) -> str:
    e = html.escape
    gate = report.get("gate", "")
    gate_cls = {"HOLD": "gate-hold", "REVIEW REQUIRED": "gate-review", "SOFTWARE CHECKS PASSED": "gate-pass"}.get(gate, "gate-review")
    cov = report.get("coverage", {})
    parts = []
    parts.append(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>PCB Sentinel report - {e(report.get('project', {}).get('name', '') or report.get('project_id', ''))}</title>
<style>
body{{font-family:system-ui,Segoe UI,Arial,sans-serif;background:#0f1419;color:#e6edf3;margin:0;padding:24px;line-height:1.45}}
h1,h2,h3{{color:#fff}} .wrap{{max-width:1100px;margin:0 auto}}
.card{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:16px;margin:12px 0}}
.gate{{font-size:20px;font-weight:700;padding:12px 16px;border-radius:8px;margin:12px 0}}
.gate-hold{{background:#4a1515;border:1px solid #f85149;color:#ffb3ad}}
.gate-review{{background:#4a3a10;border:1px solid #d29922;color:#f2cc60}}
.gate-pass{{background:#12351f;border:1px solid #3fb950;color:#7ee787}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border:1px solid #30363d;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#21262d}} .muted{{color:#8b949e;font-size:12px}}
.badge{{display:inline-block;padding:1px 7px;border-radius:10px;font-size:11px;font-weight:600}}
.s-PASS{{background:#12351f;color:#7ee787}} .s-FAIL{{background:#4a1515;color:#ffb3ad}} .s-WARNING{{background:#4a3a10;color:#f2cc60}}
.s-BLOCKED{{background:#3b2a5a;color:#d2b8ff}} .s-INCONCLUSIVE{{background:#3b2a5a;color:#d2b8ff}} .s-NOT_APPLICABLE{{background:#21262d;color:#8b949e}}
.s-NOT_RUN{{background:#21262d;color:#8b949e}} .s-UNSUPPORTED{{background:#21262d;color:#8b949e}}
.sev-CRITICAL,.sev-ERROR{{color:#ff7b72;font-weight:700}} .sev-WARNING{{color:#f2cc60}} .sev-INFO{{color:#8b949e}}
.bar{{background:#21262d;border-radius:4px;height:10px;overflow:hidden;margin:4px 0}} .bar>div{{background:#58a6ff;height:10px}}
pre{{background:#0d1117;border:1px solid #30363d;border-radius:6px;padding:10px;overflow:auto;font-size:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}}
code{{background:#21262d;padding:1px 4px;border-radius:4px;font-size:12px}}
</style></head><body><div class="wrap">""")
    proj = report.get("project", {})
    parts.append("<h1>PCB Sentinel verification report</h1>")
    parts.append(f"<p class='muted'>Project: <b>{e(str(proj.get('name') or report.get('project_id', '')))}</b> &middot; Job: {e(report.get('job_id', ''))} &middot; Profile: {e(report.get('profile', ''))} &middot; Generated: {e(report.get('generated_at', ''))} &middot; PCB Sentinel {e(report.get('version', ''))}</p>")
    parts.append(f"<div class='gate {gate_cls}'>{e(gate)}<div style='font-size:13px;font-weight:400;margin-top:4px'>{e(report.get('gate_reason', ''))}</div></div>")
    parts.append("<div class='card'><h2>Scope and limitations</h2><ul>")
    for l in report.get("limitations", []):
        parts.append(f"<li>{e(l)}</li>")
    parts.append("</ul></div>")
    # coverage
    parts.append("<div class='card'><h2>Coverage (work completion, not correctness probability)</h2><div class='grid'>")
    for label, key in (("Rule coverage", "rule_coverage"), ("Net connectivity coverage", "net_connectivity_coverage"),
                       ("Route geometry coverage", "route_geometry_coverage"), ("Simulation coverage", "simulation_coverage"),
                       ("Model coverage", "model_coverage")):
        v = cov.get(key)
        pct = 0 if v is None else int(max(0, min(1, v)) * 100)
        parts.append(f"<div><b>{e(label)}</b><div class='bar'><div style='width:{pct}%'></div></div><span class='muted'>{e(_pct(v))}</span></div>")
    parts.append("</div>")
    parts.append(f"<p class='muted'>Checks ran: {cov.get('checks_ran', 0)} / {cov.get('checks_selected', 0)}. {e(cov.get('note', ''))}</p></div>")
    # counts
    parts.append("<div class='card'><h2>Result counts</h2><table><tr><th>State</th><th>Checks</th><th>Findings</th></tr>")
    for s in RESULT_STATES:
        parts.append(f"<tr><td><span class='badge s-{s}'>{s}</span></td><td>{report.get('check_counts', {}).get(s, 0)}</td><td>{report.get('finding_counts', {}).get(s, 0)}</td></tr>")
    parts.append("</table></div>")
    # toolchain
    parts.append("<div class='card'><h2>Toolchain</h2><table><tr><th>Tool</th><th>Available</th><th>Version</th><th>Note</th></tr>")
    for name, t in (report.get("toolchain") or {}).items():
        parts.append(f"<tr><td>{e(name)}</td><td>{'yes' if t.get('available') else 'no'}</td><td>{e(str(t.get('version', '')))}</td><td>{e(str(t.get('note', '')))}</td></tr>")
    parts.append("</table></div>")
    # checks
    parts.append("<div class='card'><h2>Checks</h2><table><tr><th>Check</th><th>State</th><th>Findings</th><th>Message</th><th>Duration</th></tr>")
    for c in report.get("checks", []):
        parts.append(f"<tr><td>{e(c['name'])}<div class='muted'>{e(c['check_id'])}</div></td><td><span class='badge s-{e(c['state'])}'>{e(c['state'])}</span></td><td>{len(c.get('findings', []))}</td><td>{e(c.get('message', ''))}</td><td>{c.get('duration_ms', 0):.0f} ms</td></tr>")
    parts.append("</table></div>")
    # findings
    parts.append("<div class='card'><h2>Findings</h2>")
    if not report.get("findings"):
        parts.append("<p>No findings.</p>")
    for f in report.get("findings", []):
        refs = f.get("refs") or {}
        loc = []
        if refs.get("ref"):
            loc.append(f"ref {refs['ref']}")
        if refs.get("net"):
            loc.append(f"net {refs['net']}")
        if refs.get("layer"):
            loc.append(f"layer {refs['layer']}")
        if refs.get("x") is not None and refs.get("y") is not None:
            loc.append(f"at ({refs['x']}, {refs['y']})")
        parts.append(f"<div class='card' style='background:#0d1117'><b class='sev-{e(f.get('severity', ''))}'>[{e(f.get('severity', ''))}]</b> <b>{e(f.get('title', ''))}</b> <span class='badge s-{e(f.get('state', ''))}'>{e(f.get('state', ''))}</span> <span class='muted'>{e(f.get('check_name', ''))} &middot; {e(f.get('id', ''))}</span>")
        parts.append(f"<div>{e(f.get('explanation', ''))}</div>")
        if f.get("why_it_matters"):
            parts.append(f"<div class='muted'>Why it matters: {e(f['why_it_matters'])}</div>")
        if f.get("observed") is not None or f.get("expected") is not None:
            parts.append(f"<div class='muted'>Observed: {e(str(f.get('observed')))} {e(str(f.get('unit', '')))} &middot; Expected: {e(str(f.get('expected')))} {e(str(f.get('unit', '')))}</div>")
        if loc:
            parts.append(f"<div class='muted'>{e('; '.join(loc))}</div>")
        if f.get("evidence"):
            parts.append(f"<div class='muted'>Evidence ({e(f.get('evidence_type', ''))}): {e(str(f['evidence']))}</div>")
        if f.get("suggested_fix"):
            parts.append(f"<div>Suggested fix: {e(f['suggested_fix'])}" + (f" (Tier {e(f['repair_tier'])} repair)" if f.get("repair_tier") else "") + "</div>")
        if f.get("revalidation"):
            parts.append(f"<div class='muted'>Revalidation: {e(f['revalidation'])}</div>")
        parts.append("</div>")
    parts.append("</div>")
    # repairs
    if report.get("repair_txns"):
        parts.append("<div class='card'><h2>Repairs applied</h2>")
        for t in report["repair_txns"]:
            parts.append(f"<h3>{e(t['id'])} - {e(t['status'])}</h3><p class='muted'>{e(t.get('timestamp', ''))}</p>")
            parts.append("<ul>" + "".join(f"<li>{e(a['title'])} ({e(a['tier'])})</li>" for a in t.get("actions", [])) + "</ul>")
            if t.get("diff"):
                parts.append(f"<pre>{e(t['diff'])}</pre>")
            reg = t.get("regression", {})
            parts.append(f"<p>New findings: {len(reg.get('new_findings', []))}; resolved: {len(reg.get('resolved_findings', []))}; gate after: {e(t.get('after_gate', ''))}</p>")
        parts.append("</div>")
    # hashes
    parts.append("<div class='card'><h2>Input file hashes (SHA-256)</h2><table><tr><th>File</th><th>SHA-256</th></tr>")
    for p, h in sorted((report.get("input_hashes") or {}).items()):
        parts.append(f"<tr><td>{e(p)}</td><td><code>{e(h)}</code></td></tr>")
    parts.append("</table></div>")
    parts.append(f"<p class='muted'>Report generated by PCB Sentinel {e(report.get('version', ''))}. Hashes of report files are stored with the job.</p>")
    parts.append("</div></body></html>")
    return "".join(parts)


def render_csv(report: dict) -> str:
    out = io.StringIO()
    cols = ["id", "check_id", "check_name", "state", "severity", "category", "title", "explanation",
            "why_it_matters", "observed", "expected", "unit", "evidence_type", "confidence",
            "suggested_fix", "repair_tier", "revalidation", "source_file", "source_line", "refs"]
    w = csv.writer(out)
    w.writerow(cols)
    for f in report.get("findings", []):
        row = []
        for c in cols:
            v = f.get(c, "")
            if c == "refs":
                v = json.dumps(v, ensure_ascii=False)
            row.append(v)
        w.writerow(row)
    return out.getvalue()


def _pdf_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_pdf(report: dict) -> bytes:
    """Minimal valid PDF writer (Helvetica, A4) without external dependencies."""
    lines: list[str] = []
    lines.append("PCB Sentinel Verification Report")
    lines.append(f"Project: {report.get('project', {}).get('name') or report.get('project_id', '')}   Job: {report.get('job_id', '')}   Profile: {report.get('profile', '')}")
    lines.append(f"Generated: {report.get('generated_at', '')}   Version: {report.get('version', '')}")
    lines.append(f"Release gate: {report.get('gate', '')}")
    lines.append(f"Gate reason: {report.get('gate_reason', '')}")
    lines.append("")
    lines.append("Coverage (work completion, not correctness probability):")
    cov = report.get("coverage", {})
    for label, key in (("Rule coverage", "rule_coverage"), ("Net connectivity coverage", "net_connectivity_coverage"),
                       ("Route geometry coverage", "route_geometry_coverage"), ("Simulation coverage", "simulation_coverage"),
                       ("Model coverage", "model_coverage")):
        lines.append(f"  {label}: {_pct(cov.get(key))}")
    lines.append("")
    lines.append("Result counts:")
    for s in RESULT_STATES:
        lines.append(f"  {s}: checks={report.get('check_counts', {}).get(s, 0)} findings={report.get('finding_counts', {}).get(s, 0)}")
    lines.append("")
    lines.append("Toolchain:")
    for name, t in (report.get("toolchain") or {}).items():
        lines.append(f"  {name}: {'available ' + str(t.get('version', '')) if t.get('available') else 'NOT available'}")
    lines.append("")
    lines.append("Checks:")
    for c in report.get("checks", []):
        lines.append(f"  [{c['state']}] {c['name']} - {c.get('message', '')}")
    lines.append("")
    lines.append("Findings:")
    for f in report.get("findings", []):
        lines.append(f"  [{f.get('severity')}/{f.get('state')}] {f.get('title', '')}  ({f.get('check_id', '')})")
        if f.get("explanation"):
            lines.append(f"      {f.get('explanation')}")
        if f.get("suggested_fix"):
            lines.append(f"      Fix: {f.get('suggested_fix')}")
    lines.append("")
    lines.append("Limitations:")
    for l in report.get("limitations", []):
        lines.append(f"  - {l}")
    lines.append("")
    lines.append("Input hashes (SHA-256):")
    for p, h in sorted((report.get("input_hashes") or {}).items()):
        lines.append(f"  {h[:16]}...  {p}")

    # wrap lines
    wrapped: list[str] = []
    for ln in lines:
        while len(ln) > 105:
            cut = ln.rfind(" ", 0, 105)
            if cut < 40:
                cut = 105
            wrapped.append(ln[:cut])
            ln = "    " + ln[cut:].lstrip()
        wrapped.append(ln)
    per_page = 58
    pages = [wrapped[i:i + per_page] for i in range(0, len(wrapped), per_page)] or [[""]]

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    content_ids = []
    for pg in pages:
        stream_lines = ["BT", "/F1 9 Tf", "40 800 Td", "12 TL"]
        for ln in pg:
            stream_lines.append(f"({_pdf_escape(ln)}) Tj T*")
        stream_lines.append("ET")
        stream = "\n".join(stream_lines).encode("latin-1", errors="replace")
        cid = add_obj(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        content_ids.append(cid)
        pid = add_obj(b"")  # placeholder
        page_ids.append(pid)
    pages_id = add_obj(b"")  # placeholder for pages tree
    # fill pages tree
    kids = " ".join(f"{pid} 0 R" for pid in page_ids).encode()
    objects[pages_id - 1] = b"<< /Type /Pages /Kids [" + kids + b"] /Count " + str(len(page_ids)).encode() + b" >>"
    for pid, cid in zip(page_ids, content_ids):
        objects[pid - 1] = (b"<< /Type /Page /Parent " + str(pages_id).encode() + b" 0 R /MediaBox [0 0 595 842] "
                            b"/Resources << /Font << /F1 " + str(font_id).encode() + b" 0 R >> >> /Contents " + str(cid).encode() + b" 0 R >>")
    catalog_id = add_obj(b"<< /Type /Catalog /Pages " + str(pages_id).encode() + b" 0 R >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode())
        out.write(body)
        out.write(b"\nendobj\n")
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode())
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    return out.getvalue()


def write_reports(job, ctx, report_dir: Path) -> dict:
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    data = build_report_data(job, ctx)
    files = {
        "report.json": json.dumps(data, indent=2, ensure_ascii=False, default=str).encode("utf-8"),
        "report.html": render_html(data).encode("utf-8"),
        "findings.csv": render_csv(data).encode("utf-8"),
        "report.pdf": render_pdf(data),
    }
    hashes = {}
    for name, content in files.items():
        (report_dir / name).write_bytes(content)
        hashes[name] = hashlib.sha256(content).hexdigest()
    return hashes
