"""Security, intake, parser, engine and repair tests for PCB Sentinel."""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import pytest

from pcb_sentinel import intake
from pcb_sentinel.engine.checks.simulation import parse_value
from pcb_sentinel.engine.geometry import item_distance, seg_seg_dist
from pcb_sentinel.engine.orchestrator import (
    compute_coverage, compute_gate, execute_checks, run_job, select_checks,
)
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from pcb_sentinel.engine.repair import apply_repairs, undo_repair
from pcb_sentinel.models import Job, PASS, FAIL, BLOCKED, WARNING, NOT_APPLICABLE, INCONCLUSIVE
from pcb_sentinel.parsers import load_project
from pcb_sentinel.parsers.drill import parse_drill
from pcb_sentinel.parsers.gerber import parse_gerber
from pcb_sentinel.sexpr import SExprError, parse_sexpr
from pcb_sentinel.tools import detect_toolchain


# ---------------- intake / security ----------------

def _zip_with(entries: list[tuple[str, bytes, int | None]]) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data, mode in entries:
            zi = zipfile.ZipInfo(name)
            zi.compress_type = zipfile.ZIP_DEFLATED
            if mode is not None:
                zi.external_attr = mode << 16
            zf.writestr(zi, data)
    buf.seek(0)
    return buf


def _inspect_bytes(data: bytes, tmp_path: Path):
    p = tmp_path / "t.zip"
    p.write_bytes(data)
    return intake.inspect_zip(p)


def test_rejects_path_traversal_and_absolute(tmp_path):
    ok, reason, details = _inspect_bytes(_zip_with([("../evil.txt", b"x", None)]).read(), tmp_path)
    assert not ok and "Path traversal" in details[0]
    ok, reason, details = _inspect_bytes(_zip_with([("/etc/passwd", b"x", None)]).read(), tmp_path)
    assert not ok and "Absolute path" in details[0]


def test_rejects_symlink_and_special_files(tmp_path):
    data = _zip_with([("link", b"/etc/passwd", 0o120777)]).read()
    ok, reason, details = _inspect_bytes(data, tmp_path)
    assert not ok and "Symlink" in details[0]
    data = _zip_with([("fifo", b"x", 0o010644)]).read()
    ok, reason, details = _inspect_bytes(data, tmp_path)
    assert not ok and "Special file" in details[0]


def test_rejects_duplicate_collision_and_encrypted(tmp_path):
    data = _zip_with([("A.txt", b"1", None), ("a.txt", b"2", None)]).read()
    ok, reason, details = _inspect_bytes(data, tmp_path)
    assert not ok and "Duplicate path" in details[0]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("secret.txt", b"data")
    raw = bytearray(buf.getvalue())
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        idx = raw.find(sig)
        if idx >= 0:
            raw[idx + off] |= 0x1
    ok, reason, details = _inspect_bytes(bytes(raw), tmp_path)
    assert not ok and "Encrypted" in details[0]


def test_rejects_malformed_and_bomb_and_limits(tmp_path):
    ok, reason, details = _inspect_bytes(b"this is not a zip", tmp_path)
    assert not ok and "Malformed" in reason
    bomb = _zip_with([("zeros.bin", b"\x00" * (3 * 1024 * 1024), None)]).read()
    ok, reason, details = _inspect_bytes(bomb, tmp_path)
    assert not ok and "compression ratio" in details[0]
    # custom limits
    p = tmp_path / "many.zip"
    p.write_bytes(_zip_with([(f"f{i}.txt", b"x", None) for i in range(6)]).read())
    ok, reason, details = intake.inspect_zip(p, {"max_files": 3})
    assert not ok and "File count" in reason
    ok, reason, details = intake.inspect_zip(p, {"max_depth": 1})[0:2] + (0,)
    assert ok


def test_extract_safe_preserves_nested_non_ascii_and_readonly(tmp_path):
    data = _zip_with([
        ("Root/नमस्ते/board 01.kicad_pcb", b"(kicad_pcb (version 20240108))", None),
        ("Root/readme.txt", b"hello", None),
    ]).read()
    zp = tmp_path / "ok.zip"
    zp.write_bytes(data)
    dest = tmp_path / "out"
    extracted, rejected = intake.extract_zip_safe(zp, dest)
    assert sorted(extracted) == ["Root/readme.txt", "Root/नमस्ते/board 01.kicad_pcb"]
    assert rejected == []
    target = dest / "Root" / "नमस्ते" / "board 01.kicad_pcb"
    assert target.exists()
    assert (target.stat().st_mode & 0o200) == 0  # read-only input


# ---------------- parsers ----------------

def test_sexpr_parser_and_lines():
    root = parse_sexpr('(a (b "x\\"y") 12)\n')
    assert root[0] == "a" and root[1][1] == 'x"y' and root[1].line == 1
    root2 = parse_sexpr("(a\n  (b))")
    assert root2[1].line == 2
    with pytest.raises(SExprError):
        parse_sexpr("(a (b)")
    with pytest.raises(SExprError):
        parse_sexpr("(a) (c)")


def test_value_parser():
    assert parse_value("10k", "R") == 10e3
    assert parse_value("4.7k", "R") == 4700
    assert parse_value("4u7", "C") == pytest.approx(4.7e-6)
    assert parse_value("100nF", "C") == pytest.approx(100e-9)
    assert parse_value("1M", "R") == 1e6
    assert parse_value("10uH", "L") == pytest.approx(10e-6)
    assert parse_value("garbage", "R") is None


def test_gerber_parser_features(tmp_path):
    g = tmp_path / "Demo-F_Cu.gbr"
    g.write_text(
        "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.25*%\n%ADD11R,1.0X0.5*%\n%LPD*%\n"
        "D10*\nX1000000Y2000000D02*\nX3000000Y2000000D01*\nD11*\nX5000000Y5000000D03*\nM02*\n"
    )
    gl = parse_gerber(g, "F.Cu")
    assert gl.units == "mm" and len(gl.apertures) == 2
    stats = gl.stats()
    assert stats["draws"] == 1 and stats["flashes"] == 1
    assert stats["draw_length_mm"] == pytest.approx(2.0)
    assert gl.extents is not None and abs(gl.extents[0] - (1.0 - 0.125)) < 1e-6


def test_drill_parser_plating_and_hits(tmp_path):
    p = tmp_path / "Board-PTH.drl"
    p.write_text("M48\n;FILE_FORMAT=3:3\nFMAT,2\nMETRIC,TZ\nT1C1.0\nT2C0.4\n%\nT1\nX004000Y008730\nT2\nX010000Y027000\nM30\n")
    d = parse_drill(p)
    assert d.plating == "PTH" and d.platform if False else d.format == "3:3"
    assert len(d.hits) == 2
    assert d.hits[0].x == pytest.approx(4.0) and d.hits[0].y == pytest.approx(8.73)
    assert d.hits[1].diameter == pytest.approx(0.4)
    ambiguous = tmp_path / "holes.drl"
    ambiguous.write_text("M48\nMETRIC,TZ\nT1C0.8\n%\nT1\nX001000Y001000\nM30\n")
    d2 = parse_drill(ambiguous)
    assert d2.plating == "ambiguous" and any("ambiguous" in w for w in d2.warnings)


def test_sample_project_parsing(sample_zip, tmp_path):
    source = tmp_path / "src"
    intake.extract_zip_safe(sample_zip, source)
    manifest = intake.build_manifest(source)
    cands = intake.discover_candidates(source, manifest)
    assert len(cands) == 1
    ctx = load_project(source, manifest, cands[0], "T1")
    assert ctx.schematic is not None and ctx.board is not None
    # schematic connectivity: expected nets
    nets = set(ctx.schematic.nets)
    assert {"+5V", "GND", "LED_A", "FILT", "DIV_OUT", "+3V3"}.issubset(nets)
    assert ("R2", "2") in ctx.schematic.nets["FILT"] and ("J2", "1") in ctx.schematic.nets["FILT"]
    assert ("U1", "3") in ctx.schematic.nets["+3V3"]
    # PCB structure
    assert len(ctx.board.footprints) == 11 and len(ctx.board.vias) == 5
    assert ctx.board.outline_bbox() == (0.0, 0.0, 40.0, 30.0)
    r1 = ctx.board.refs()["R1"]
    assert r1.models and r1.models[0].exists is True
    assert ctx.board.refs()["U1"].models[0].exists is False
    # net classes
    assert ctx.netclass_map["+5V"].name == "Power"
    assert ctx.netclass_map["GND"].name == "Default"
    # manufacturing artifacts
    layers = {g.layer for g in ctx.gerbers}
    assert {"F.Cu", "B.Cu", "F.Mask", "B.Mask", "F.Silkscreen", "F.Paste", "Edge.Cuts"} <= layers
    assert len(ctx.drills) == 2
    assert {d.plating for d in ctx.drills} == {"PTH", "NPTH"}
    assert len(ctx.boms) == 11 and len(ctx.placements) == 10
    # BOM parse details
    assert ctx.boms[0].refs == ["R1"] and ctx.boms[0].qty == 2


def test_connectivity_route_graph(sample_zip, tmp_path):
    source = tmp_path / "src"
    intake.extract_zip_safe(sample_zip, source)
    manifest = intake.build_manifest(source)
    cand = intake.discover_candidates(source, manifest)[0]
    ctx = load_project(source, manifest, cand, "T2")
    from pcb_sentinel.engine.route_graph import RouteGraph
    rg = RouteGraph.build(ctx.board)
    assert rg.nets["+5V"].connected is True
    assert rg.nets["+3V3"].connected is True
    assert rg.nets["GND"].connected is True
    assert rg.nets["LED_A"].connected is True
    assert rg.nets["FILT"].connected is False
    assert len(rg.nets["FILT"].dangling_endpoints) == 1
    assert len(rg.nets["GND"].orphan_components) == 1
    assert rg.stats["eligible_nets"] == 6
    assert rg.stats["eligible_nets"] - rg.stats["open_nets"] == 5


def test_geometry_helpers():
    assert seg_seg_dist((0, 0), (1, 0), (0, 1), (1, 1)) == pytest.approx(1.0)
    assert seg_seg_dist((0, 0), (2, 0), (1, -1), (1, 1)) == 0.0
    a = {"kind": "seg", "x1": 0, "y1": 0, "x2": 10, "y2": 0, "hw": 0.5}
    b = {"kind": "circle", "cx": 5, "cy": 2, "r": 0.4}
    assert item_distance(b, a) == pytest.approx(1.1)
    assert item_distance(a, b) == pytest.approx(1.1)
    r = {"kind": "rect", "cx": 5, "cy": 0.8, "w": 1.0, "h": 1.0}
    assert item_distance(a, r) == pytest.approx(0.3 - 0.5)


# ---------------- engine / checks ----------------

def _load_sample_ctx(sample_zip, tmp_path):
    source = tmp_path / "src"
    if not source.exists():
        intake.extract_zip_safe(sample_zip, source)
    manifest = intake.build_manifest(source)
    cand = intake.discover_candidates(source, manifest)[0]
    return load_project(source, manifest, cand, "T-ENG"), source, manifest, cand


def test_profile_selection_and_states(sample_zip, tmp_path):
    assert "simulation" not in select_checks("Standard")
    assert "simulation" in select_checks("Deep")
    assert "highspeed" in select_checks("High-Speed")
    assert "gerber_vs_pcb" in select_checks("Manufacturing")
    assert set(select_checks("Custom", {"checks": ["connectivity", "clearance"]})) == {"connectivity", "clearance"}


def test_execute_checks_detects_defects(sample_zip, tmp_path, monkeypatch, no_external_tools):
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_KICAD_CLI", raising=False)
    ctx, source, manifest, cand = _load_sample_ctx(sample_zip, tmp_path)
    tc = detect_toolchain()
    checks, cache = execute_checks(ctx, "Deep", {"manufacturer": "generic-2layer"}, tc, MANUFACTURER_PROFILES["generic-2layer"])
    by = {c.check_id: c for c in checks}
    assert by["track_width"].state == FAIL and len(by["track_width"].findings) == 1
    assert by["track_width"].findings[0].observed == 0.1
    assert by["clearance"].state == FAIL and len(by["clearance"].findings) == 1
    assert by["clearance"].findings[0].observed == pytest.approx(0.175)
    assert by["connectivity"].state == FAIL
    titles = [f.title for f in by["connectivity"].findings]
    assert any("Open connection on net FILT" in t for t in titles)
    assert any("Orphan copper island" in t for t in titles)
    assert any("Dangling" in t for t in titles)
    assert by["native_erc"].state == BLOCKED
    assert by["native_drc"].state == BLOCKED
    assert by["gerber_completeness"].state == PASS
    gvp = by["gerber_vs_pcb"]
    assert gvp.state == FAIL and any("outline mismatch" in f.title for f in gvp.findings)
    assert by["drill_vs_pcb"].state == PASS and by["drill_vs_pcb"].metrics["matched"] == 9
    assert by["sch_pcb_parity"].state == FAIL
    assert any("C1.2" in f.title for f in by["sch_pcb_parity"].findings)
    assert by["bom_vs_pcb"].state == FAIL
    assert by["placement_vs_pcb"].state == FAIL
    assert by["annular_ring"].state == FAIL
    assert by["models3d"].state == WARNING
    sim = by["simulation"]
    assert sim.state == BLOCKED  # ngspice missing, analytical estimates still computed
    assert sim.metrics["analytical"] == 2 and sim.metrics["simulated"] == 0
    assert "rc_lp_R2_C1" in cache["waveforms"] and "div_R3_R4" in cache["waveforms"]
    assert cache["waveforms"]["rc_lp_R2_C1"]["source"] == "analytically_estimated"
    sim_titles = [f.title for f in sim.findings]
    assert any("RC low-pass" in t and "1591.5" in t for t in sim_titles)
    assert any("Voltage divider" in t and "1.599" in t for t in sim_titles)
    assert any("ngspice is not installed" in t for t in sim_titles)
    assert any("No SPICE model for U1" in f.title for f in sim.findings)
    gate, reason = compute_gate(checks)
    assert gate == "HOLD"
    cov = compute_coverage(checks, select_checks("Deep"))
    assert cov["net_connectivity_coverage"] == 1.0
    assert cov["simulation_coverage"] == 0.0
    assert cov["rule_coverage"] < 1.0
    # not-run / not-applicable honesty
    for c in checks:
        if c.state == PASS:
            assert not any(f.state == FAIL for f in c.findings)


def test_gate_review_required_when_only_blocked(tmp_path):
    from pcb_sentinel.models import CheckResult
    checks = [CheckResult(check_id="native_erc", name="ERC", state=BLOCKED)]
    gate, reason = compute_gate(checks)
    assert gate == "REVIEW REQUIRED" and "native_erc" in reason
    checks = [CheckResult(check_id="native_erc", name="ERC", state=PASS),
              CheckResult(check_id="connectivity", name="conn", state=PASS),
              CheckResult(check_id="simulation", name="sim", state=NOT_APPLICABLE)]
    gate, reason = compute_gate(checks)
    assert gate == "SOFTWARE CHECKS PASSED" and "not a guarantee" in reason


def test_ngspice_adapter_with_fake_binary(sample_zip, tmp_path, fake_ngspice):
    ctx, source, manifest, cand = _load_sample_ctx(sample_zip, tmp_path)
    tc = detect_toolchain()
    assert tc["ngspice"]["available"] is True
    checks, cache = execute_checks(ctx, "Deep", {"manufacturer": "generic-2layer"}, tc, MANUFACTURER_PROFILES["generic-2layer"])
    sim = next(c for c in checks if c.check_id == "simulation")
    assert sim.metrics["simulated"] == 2 and sim.metrics["analytical"] == 0
    wf = cache["waveforms"]["rc_lp_R2_C1"]
    assert wf["source"] == "simulated" and len(wf["time"]) == 21
    assert any(f.title.startswith("RC low-pass") and f.evidence_type == "simulated" for f in sim.findings)
    assert any(f.title.startswith("Voltage divider") and f.evidence_type == "simulated" for f in sim.findings)
    # ngspice ran, but active models are missing -> INCONCLUSIVE, not PASS
    assert sim.state == INCONCLUSIVE


def test_run_job_reports_and_bundle_roundtrip(sample_zip, tmp_path):
    source = tmp_path / "source"
    intake.extract_zip_safe(sample_zip, source)
    manifest = intake.build_manifest(source)
    cand = intake.discover_candidates(source, manifest)[0]
    job = Job(project_id="P-TEST", profile="Standard")
    events = []
    report_dir = tmp_path / "report"
    job = run_job(job, tmp_path, source, manifest, cand, options={"manufacturer": "generic-2layer"},
                  on_event=events.append, report_dir=report_dir)
    assert job.status == "completed"
    assert job.gate == "HOLD"
    assert job.progress["percent"] == 100.0
    assert job.progress["completed_checks"] == job.progress["total_checks"]
    assert any(e.get("type") == "progress" for e in events) and events[-1]["type"] == "done"
    # reports
    for name in ("report.html", "report.json", "findings.csv", "report.pdf"):
        assert (report_dir / name).exists() and job.report_hashes[name]
    assert (report_dir / "report.pdf").read_bytes().startswith(b"%PDF-1.4")
    html = (report_dir / "report.html").read_text(encoding="utf-8")
    assert "HOLD" in html and "PCB Sentinel" in html and "do not guarantee" in html.lower()
    data = json.loads((report_dir / "report.json").read_text(encoding="utf-8"))
    assert data["gate"] == "HOLD" and data["limitations"]
    csv_text = (report_dir / "findings.csv").read_text(encoding="utf-8")
    assert "Unconnected pin R6.2" in csv_text
    # repair plan has Tier A actions
    auto = [a for a in job.repair_plan if a["auto_applicable"]]
    kinds = {a["kind"] for a in auto}
    assert {"fix_track_width", "remove_orphan_track", "fix_bom_qty"} <= kinds
    # bundle + round trip
    from pcb_sentinel.engine.bundle import build_bundle
    rec = {"id": "P-TEST", "name": cand["name"], "working_dir": ""}
    bundle = build_bundle(job, rec, tmp_path, source, report_dir, tmp_path / "bundle.zip")
    assert bundle.exists()
    with zipfile.ZipFile(bundle) as zf:
        names = set(zf.namelist())
        assert "README.md" in names and "reports/report.html" in names and "manifest.json" in names
        assert "project/DemoBoard/DemoBoard.kicad_pcb" in names
    # re-upload bundle -> project is rediscovered with evidence
    rt_src = tmp_path / "roundtrip"
    intake.extract_zip_safe(bundle, rt_src)
    rt_manifest = intake.build_manifest(rt_src)
    rt_cands = intake.discover_candidates(rt_src, rt_manifest)
    assert len(rt_cands) == 1
    types = {m["type"] for m in rt_manifest}
    assert {"kicad_pcb", "kicad_schematic", "gerber", "excellon_drill", "bom", "placement", "prior_report"} <= types or "pdf" in types


# ---------------- repair ----------------

def test_repair_requires_approval_and_revalidates(sample_zip, tmp_path):
    source = tmp_path / "source"
    intake.extract_zip_safe(sample_zip, source)
    manifest = intake.build_manifest(source)
    cand = intake.discover_candidates(source, manifest)[0]
    job = Job(project_id="P-REP", profile="Standard")
    report_dir = tmp_path / "report"
    job = run_job(job, tmp_path, source, manifest, cand, options={"manufacturer": "generic-2layer"}, report_dir=report_dir)
    orig_hash = intake.sha256_file(source / "DemoBoard" / "DemoBoard.kicad_pcb")
    width_action = next(a for a in job.repair_plan if a["kind"] == "fix_track_width")
    orphan_action = next(a for a in job.repair_plan if a["kind"] == "remove_orphan_track")
    manual = next(a for a in job.repair_plan if not a["auto_applicable"])
    tc = detect_toolchain()
    with pytest.raises(ValueError):
        apply_repairs(tmp_path, source, manifest, cand, job, [width_action["id"]], False, tc, options=job.options)
    with pytest.raises(ValueError):
        apply_repairs(tmp_path, source, manifest, cand, job, [manual["id"]], True, tc, options=job.options)
    txn = apply_repairs(tmp_path, source, manifest, cand, job, [width_action["id"], orphan_action["id"]], True, tc, options=job.options)
    assert txn["status"] == "applied", txn.get("regression")
    assert any("width 0.1 -> 0.25" in n for n in txn["notes"])
    assert "(width 0.25)" in txn["diff"] and "-(segment" in txn["diff"].replace("-  (segment", "-(segment")
    assert txn["regression"]["new_errors"] == []
    resolved_titles = [f["title"] for f in txn["regression"]["resolved_findings"]]
    assert any("Track width 0.100" in t for t in resolved_titles)
    assert any("Orphan copper island" in t for t in resolved_titles)
    # original source untouched (read-only, same hash)
    assert intake.sha256_file(source / "DemoBoard" / "DemoBoard.kicad_pcb") == orig_hash
    # working copy has the fix
    work_pcb = tmp_path / txn["work_dir"] / "DemoBoard" / "DemoBoard.kicad_pcb"
    assert "(width 0.25)" in work_pcb.read_text(encoding="utf-8")
    # after checks: width and orphan findings gone
    after_checks = {c["check_id"]: c for c in txn["after_checks"]}
    assert not any("Track width 0.100" in f["title"] for f in after_checks["track_width"]["findings"])
    assert not any("Orphan copper island" in f["title"] for f in after_checks["connectivity"]["findings"])
    # undo restores job state
    job.repair_txns.append(txn)
    before_states = {c.check_id: c.state for c in job.checks}
    undo = undo_repair(job, txn["id"])
    assert undo["status"] == "undone"
    assert {c.check_id: c.state for c in job.checks} == before_states


def test_repair_rejected_when_it_introduces_new_error(sample_zip, tmp_path):
    source = tmp_path / "source"
    intake.extract_zip_safe(sample_zip, source)
    manifest = intake.build_manifest(source)
    cand = intake.discover_candidates(source, manifest)[0]
    job = Job(project_id="P-REJ", profile="Standard")
    job = run_job(job, tmp_path, source, manifest, cand, options={"manufacturer": "generic-2layer"}, report_dir=tmp_path / "rep")
    bad = {
        "id": "R-BAD", "tier": "A", "kind": "fix_track_width", "title": "Shrink track too far",
        "description": "test", "file": "DemoBoard/DemoBoard.kicad_pcb",
        "params": {"track_index": 0, "new_width": 0.02, "line": next(
            f.source_line for f in next(c for c in job.checks if c.check_id == "track_width").findings
            if "LED_A" in f.title)},
        "auto_applicable": True, "risk": "low", "finding_ids": [], "status": "proposed",
    }
    # make it target the narrow LED_A track via its real line
    led_f = next(f for f in next(c for c in job.checks if c.check_id == "track_width").findings if "LED_A" in f.title)
    bad["params"]["line"] = led_f.source_line
    bad["params"]["new_width"] = 0.02
    job.repair_plan.append(bad)
    txn = apply_repairs(tmp_path, source, manifest, cand, job, [bad["id"]], True, detect_toolchain(), options=job.options)
    assert txn["status"] == "rejected"
    assert txn["regression"]["new_errors"]
    # original working tree unaffected: no working dir accepted
    assert "work/" in txn["work_dir"] and not (tmp_path / "accepted").exists()


# ---------------- API ----------------

def test_api_import_run_report_repair_undo(sample_zip, no_external_tools):
    from fastapi.testclient import TestClient
    from pcb_sentinel.api import main as api_main
    client = TestClient(api_main.app)
    assert client.get("/api/health").status_code == 200
    prof = client.get("/api/profiles").json()
    assert "Standard" in prof["profiles"] and len(prof["checks"]) >= 20
    data = sample_zip.read_bytes()
    r = client.post("/api/projects/import", files={"file": ("DemoBoard.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ready"
    pid = body["project"]["id"]
    assert body["import"]["capabilities"]["gerber"] is True
    # rejected archive over API
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", b"x")
    r = client.post("/api/projects/import", files={"file": ("evil.zip", bad.getvalue(), "application/zip")})
    assert r.status_code == 400 and "Path traversal" in r.text
    # create job
    r = client.post(f"/api/projects/{pid}/jobs", json={"profile": "Deep", "manufacturer": "generic-2layer", "options": {}})
    assert r.status_code == 200
    jid = r.json()["job_id"]
    job = None
    for _ in range(120):
        time.sleep(0.1)
        job = client.get(f"/api/jobs/{jid}").json()["job"]
        if job["status"] in ("completed", "failed", "cancelled"):
            break
    assert job and job["status"] == "completed", job
    assert job["gate"] == "HOLD"
    findings = client.get(f"/api/jobs/{jid}/findings?state=FAIL").json()
    assert findings["count"] > 5
    ir = client.get(f"/api/jobs/{jid}/ir").json()["ir"]
    assert len(ir["board"]["tracks"]) == 32 and len(ir["schematic"]["symbols"]) >= 13
    wf = client.get(f"/api/jobs/{jid}/waveforms").json()["waveforms"]
    assert "rc_lp_R2_C1" in wf and len(wf["rc_lp_R2_C1"]["time"]) == 101
    for fmt, ctype in (("html", "text/html"), ("json", "application/json"), ("csv", "text/csv"), ("pdf", "application/pdf")):
        rr = client.get(f"/api/jobs/{jid}/report?format={fmt}")
        assert rr.status_code == 200 and ctype in rr.headers["content-type"]
    rb = client.get(f"/api/jobs/{jid}/bundle")
    assert rb.status_code == 200 and rb.content[:2] == b"PK"
    # approve repair
    plan = job["repair_plan"]
    action = next(a for a in plan if a["kind"] == "fix_track_width" and a["auto_applicable"])
    r = client.post(f"/api/jobs/{jid}/repairs/apply", json={"action_ids": [action["id"]], "approve": False})
    assert r.status_code == 400
    r = client.post(f"/api/jobs/{jid}/repairs/apply", json={"action_ids": [action["id"]], "approve": True})
    assert r.status_code == 200, r.text
    txn = r.json()["transaction"]
    assert txn["status"] == "applied"
    assert "Track width 0.100" not in json.dumps(r.json()["job"])
    # undo
    r = client.post(f"/api/jobs/{jid}/repairs/undo", json={"txn_id": txn["id"]})
    assert r.status_code == 200 and r.json()["transaction"]["status"] == "undone"
    # events available for SSE replay
    ev = client.get(f"/api/jobs/{jid}/events").json()["events"]
    assert any(e["type"] == "done" for e in ev)


def test_api_multiple_candidates_need_selection(tmp_path):
    from fastapi.testclient import TestClient
    from pcb_sentinel.api import main as api_main
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("BoardA/BoardA.kicad_pcb", "(kicad_pcb (version 20240108) (layers (0 \"F.Cu\" signal) (31 \"B.Cu\" signal)) (net 1 \"GND\"))")
        zf.writestr("BoardB/BoardB.kicad_pcb", "(kicad_pcb (version 20240108) (layers (0 \"F.Cu\" signal) (31 \"B.Cu\" signal)) (net 1 \"GND\"))")
    client = TestClient(api_main.app)
    r = client.post("/api/projects/import", files={"file": ("multi.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "needs_selection" and len(body["candidates"]) == 2
    pid = body["project"]["id"]
    r = client.post(f"/api/projects/{pid}/jobs", json={"profile": "Quick"})
    assert r.status_code == 400
    sel = body["candidates"][1]["id"]
    r = client.post(f"/api/projects/{pid}/select", json={"candidate_id": sel})
    assert r.status_code == 200 and r.json()["project"]["status"] == "ready"
