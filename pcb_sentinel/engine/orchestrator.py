"""Job orchestration: stages, check execution, real work-unit progress, coverage, gate."""
from __future__ import annotations

import time
from pathlib import Path

from ..models import (
    Job, Stage, CheckResult, Finding, RESULT_STATES, PASS,
    FAIL, WARNING, BLOCKED, NOT_RUN, UNSUPPORTED, INCONCLUSIVE, now_iso,
)
from ..parsers import ProjectContext, load_project
from ..parsers.models3d import model_world_bbox
from ..tools import detect_toolchain
from .checks import REGISTRY, CheckContext
from .profiles import PROFILES, MANUFACTURER_PROFILES, DEFAULT_MANUFACTURER, apply_project_rules

STAGES = [
    ("toolchain", "Toolchain detection and project parsing",
     ["project_integrity", "schematic_parse", "pcb_parse"]),
    ("static", "Static schematic and PCB checks",
     ["native_erc", "schematic_static", "native_drc", "board_outline"]),
    ("connectivity", "Connectivity and geometry checks",
     ["connectivity", "track_width", "clearance", "copper_edge", "annular_ring", "hole_spacing",
      "courtyard_overlap", "via_checks", "zone_checks", "silk_width", "silk_over_pad", "mask_sliver"]),
    ("cross", "Cross-artifact consistency",
     ["gerber_completeness", "gerber_vs_pcb", "drill_vs_pcb", "gerber_drill_alignment", "sch_pcb_parity",
      "sch_bom_parity", "sch_placement_parity", "bom_checks", "bom_vs_pcb", "bom_placement_parity",
      "bom_sch_value_footprint", "placement_vs_pcb", "models3d"]),
    ("simulation", "Simulation and electrical validation", ["simulation"]),
    ("analysis", "Power and high-speed analysis", ["power_integrity", "highspeed"]),
    ("repair_planning", "Repair planning", []),
    ("report", "Report generation", []),
]

STAGE_ORDER = [s[0] for s in STAGES]


class JobCancelled(Exception):
    pass


def select_checks(profile: str, options: dict | None = None) -> list[str]:
    options = options or {}
    prof = PROFILES.get(profile) or PROFILES["Standard"]
    if profile == "Custom":
        wanted = options.get("checks")
        if wanted:
            ids = [c for c in wanted if c in REGISTRY]
        else:
            ids = list(REGISTRY.keys())
    else:
        ids = [c for c in (prof.get("checks") or []) if c in REGISTRY]
    # order by stage then registry order
    order = {}
    for _, _, cids in STAGES:
        for c in cids:
            order[c] = len(order)
    return sorted(ids, key=lambda c: (order.get(c, 999), list(REGISTRY).index(c)))


def check_stage(check_id: str) -> str:
    for sid, _, cids in STAGES:
        if check_id in cids:
            return sid
    return "static"


def execute_checks(ctx: ProjectContext, profile: str, options: dict, toolchain: dict,
                   manufacturer: dict, progress_cb=None, cancel_cb=None,
                   check_ids: list[str] | None = None, cache: dict | None = None) -> tuple[list[CheckResult], dict]:
    selected = check_ids if check_ids is not None else select_checks(profile, options)
    cache = cache if cache is not None else {}
    progress_cb = progress_cb or (lambda done, total, cid: None)
    cancel_cb = cancel_cb or (lambda: False)
    total_units = 0
    planned_map = {}
    for cid in selected:
        chk = REGISTRY[cid]
        cctx = CheckContext(project=ctx, profile=profile, options=options, toolchain=toolchain,
                            manufacturer=manufacturer, cache=cache)
        p = max(1, chk.plan_units(cctx))
        planned_map[cid] = p
        total_units += p
    completed = 0
    results: list[CheckResult] = []
    for cid in selected:
        if cancel_cb():
            raise JobCancelled()
        chk = REGISTRY[cid]
        planned = planned_map[cid]

        def pcb_cb(done, total, _cid=cid, _planned=planned, _completed=completed):
            frac = min(1.0, done / total) if total else 0.0
            progress_cb(_completed + frac * _planned, total_units, _cid)

        cctx = CheckContext(project=ctx, profile=profile, options=options, toolchain=toolchain,
                            manufacturer=manufacturer, progress_cb=pcb_cb, cancel_cb=cancel_cb, cache=cache)
        t0 = time.time()
        try:
            res = chk.run(cctx)
        except JobCancelled:
            raise
        except Exception as e:  # a broken check must not fake PASS
            res = CheckResult(check_id=cid, name=chk.name, state=BLOCKED, category=chk.category,
                              message=f"Check crashed: {type(e).__name__}: {e}",
                              findings=[Finding(check_id=cid, title=f"Check {cid} crashed", state=BLOCKED,
                                                severity=WARNING, category=chk.category,
                                                explanation=f"{type(e).__name__}: {e}",
                                                why_it_matters="The check did not complete, so its result is unknown.")])
        res.planned_units = planned
        res.completed_units = planned
        res.duration_ms = round((time.time() - t0) * 1000.0, 2)
        completed += planned
        results.append(res)
        progress_cb(completed, total_units, cid)
    return results, cache


def compute_coverage(checks: list[CheckResult], selected: list[str]) -> dict:
    by_id = {c.check_id: c for c in checks}
    ran_states = {PASS, FAIL, WARNING}
    ran = sum(1 for c in checks if c.state in ran_states)
    rule_cov = round(ran / len(selected), 4) if selected else 0.0
    conn = by_id.get("connectivity")
    net_cov = None
    if conn and conn.metrics.get("eligible_nets"):
        net_cov = round(conn.metrics.get("connected_nets", 0) / conn.metrics["eligible_nets"], 4)
    geom_cov = None
    tw = by_id.get("track_width")
    if tw and tw.metrics.get("tracks_checked") is not None:
        geom_cov = 1.0 if tw.state in ran_states else 0.0
    sim = by_id.get("simulation")
    sim_cov = sim.metrics.get("simulation_coverage") if sim else None
    model_cov = sim.metrics.get("model_coverage") if sim else None
    return {
        "rule_coverage": rule_cov,
        "net_connectivity_coverage": net_cov,
        "route_geometry_coverage": geom_cov,
        "simulation_coverage": sim_cov,
        "model_coverage": model_cov,
        "checks_ran": ran,
        "checks_selected": len(selected),
        "note": "Coverage values are ratios of eligible items, not a probability that the board works.",
    }


def compute_gate(checks: list[CheckResult]) -> tuple[str, str]:
    critical_ids = {cid for cid, chk in REGISTRY.items() if chk.critical}
    hold_reasons = []
    review_reasons = []
    for c in checks:
        for f in c.findings:
            if f.state == FAIL and f.severity in ("CRITICAL", "ERROR"):
                hold_reasons.append(f"{c.check_id}: {f.title}")
        if c.state in (BLOCKED, UNSUPPORTED, NOT_RUN, INCONCLUSIVE) and c.check_id in critical_ids:
            review_reasons.append(f"critical check {c.check_id} is {c.state}")
        elif c.state in (FAIL, WARNING, BLOCKED, INCONCLUSIVE, UNSUPPORTED):
            review_reasons.append(f"{c.check_id} is {c.state}")
    if hold_reasons:
        return "HOLD", "; ".join(hold_reasons[:5]) + (f" (+{len(hold_reasons) - 5} more)" if len(hold_reasons) > 5 else "")
    if review_reasons:
        return "REVIEW REQUIRED", "; ".join(review_reasons[:6]) + (f" (+{len(review_reasons) - 6} more)" if len(review_reasons) > 6 else "")
    return "SOFTWARE CHECKS PASSED", "All configured and supported software checks passed. This is not a guarantee that the fabricated board will work."


def build_ir_summary(ctx: ProjectContext, waveforms: dict | None = None) -> dict:
    b = ctx.board
    sch = ctx.schematic
    out: dict = {"board": None, "schematic": None, "gerbers": [], "drills": [], "bom": [], "placements": [], "waveforms": waveforms or {}}
    if b is not None:
        out["board"] = {
            "file": b.file, "thickness": b.thickness, "copper_layers": b.copper_layers,
            "outline": [{"pts": e.pts, "kind": e.kind} for e in b.edges],
            "outline_bbox": list(b.outline_bbox()) if b.outline_bbox() else None,
            "tracks": [{"pts": t.pts, "width": t.width, "layer": t.layer, "net": t.net_name, "line": t.line} for t in b.tracks],
            "vias": [{"x": v.x, "y": v.y, "size": v.size, "drill": v.drill, "layers": v.layers, "net": v.net_name} for v in b.vias],
            "pads": [{"ref": fp.ref, "number": p.number, "x": p.x, "y": p.y, "w": p.w, "h": p.h, "rot": p.rot,
                      "shape": p.shape, "ptype": p.ptype, "net": p.net_name, "layers": p.layers, "drill": p.drill}
                     for fp in b.footprints for p in fp.pads],
            "footprints": [{"ref": fp.ref, "value": fp.value, "fp_name": fp.fp_name, "x": fp.x, "y": fp.y,
                            "rot": fp.rot, "layer": fp.layer, "side": fp.side, "courtyard": list(fp.courtyard) if fp.courtyard else None,
                            "models": [{"path": m.path, "resolved": m.resolved, "exists": m.exists,
                                        "bbox": list(model_world_bbox(fp, m)) if model_world_bbox(fp, m) else None}
                                       for m in fp.models]}
                           for fp in b.footprints],
            "zones": [{"net": z.net_name, "layers": z.layers, "filled": {k: v for k, v in z.filled.items()}, "keepout": z.keepout} for z in b.zones],
            "nets": sorted({n for n in b.nets.values() if n}),
        }
    if sch is not None:
        out["schematic"] = {
            "file": sch.file, "symbols": [{"ref": s.ref, "value": s.value, "lib_id": s.lib_id, "x": s.x, "y": s.y,
                                           "rot": s.rot, "is_power": s.is_power, "footprint": s.footprint,
                                           "in_bom": s.in_bom, "on_board": s.on_board, "dnp": s.dnp,
                                           "fields": s.fields,
                                           "pins": [{"number": p.number, "name": p.name, "x": p.x, "y": p.y, "etype": p.etype} for p in s.pins]}
                                          for s in sch.symbols],
            "wires": [{"x1": w.x1, "y1": w.y1, "x2": w.x2, "y2": w.y2} for w in sch.wires],
            "labels": [{"text": l.text, "x": l.x, "y": l.y, "kind": l.kind} for l in sch.labels],
            "nets": {k: [f"{r}.{p}" for r, p in v] for k, v in sch.nets.items()},
        }
    for g in ctx.gerbers:
        st = g.stats()
        out["gerbers"].append({"file": g.file, "layer": g.layer, "ambiguous": g.ambiguous, "units": g.units,
                               "extents": list(g.extents) if g.extents else None, "stats": st,
                               "features": [{"kind": f.kind, "pts": f.pts[:200], "width": f.width, "shape": f.shape,
                                             "w": f.w, "h": f.h, "polarity": f.polarity} for f in g.features[:3000]],
                               "warnings": g.warnings[:10], "errors": g.errors})
    for d in ctx.drills:
        out["drills"].append({"file": d.file, "units": d.units, "format": d.format, "plating": d.plating,
                              "plating_source": d.plating_source, "tools": d.tools,
                              "hits": [{"x": h.x, "y": h.y, "d": h.diameter, "tool": h.tool, "plated": h.plated} for h in d.hits],
                              "slots": [{"x1": s.x1, "y1": s.y1, "x2": s.x2, "y2": s.y2, "d": s.diameter} for s in d.slots],
                              "extents": list(d.extents) if d.extents else None, "warnings": d.warnings})
    out["bom"] = [{"refs": l.refs, "value": l.value, "footprint": l.footprint, "mpn": l.mpn, "qty": l.qty,
                   "line": l.line, "raw": l.raw} for l in ctx.boms]
    out["placements"] = [{"ref": r.ref, "x": r.x, "y": r.y, "rot": r.rot, "side": r.side, "line": r.line} for r in ctx.placements]
    return out


def run_job(job: Job, project_dir: Path, source_dir: Path, manifest: list[dict], candidate: dict,
            options: dict | None = None, on_event=None, cancel_cb=None, toolchain: dict | None = None,
            report_dir: Path | None = None) -> Job:
    """Execute a full verification job. Mutates and returns the job."""
    from . import reports as reports_mod

    options = dict(options or {})
    on_event = on_event or (lambda ev: None)
    cancel_cb = cancel_cb or (lambda: False)
    profile = job.profile or options.get("profile", "Standard")
    manufacturer_name = options.get("manufacturer", DEFAULT_MANUFACTURER)
    manufacturer = dict(MANUFACTURER_PROFILES.get(manufacturer_name) or MANUFACTURER_PROFILES[DEFAULT_MANUFACTURER])
    manufacturer["profile_name"] = manufacturer_name
    job.options = options
    job.status = "running"
    job.started_at = now_iso()
    job.stages = [Stage(id=sid, name=name) for sid, name, _ in STAGES]
    stage_by_id = {s.id: s for s in job.stages}
    toolchain = toolchain or detect_toolchain()
    job.toolchain = toolchain

    def emit(ev: dict):
        try:
            on_event(ev)
        except Exception:
            pass

    try:
        # stage: toolchain + parsing
        st = stage_by_id["toolchain"]
        st.state = "running"
        st.started = time.time()
        emit({"type": "stage", "stage": st.to_dict()})
        ctx = load_project(source_dir, manifest, candidate, project_id=job.project_id)
        job.input_hashes = {m["path"]: m["sha256"] for m in manifest}
        # The board's own design rules win when they are tighter than the fab profile.
        manufacturer = apply_project_rules(manufacturer, ctx.pro_data)
        if manufacturer.get("project_rules"):
            job.options["project_rules_applied"] = manufacturer["project_rules"]
        selected = select_checks(profile, options)
        cache: dict = {}
        # plan units for progress
        total_units = 0
        planned_map = {}
        for cid in selected:
            chk = REGISTRY[cid]
            cctx = CheckContext(project=ctx, profile=profile, options=options, toolchain=toolchain,
                                manufacturer=manufacturer, cache=cache)
            p = max(1, chk.plan_units(cctx))
            planned_map[cid] = p
            total_units += p
        completed_units = 0
        completed_checks = 0
        durations: list[tuple[float, int]] = []
        results: list[CheckResult] = []
        job.progress = {
            "percent": 0.0, "completed_checks": 0, "total_checks": len(selected),
            "current_stage": "toolchain", "current_check": "", "completed_units": 0,
            "total_units": total_units, "eta_seconds": None, "counts": {s: 0 for s in RESULT_STATES},
            "finding_counts": {s: 0 for s in RESULT_STATES},
        }

        def update_progress(done_units: float, current_check: str, stage_id: str):
            pct = round(min(100.0, done_units / total_units * 100.0), 2) if total_units else 100.0
            eta = None
            if len(durations) >= 3:
                total_ms = sum(d for d, _ in durations)
                total_u = sum(u for _, u in durations)
                if total_u > 0:
                    eta = round((total_ms / total_u) * max(0.0, total_units - done_units) / 1000.0, 1)
            counts = {s: 0 for s in RESULT_STATES}
            fcounts = {s: 0 for s in RESULT_STATES}
            for r in results:
                counts[r.state] = counts.get(r.state, 0) + 1
                for f in r.findings:
                    fcounts[f.state] = fcounts.get(f.state, 0) + 1
            job.progress = {
                "percent": pct, "completed_checks": completed_checks, "total_checks": len(selected),
                "current_stage": stage_id, "current_check": current_check,
                "completed_units": round(done_units, 2), "total_units": total_units,
                "eta_seconds": eta, "counts": counts, "finding_counts": fcounts,
            }
            emit({"type": "progress", "progress": job.progress})

        # run checks grouped by stage
        stage_checks: dict[str, list[str]] = {}
        for cid in selected:
            stage_checks.setdefault(check_stage(cid), []).append(cid)
        for sid, sname, _ in STAGES:
            if cancel_cb():
                raise JobCancelled()
            st = stage_by_id[sid]
            if sid in ("repair_planning", "report"):
                continue
            cids = stage_checks.get(sid, [])
            if not cids:
                st.state = "skipped"
                st.message = "No selected checks in this stage"
                emit({"type": "stage", "stage": st.to_dict()})
                continue
            st.state = "running"
            st.started = time.time()
            emit({"type": "stage", "stage": st.to_dict()})
            for cid in cids:
                if cancel_cb():
                    raise JobCancelled()
                chk = REGISTRY[cid]
                planned = planned_map[cid]
                base_completed = completed_units

                def pcb_cb(done, total, _cid=cid, _planned=planned, _base=base_completed, _sid=sid):
                    frac = min(1.0, done / total) if total else 0.0
                    update_progress(_base + frac * _planned, _cid, _sid)

                cctx = CheckContext(project=ctx, profile=profile, options=options, toolchain=toolchain,
                                    manufacturer=manufacturer, progress_cb=pcb_cb, cancel_cb=cancel_cb, cache=cache)
                t0 = time.time()
                try:
                    res = chk.run(cctx)
                except JobCancelled:
                    raise
                except Exception as e:
                    res = CheckResult(check_id=cid, name=chk.name, state=BLOCKED, category=chk.category,
                                      message=f"Check crashed: {type(e).__name__}: {e}",
                                      findings=[Finding(check_id=cid, title=f"Check {cid} crashed", state=BLOCKED,
                                                        severity=WARNING, category=chk.category,
                                                        explanation=f"{type(e).__name__}: {e}",
                                                        why_it_matters="The check did not complete, so its result is unknown.")])
                dur = (time.time() - t0) * 1000.0
                res.planned_units = planned
                res.completed_units = planned
                res.duration_ms = round(dur, 2)
                completed_units += planned
                completed_checks += 1
                durations.append((dur, planned))
                results.append(res)
                job.checks = results
                update_progress(completed_units, cid, sid)
                emit({"type": "check", "check": {"check_id": res.check_id, "name": res.name, "state": res.state,
                                                 "findings": len(res.findings), "message": res.message,
                                                 "duration_ms": res.duration_ms}})
            st.state = "done"
            st.finished = time.time()
            emit({"type": "stage", "stage": st.to_dict()})

        # repair planning
        st = stage_by_id["repair_planning"]
        st.state = "running"
        st.started = time.time()
        emit({"type": "stage", "stage": st.to_dict()})
        all_findings = [f for r in results for f in r.findings]
        from . import repair as repair_mod
        job.repair_plan = repair_mod.plan_repairs(ctx, all_findings, toolchain)
        st.state = "done"
        st.finished = time.time()
        st.message = f"{len(job.repair_plan)} repair option(s)"
        emit({"type": "stage", "stage": st.to_dict()})

        # report generation
        st = stage_by_id["report"]
        st.state = "running"
        st.started = time.time()
        emit({"type": "stage", "stage": st.to_dict()})
        job.checks = results
        job.waveforms = cache.get("waveforms", {})
        job.coverage = compute_coverage(results, selected)
        job.gate, job.gate_reason = compute_gate(results)
        job.ir_summary = build_ir_summary(ctx, job.waveforms)
        job.status = "completed"
        job.finished_at = now_iso()
        job.progress["percent"] = 100.0
        job.progress["current_check"] = ""
        job.progress["eta_seconds"] = 0.0
        if report_dir is not None:
            job.report_hashes = reports_mod.write_reports(job, ctx, report_dir)
        st.state = "done"
        st.finished = time.time()
        emit({"type": "stage", "stage": st.to_dict()})
        emit({"type": "done", "job": {"id": job.id, "status": job.status, "gate": job.gate, "gate_reason": job.gate_reason}})
    except JobCancelled:
        job.status = "cancelled"
        job.finished_at = now_iso()
        for s in job.stages:
            if s.state == "running":
                s.state = "failed"
                s.message = "Cancelled by user"
        emit({"type": "done", "job": {"id": job.id, "status": "cancelled"}})
    except Exception as e:
        job.status = "failed"
        job.error = f"{type(e).__name__}: {e}"
        job.finished_at = now_iso()
        for s in job.stages:
            if s.state == "running":
                s.state = "failed"
                s.message = job.error
        emit({"type": "done", "job": {"id": job.id, "status": "failed", "error": job.error}})
    return job
