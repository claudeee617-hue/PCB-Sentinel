"""v1.3 features: staged kicad-cli runs, silk text analysis, mask bridging/via openings,
per-pad mask margins, and Tier B/C repairs. Real tools are replaced by strict fake scripts."""
from __future__ import annotations

import shutil
import stat

import pytest

from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from pcb_sentinel.engine.repair import _apply_fix_mask_margin, _apply_fix_silk_width, _apply_kicad_export, apply_repairs, _apply_assign_pad_net
from pcb_sentinel.engine.orchestrator import run_job
from pcb_sentinel.intake import build_manifest, extract_zip_safe
from pcb_sentinel.models import Job, PASS, WARNING
from pcb_sentinel.parsers import ProjectContext
from pcb_sentinel.parsers.kicad_pcb import parse_pcb
from pcb_sentinel.tools import detect_toolchain
from test_intake_and_parsers import _load_sample_ctx

HEADER = """(kicad_pcb (version 20240108) (generator "pcbnew")
  (general (thickness 1.6))
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user) (37 "F.SilkS" user)
          (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user))
  %s
  (net 0 "") (net 1 "A") (net 2 "B")
"""


def _pad(num, x, y=0, w=0.6, h=0.6, net=(1, "A"), extra=""):
    return (f'(pad "{num}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask") '
            f'(net {net[0]} "{net[1]}") {extra})')


def _board(tmp_path, body, setup="(setup (pad_to_mask_clearance 0))", extra="", name="t.kicad_pcb"):
    ref = '(property "Reference" "X1" (at 0 -2) (layer "F.Fab"))'
    text = HEADER % setup + f'  (footprint "X" (layer "F.Cu") (at 10 10)\n{ref}\n{body}\n  )\n{extra})\n'
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return parse_pcb(f)


def _run(check_id, board, options=None):
    ctx = CheckContext(project=ProjectContext(board=board), options=options or {},
                       manufacturer=MANUFACTURER_PROFILES["generic-2layer"])
    return REGISTRY[check_id].run(ctx)


# ---------------- kicad-cli staging (fake chroot-style wrapper) ----------------

FAKE_KICAD = r"""#!/bin/sh
if [ "$1" = "version" ]; then echo "9.0.3"; exit 0; fi
# Fake chroot wrapper: every path argument must be absolute and under /tmp, /home or /mnt.
for a in "$@"; do
  case "$a" in
    /*) case "$a" in /tmp/*|/home/*|/mnt/*) ;; *) echo "chroot: cannot see $a" >&2; exit 12;; esac ;;
    */*|*.json|*.kicad_pcb|*.kicad_sch) echo "relative path rejected: $a" >&2; exit 13 ;;
  esac
done
cmd="$1/$2/$3"
if [ "$1/$2/$3" = "pcb/drc/--format" ]; then
  OUT="$6"; IN="$7"
  [ -f "$IN" ] || { echo "missing input $IN" >&2; exit 14; }
  cat > "$OUT" <<'JSON'
{"violations":[{"type":"clearance","severity":"error","description":"Clearance violation (fake KiCad 9)","items":[{"description":"Pad 1 [GND] of U1 on F.Cu","pos":{"x":10,"y":20,"layer":"F.Cu"}}]}],"unconnected_items":[],"schematic_parity":[]}
JSON
  exit 0
fi
if [ "$1/$2/$3" = "sch/erc/--format" ]; then
  OUT="$6"; IN="$7"
  [ -f "$IN" ] || { echo "missing input $IN" >&2; exit 14; }
  cat > "$OUT" <<'JSON'
{"sheets":[{"violations":[{"type":"pin_not_connected","severity":"error","description":"Pin not connected (fake KiCad 9)","items":[{"description":"R6 pin 2","pos":{"x":1,"y":2}}]}]}]}
JSON
  exit 0
fi
if [ "$1/$2/$3" = "pcb/export/gerbers" ]; then
  OUT="$5"; IN="$6"
  [ -f "$IN" ] || { echo "missing input $IN" >&2; exit 14; }
  echo "G04 fake gerber*" > "${OUT}F_Cu.gbr"
  exit 0
fi
if [ "$1/$2/$3" = "pcb/export/drill" ]; then
  OUT="$5"; IN="$6"
  [ -f "$IN" ] || { echo "missing input $IN" >&2; exit 14; }
  echo "M48 fake drill" > "${OUT}DemoBoard-PTH.drl"
  exit 0
fi
echo "unexpected fake kicad args: $@" >&2; exit 15
"""


@pytest.fixture()
def fake_kicad9(tmp_path, monkeypatch):
    script = tmp_path / "kicad-cli-9"
    script.write_text(FAKE_KICAD, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PCB_SENTINEL_KICAD_CLI", str(script))
    monkeypatch.delenv("PCB_SENTINEL_NGSPICE", raising=False)
    return script


def test_toolchain_reads_version_and_native_checks_run_staged(sample_zip, tmp_path, fake_kicad9):
    ctx, source, manifest, cand = _load_sample_ctx(sample_zip, tmp_path)
    from pcb_sentinel.engine.orchestrator import execute_checks
    tc = detect_toolchain()
    assert tc["kicad-cli"]["available"] and tc["kicad-cli"]["version"] == "9.0.3"
    checks, _ = execute_checks(ctx, "Standard", {"manufacturer": "generic-2layer"}, tc, MANUFACTURER_PROFILES["generic-2layer"])
    by = {c.check_id: c for c in checks}
    assert by["native_drc"].state == "FAIL"
    assert any("DRC: clearance" in f.title for f in by["native_drc"].findings)
    assert by["native_erc"].state == "FAIL"
    assert any("ERC: pin_not_connected" in f.title for f in by["native_erc"].findings)
    # staging dir is removed after the run
    assert not list(tmp_path.glob("pcbs_drc_*"))


def test_kicad_export_repair_runs_in_absolute_stage(sample_zip, tmp_path, fake_kicad9):
    source = tmp_path / "source"
    extract_zip_safe(sample_zip, source)
    work = tmp_path / "work_copy"
    shutil.copytree(source, work)
    tc = detect_toolchain()
    msg, files = _apply_kicad_export(work, "DemoBoard/DemoBoard.kicad_pcb", tc)
    assert "regenerated" in msg
    assert "gerbers/F_Cu.gbr" in files and "gerbers/DemoBoard-PTH.drl" in files
    assert (work / "gerbers" / "F_Cu.gbr").exists()


# ---------------- silkscreen text ----------------

def test_silk_text_width_and_overlap(tmp_path):
    # property text at footprint centre (pad 1 is at 10,10), thin 0.08 mm stroke
    text = ('(property "Reference" "X1" (at 0 0) (layer "F.SilkS") '
            '(effects (font (size 1 1) (thickness 0.08))))')
    body = _pad(1, 0) + "\n" + text
    b = _board(tmp_path, body)
    assert len(b.silk_texts) == 1
    t = b.silk_texts[0]
    assert (t.layer, t.text, t.width, t.height, t.ref) == ("F.Silkscreen", "X1", pytest.approx(0.08), 1.0, "X1")
    assert t.x == pytest.approx(10.0) and t.y == pytest.approx(10.0)
    r = _run("silk_width", b)
    assert r.state == WARNING and r.metrics["text_analysed"] is True
    assert any("text stroke 0.080" in f.title and f.repair_action.startswith("fix_silk_width:") for f in r.findings)
    r = _run("silk_over_pad", b)
    assert r.state == WARNING
    f = next(f for f in r.findings if "text 'X1'" in f.title)
    assert "X1.1" in f.title and f.confidence == "medium"


def test_silk_text_clear_hidden_and_other_side(tmp_path):
    clear = ('(property "Reference" "X1" (at 0 -3) (layer "F.SilkS") '
             '(effects (font (size 1 1) (thickness 0.15))))')
    b = _board(tmp_path, _pad(1, 0) + "\n" + clear)
    assert _run("silk_over_pad", b).state == PASS
    assert _run("silk_width", b).state == PASS
    hidden = ('(property "Reference" "X1" (at 0 0) (layer "F.SilkS") (hide yes) '
              '(effects (font (size 1 1) (thickness 0.05))))')
    b = _board(tmp_path, _pad(1, 0) + "\n" + hidden)
    assert b.silk_texts == []
    back = ('(property "Reference" "X1" (at 0 0) (layer "B.SilkS") '
            '(effects (font (size 1 1) (thickness 0.15))))')
    assert _run("silk_over_pad", _board(tmp_path, _pad(1, 0) + "\n" + back)).state == PASS


# ---------------- mask: per-pad margin, via tenting, bridging ----------------

def test_per_pad_mask_margin_override(tmp_path):
    body = _pad(1, 0) + "\n" + _pad(2, 0.7, net=(2, "B"), extra="(solder_mask_margin 0)")
    b = _board(tmp_path, body, setup="(setup (pad_to_mask_clearance 0.06))")
    assert b.footprints[0].pads[1].mask_margin == pytest.approx(0.0)
    assert b.footprints[0].pads[0].mask_margin is None
    # web = 0.1 - 0.06 (pad 1) - 0.0 (pad 2) = 0.04 -> sliver, not overlap
    r = _run("mask_sliver", b)
    assert r.state == WARNING
    f = r.findings[0]
    assert "Solder-mask web 0.040" in f.title and f.severity == "WARNING"
    assert f.repair_action == "fix_mask_margin:X1.1,X1.2"
    assert f.refs["pad_lines"]["X1.2"] == b.footprints[0].pads[1].line


def test_via_openings_with_tenting(tmp_path):
    pad = _pad(1, 0)
    via_open = '(via (at 10.65 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2 "B") (tenting none))'
    via_tented = '(via (at 10.65 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2 "B"))'
    b = _board(tmp_path, pad, extra=via_open)
    assert b.vias[0].tenting == "none"
    r = _run("mask_sliver", b)
    assert r.state == WARNING and any("via@(10.65,10)" in f.title for f in r.findings)
    b = _board(tmp_path, pad, extra=via_tented, name="t2.kicad_pcb")
    assert _run("mask_sliver", b).state == PASS  # tented by default, no mask opening


def test_mask_bridge_track_and_zone(tmp_path):
    pad = _pad(1, 0)  # opening x 9.7..10.3, y 9.7..10.3
    through = '(segment (start 10 9.2) (end 10 10.8) (width 0.2) (layer "F.Cu") (net 2))'
    b = _board(tmp_path, pad, extra=through)
    r = _run("mask_bridge", b)
    assert r.state == "FAIL"
    f = next(f for f in r.findings if "exposes copper on net B" in f.title)
    assert f.severity == "ERROR" and "track" in f.title
    clear = '(segment (start 10.9 9) (end 10.9 11) (width 0.2) (layer "F.Cu") (net 2))'
    b = _board(tmp_path, pad, extra=clear, name="t3.kicad_pcb")
    assert _run("mask_bridge", b).state == PASS
    zone = ('(zone (net 2) (net_name "B") (layer "F.Cu") (polygon (pts (xy 9 9) (xy 11 9) (xy 11 11) (xy 9 11))) '
            '(filled_polygon (layer "F.Cu") (pts (xy 9 9) (xy 11 9) (xy 11 11) (xy 9 11))))')
    b = _board(tmp_path, pad, extra=zone, name="t4.kicad_pcb")
    r = _run("mask_bridge", b)
    assert r.state == "FAIL" and any("zone fill" in f.title for f in r.findings)


# ---------------- Tier B / C repairs ----------------

def test_tier_bc_repairs_on_demo_board(sample_zip, tmp_path):
    source = tmp_path / "source"
    extract_zip_safe(sample_zip, source)
    manifest = build_manifest(source)
    cand = __import__("pcb_sentinel.intake", fromlist=["discover_candidates"]).discover_candidates(source, manifest)[0]
    job = Job(project_id="P-V13", profile="Standard")
    job = run_job(job, tmp_path, source, manifest, cand, options={"manufacturer": "generic-2layer"}, report_dir=tmp_path / "rep")
    tc = detect_toolchain()
    by_kind = {}
    for a in job.repair_plan:
        by_kind.setdefault(a["kind"], []).append(a)
    assert "remove_dangling_track" in by_kind and "fix_via_size" in by_kind
    assert "assign_pad_net" in by_kind and by_kind["assign_pad_net"][0]["tier"] == "C"
    assert not any(a["kind"] == "manual" and "refill" in a["title"].lower() for a in job.repair_plan)
    # Tier C: assign the mismatched pad C1.2 to its schematic net
    c_act = next(a for a in by_kind["assign_pad_net"] if a["params"]["ref"] == "C1" and a["params"]["pin"] == "2")
    txn = apply_repairs(tmp_path, source, manifest, cand, job, [c_act["id"]], True, tc, options=job.options)
    # The pad is moved to GND (as the schematic says) but no GND copper reaches it yet, so the
    # regression gate must reject the Tier C change instead of silently opening GND.
    assert txn["status"] == "rejected"
    assert any("C1.2 net -> GND" in n for n in txn["notes"])
    assert any("Open connection on net GND" in e["title"] for e in txn["regression"]["new_errors"])
    # The edit itself is deterministic: a pad with a wrong net gets the net token rewritten.
    f = tmp_path / "padnet.kicad_pcb"
    f.write_text('(kicad_pcb\n  (net 0 "")\n  (net 2 "GND")\n  (footprint "X" (at 0 0)\n'
                 '    (pad "2" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 7 "OLD"))\n  )\n)\n', encoding="utf-8")
    msg = _apply_assign_pad_net(f, {"ref": "X", "pin": "2", "net": "GND", "line": 5})
    assert "net -> GND (net 2)" in msg and '(net 2 "GND")' in f.read_text(encoding="utf-8")
    # Tier B: remove dangling track
    d_act = by_kind["remove_dangling_track"][0]
    txn2 = apply_repairs(tmp_path, source, manifest, cand, job, [d_act["id"]], True, tc, options=job.options)
    assert txn2["status"] == "applied", txn2["regression"]
    assert any("dangling" in f["title"].lower() for f in txn2["regression"]["resolved_findings"])
    # Tier B: enlarge the via to satisfy the annular ring
    v_act = next(a for a in by_kind["fix_via_size"] if "0.660" in a["title"])
    txn3 = apply_repairs(tmp_path, source, manifest, cand, job, [v_act["id"]], True, tc, options=job.options)
    assert txn3["status"] == "applied", txn3["regression"]
    assert any("annular" in f["title"].lower() for f in txn3["regression"]["resolved_findings"])


def test_silk_width_and_mask_margin_edits(tmp_path):
    src = ('(kicad_pcb\n  (footprint "X" (layer "F.Cu") (at 10 10)\n'
           '    (property "Reference" "X1" (at 0 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.05))))\n'
           '    (fp_line (start -1 -1) (end 1 -1) (stroke (width 0.08) (type solid)) (layer "F.SilkS"))\n'
           '    (pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu" "F.Mask") (net 1 "A"))\n'
           '  )\n  (net 1 "A")\n)\n')
    f = tmp_path / "e.kicad_pcb"
    f.write_text(src, encoding="utf-8")
    lines = src.splitlines()
    text_line = next(i + 1 for i, l in enumerate(lines) if "thickness" in l)
    line_line = next(i + 1 for i, l in enumerate(lines) if "fp_line" in l)
    pad_line = next(i + 1 for i, l in enumerate(lines) if '(pad "1"' in l)
    assert "0.12" in _apply_fix_silk_width(f, {"line": text_line, "new_width": 0.12, "ckind": "text"})
    assert "0.15" in _apply_fix_silk_width(f, {"line": line_line, "new_width": 0.15, "ckind": "line"})
    out = f.read_text(encoding="utf-8")
    assert "(thickness 0.12)" in out and "(width 0.15)" in out
    _apply_fix_mask_margin(f, {"labels": ["X1.1"], "lines": {"X1.1": pad_line}})
    out2 = f.read_text(encoding="utf-8")
    assert '(solder_mask_margin 0))' in out2
    _apply_fix_mask_margin(f, {"labels": ["X1.1"], "lines": {"X1.1": pad_line}})
    assert f.read_text(encoding="utf-8").count("solder_mask_margin") == 1  # replaced, not duplicated
    assert "solder_mask_margin" in f.read_text(encoding="utf-8")
