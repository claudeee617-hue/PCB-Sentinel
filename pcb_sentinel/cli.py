"""PCB Sentinel command line interface."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from . import __version__
from .engine import bundle as bundle_mod
from .engine import ci_gate
from .engine import compare as compare_mod
from .engine.orchestrator import run_job
from .engine.profiles import PROFILES, MANUFACTURER_PROFILES, DEFAULT_MANUFACTURER
from .intake import ArchiveRejected, build_manifest, discover_candidates, extract_zip_safe, inspect_zip
from .models import Job
from .tools import detect_toolchain


def cmd_doctor(args) -> int:
    tc = detect_toolchain()
    print(json.dumps(tc, indent=2))
    return 0


def cmd_verify(args) -> int:
    zip_path = Path(args.zip).resolve()
    if not zip_path.exists():
        print(f"error: file not found: {zip_path}", file=sys.stderr)
        return 3
    ok, reason, details = inspect_zip(zip_path)
    if not ok:
        print(f"error: archive rejected: {reason}", file=sys.stderr)
        for d in details:
            print(f"  - {d}", file=sys.stderr)
        return 3
    out_dir = Path(args.out).resolve() if args.out else Path(tempfile.mkdtemp(prefix="pcb_sentinel_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    source_dir = out_dir / "source"
    if source_dir.exists():
        shutil.rmtree(source_dir)
    try:
        extract_zip_safe(zip_path, source_dir)
    except ArchiveRejected as e:
        print(f"error: archive rejected: {e.reason}", file=sys.stderr)
        return 3
    manifest = build_manifest(source_dir)
    candidates = discover_candidates(source_dir, manifest)
    if not candidates:
        print("error: no KiCad project found in the archive", file=sys.stderr)
        return 3
    if args.candidate:
        cand = next((c for c in candidates if c["name"] == args.candidate or c["id"] == args.candidate), None)
        if not cand:
            print(f"error: candidate '{args.candidate}' not found. Candidates: {[c['name'] for c in candidates]}", file=sys.stderr)
            return 3
    else:
        cand = candidates[0]
        if len(candidates) > 1:
            print(f"note: {len(candidates)} projects found; using '{cand['name']}'. Use --candidate to choose another.", file=sys.stderr)
    options = {}
    if args.options:
        try:
            options = json.loads(args.options)
        except json.JSONDecodeError as e:
            print(f"error: --options is not valid JSON: {e}", file=sys.stderr)
            return 3
    options["manufacturer"] = args.manufacturer
    job = Job(project_id="cli", profile=args.profile, options=options)
    report_dir = out_dir / "report"

    def on_event(ev):
        if args.verbose and ev.get("type") in ("check", "stage"):
            if ev["type"] == "check":
                c = ev["check"]
                print(f"  [{c['state']}] {c['name']} ({c['findings']} findings)", file=sys.stderr)
            else:
                s = ev["stage"]
                print(f"stage: {s['name']} -> {s['state']}", file=sys.stderr)

    job = run_job(job, out_dir, source_dir, manifest, cand, options=options, on_event=on_event,
                  toolchain=detect_toolchain(), report_dir=report_dir)
    if job.status != "completed":
        print(f"error: job ended with status {job.status}: {job.error}", file=sys.stderr)
        return 3
    summary = {
        "job_id": job.id, "project": cand["name"], "profile": job.profile,
        "gate": job.gate, "gate_reason": job.gate_reason,
        "checks": {c.check_id: c.state for c in job.checks},
        "counts": job.progress.get("finding_counts", {}),
        "coverage": job.coverage,
        "report_dir": str(report_dir),
        "report_hashes": job.report_hashes,
    }
    if args.bundle:
        rec = {"id": "cli", "name": cand["name"], "working_dir": ""}
        bundle_path = out_dir / "result_bundle.zip"
        bundle_mod.build_bundle(job, rec, out_dir, source_dir, report_dir, bundle_path)
        summary["bundle"] = str(bundle_path)
    cmp_res = None
    if args.baseline:
        try:
            baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: cannot read --baseline report.json: {e}", file=sys.stderr)
            return 3
        cmp_res = compare_mod.compare_runs(baseline, job.to_dict())
        summary["compare"] = cmp_res
        (out_dir / "compare.json").write_text(json.dumps(cmp_res, indent=2, default=str), encoding="utf-8")
    ci = ci_gate.evaluate(job.gate, args.fail_on, cmp_res, args.fail_on_regression)
    summary["ci"] = ci
    md = ci_gate.markdown_summary(job.to_dict(), ci, cmp_res)
    (out_dir / "ci_summary.md").write_text(md, encoding="utf-8")
    if args.json:
        print(json.dumps(summary, indent=2, default=str))
    else:
        print(f"PCB Sentinel {__version__} - {cand['name']} ({job.profile})")
        print(f"Release gate: {job.gate}")
        print(f"Reason: {job.gate_reason}")
        for c in job.checks:
            print(f"  [{c.state:14s}] {c.name} - {c.message}")
        print(f"Reports: {report_dir}")
        if args.bundle:
            print(f"Bundle: {summary['bundle']}")
        if cmp_res:
            sm = cmp_res["summary"]
            print(f"Compare vs baseline: {sm['new']} new, {sm['resolved']} resolved, {sm['worsened']} worsened; "
                  f"gate {cmp_res['gate_transition']['before']} -> {cmp_res['gate_transition']['after']}")
        for r in ci["reasons"]:
            print(f"CI: {r}", file=sys.stderr)
    return ci["exit_code"]


def cmd_compare(args) -> int:
    try:
        a = json.loads(Path(args.a).read_text(encoding="utf-8"))
        b = json.loads(Path(args.b).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read report.json: {e}", file=sys.stderr)
        return 3
    res = compare_mod.compare_runs(a, b)
    print(json.dumps(res, indent=2, default=str) if args.json else
          f"gate {res['gate_transition']['before']} -> {res['gate_transition']['after']} ({res['gate_transition']['direction']}); "
          + ", ".join(f"{k}={v}" for k, v in res["summary"].items()))
    return 2 if (args.fail_on_regression and res["regression"]) else 0


def cmd_serve(args) -> int:
    import uvicorn
    from .security import bind_refusal, get_api_token, is_loopback_host
    refusal = bind_refusal(args.host)
    if refusal:
        print("error: " + refusal, file=sys.stderr)
        return 2
    if not is_loopback_host(args.host):
        how = "protected by PCB_SENTINEL_API_TOKEN" if get_api_token() else "with NO login (explicit opt-out)"
        print(f"WARNING: listening on {args.host}, {how}. Only expose this on a trusted network.", file=sys.stderr)
    os.environ["PCB_SENTINEL_BIND_HOST"] = args.host  # lets the app refuse spend-capable features on shared hosts
    uvicorn.run("pcb_sentinel.api.main:app", host=args.host, port=args.port, log_level="info")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="pcb-sentinel", description="PCB Sentinel - trustworthy PCB verification")
    parser.add_argument("--version", action="version", version=f"PCB Sentinel {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="Show detected toolchain (kicad-cli, ngspice)")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("verify", help="Verify a complete project ZIP and write reports")
    p.add_argument("zip", help="Path to project ZIP")
    p.add_argument("--profile", default="Standard", choices=list(PROFILES.keys()))
    p.add_argument("--manufacturer", default=DEFAULT_MANUFACTURER, choices=list(MANUFACTURER_PROFILES.keys()))
    p.add_argument("--candidate", default="", help="Project candidate name or id when the ZIP has several projects")
    p.add_argument("--options", default="", help="JSON object with run options (e.g. net_currents, stackup, high_speed_nets)")
    p.add_argument("--out", default="", help="Output directory for reports and bundle")
    p.add_argument("--bundle", action="store_true", help="Also write result_bundle.zip")
    p.add_argument("--json", action="store_true", help="Print summary as JSON")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--fail-on", default="hold", choices=list(ci_gate.FAIL_LEVELS),
                   help="CI threshold: exit 2 when the gate is at least this severe (hold | review | not-approved | never). Default hold.")
    p.add_argument("--baseline", default="", help="report.json of an earlier run to compare against (writes compare.json)")
    p.add_argument("--fail-on-regression", action="store_true", help="Exit 2 if the run regressed vs --baseline")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("compare", help="Compare two report.json files (A = baseline, B = candidate)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--json", action="store_true")
    p.add_argument("--fail-on-regression", action="store_true")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("serve", help="Run the local API and dashboard server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
