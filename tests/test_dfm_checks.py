"""Silkscreen / solder-mask DFM checks on small synthetic boards."""
from __future__ import annotations

import pytest

from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES, PROFILES
from pcb_sentinel.models import NOT_APPLICABLE, PASS, WARNING
from pcb_sentinel.parsers import ProjectContext
from pcb_sentinel.parsers.kicad_pcb import parse_pcb

HEADER = """(kicad_pcb (version 20240108) (generator "pcbnew")
  (general (thickness 1.6))
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user) (37 "F.SilkS" user)
          (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user))
  %s
  (net 0 "") (net 1 "A") (net 2 "B")
"""


def _pad(num, x, w=0.6, h=0.6, net=(1, "A"), layers='"F.Cu" "F.Paste" "F.Mask"'):
    return (f'(pad "{num}" smd rect (at {x} 0) (size {w} {h}) (layers {layers}) '
            f'(net {net[0]} "{net[1]}"))')


def _board(tmp_path, footprint_body, setup="(setup (pad_to_mask_clearance 0))", extra=""):
    ref = '(property "Reference" "X1" (at 0 -2) (layer "F.Fab"))'
    text = HEADER % setup + f'  (footprint "X" (layer "F.Cu") (at 10 10)\n{ref}\n{footprint_body}\n  )\n{extra})\n'
    f = tmp_path / "t.kicad_pcb"
    f.write_text(text, encoding="utf-8")
    return parse_pcb(f)


def _run(check_id, board, mfr="generic-2layer", options=None):
    ctx = CheckContext(project=ProjectContext(board=board), options=options or {},
                       manufacturer=MANUFACTURER_PROFILES[mfr])
    return REGISTRY[check_id].run(ctx)


def test_parser_reads_silk_widths_and_mask_margin(tmp_path):
    body = ('(property "Reference" "R1" (at 0 -2) (layer "F.SilkS"))\n'
            '(fp_line (start -1 -1) (end 1 -1) (stroke (width 0.1) (type solid)) (layer "F.SilkS"))\n'
            '(fp_rect (start -1 -1) (end 1 1) (stroke (width 0.2) (type solid)) (fill none) (layer "B.SilkS"))\n'
            '(fp_line (start 0 0) (end 1 0) (stroke (width 0.2) (type solid)) (layer "F.Fab"))')
    b = _board(tmp_path, body, setup="(setup (pad_to_mask_clearance 0.07))")
    assert b.mask_margin == pytest.approx(0.07)
    assert [(s.layer, s.width, s.ref) for s in b.silk] == [
        ("F.Silkscreen", 0.1, "X1"), ("B.Silkscreen", 0.2, "X1")]
    assert b.silk[0].pts[0] == pytest.approx((9.0, 9.0))  # footprint offset applied
    assert len(b.silk[1].pts) == 5  # rect closed polyline


def test_silk_width_flags_thin_lines_only(tmp_path):
    body = ('(fp_line (start -1 -1) (end 1 -1) (stroke (width 0.1) (type solid)) (layer "F.SilkS"))\n'
            '(fp_line (start -1 1) (end 1 1) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))')
    r = _run("silk_width", _board(tmp_path, body))
    assert r.state == WARNING and len(r.findings) == 1
    assert r.findings[0].observed == pytest.approx(0.1)
    # generic-4layer minimum is 0.12 mm, generic-2layer is 0.15 mm
    body2 = '(fp_line (start -1 -1) (end 1 -1) (stroke (width 0.12) (type solid)) (layer "F.SilkS"))'
    assert _run("silk_width", _board(tmp_path, body2), mfr="generic-4layer").state == PASS
    assert _run("silk_width", _board(tmp_path, body2), mfr="generic-2layer").state == WARNING


def test_silk_checks_not_applicable_without_silk(tmp_path):
    b = _board(tmp_path, _pad(1, 0))
    assert _run("silk_width", b).state == NOT_APPLICABLE
    assert _run("silk_over_pad", b).state == NOT_APPLICABLE


def test_silk_over_pad_detects_overlap_and_respects_margin(tmp_path):
    pad = _pad(1, 0)  # opening x in [-0.3, 0.3], y in [-0.3, 0.3]
    over = '(fp_line (start -1 0) (end 1 0) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))'
    clear = '(fp_line (start -1 -1) (end 1 -1) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))'
    r = _run("silk_over_pad", _board(tmp_path, pad + "\n" + over))
    assert r.state == WARNING and len(r.findings) == 1 and "X1.1" in r.findings[0].title
    assert _run("silk_over_pad", _board(tmp_path, pad + "\n" + clear)).state == PASS
    # a line 0.5 mm below the pad edge passes at margin 0, fails when a 0.5 mm keep-off is requested
    near = '(fp_line (start -1 -0.8) (end 1 -0.8) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))'
    b = _board(tmp_path, pad + "\n" + near)
    assert _run("silk_over_pad", b).state == PASS
    assert _run("silk_over_pad", b, options={"silk_pad_margin_mm": 0.6}).state == WARNING


def test_silk_on_other_side_ignores_front_pads(tmp_path):
    pad = _pad(1, 0)
    back_line = '(fp_line (start -1 0) (end 1 0) (stroke (width 0.15) (type solid)) (layer "B.SilkS"))'
    assert _run("silk_over_pad", _board(tmp_path, pad + "\n" + back_line)).state == PASS


def test_mask_sliver_tight_merged_and_ok(tmp_path):
    # pads 0.6 wide; centre pitch 0.7 -> copper gap 0.1
    two = _pad(1, 0) + "\n" + _pad(2, 0.7, net=(2, "B"))
    r = _run("mask_sliver", _board(tmp_path, two))
    assert r.state == PASS  # web 0.1 == fab minimum 0.1 at zero margin
    # mask margin 0.05/side shrinks the web to exactly 0.0 -> touching openings (warning, like a 0 mm sliver)
    r = _run("mask_sliver", _board(tmp_path, two), options={"mask_margin_mm": 0.05})
    assert r.state == WARNING and "touch (0 mm web" in r.findings[0].title
    assert r.findings[0].severity == "WARNING"
    # margin 0.06/side overlaps the openings (web -0.02) -> bridging error
    r = _run("mask_sliver", _board(tmp_path, two), options={"mask_margin_mm": 0.06})
    assert r.state == WARNING and "overlap" in r.findings[0].title and r.findings[0].severity == "ERROR"
    # margin 0.025/side -> web 0.05, a sliver not a merge
    r = _run("mask_sliver", _board(tmp_path, two), options={"mask_margin_mm": 0.025})
    assert r.state == WARNING and "below 0.100 mm" in r.findings[0].title
    # same net pads never flagged
    same = _pad(1, 0) + "\n" + _pad(2, 0.7)
    assert _run("mask_sliver", _board(tmp_path, same), options={"mask_margin_mm": 0.06}).state == PASS


def test_mask_sliver_uses_board_margin_and_thru_hole_reported_once(tmp_path):
    th = ('(pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask") (net 1 "A"))\n'
          '(pad "2" thru_hole circle (at 1.7 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask") (net 2 "B"))')
    b = _board(tmp_path, th, setup="(setup (pad_to_mask_clearance 0.06))")  # copper gap 0.1, web -0.02
    r = _run("mask_sliver", b)
    assert r.state == WARNING and len(r.findings) == 1  # front+back collapse into one finding
    assert r.findings[0].refs["side"] == "B/F"


def test_profiles_include_new_checks():
    for name in ("Standard", "Deep", "High-Speed", "Manufacturing"):
        for cid in ("silk_width", "silk_over_pad", "mask_sliver"):
            assert cid in PROFILES[name]["checks"]
    assert "mask_sliver" not in PROFILES["Quick"]["checks"]


def test_silk_text_height_below_minimum_is_flagged(tmp_path):
    text = lambda y, h: (f'(gr_text "T{y}" (at 5 {y}) (layer "F.SilkS") '
                         f'(effects (font (size {h} {h}) (thickness 0.15))))')
    board = _board(tmp_path, _pad(1, 0), extra=text(20, 0.6) + text(25, 0.8) + text(30, 1.0))
    res = _run("silk_width", board)
    assert res.metrics["height_violations"] == 1
    assert [f.observed for f in res.findings] == [0.6]
    assert res.state == WARNING
    relaxed = _run("silk_width", board, options={"min_silk_text_height_mm": 0.5})
    assert relaxed.metrics["height_violations"] == 0 and relaxed.state == PASS
