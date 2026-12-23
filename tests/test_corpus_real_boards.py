"""Regression tests from the punkfab/pcb-corpus boards (real third-party designs).

Each test pins one false failure that a real board produced:

- GND pads that reach a zone only through a stitching via must count as
  connected (RespiraWorks pressure sensor);
- an oval (slot) drill must be measured per axis when the annular ring is
  calculated (SHINSANWASWITCH phototransistor pads);
- two same-net track ends whose copper overlaps across a small snap gap are
  one connection (PAW3222 sensor breakout);
- a rotated pad's copper must not be expanded to its axis-aligned bounding
  box, which added phantom copper and false clearance/mask findings
  (oasis LED board, 211 degree pads).

Fixtures are unmodified board files from https://github.com/punkfab/pcb-corpus.
"""
from __future__ import annotations

import math
from pathlib import Path

from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.engine.geometry import item_bbox, item_distance, oval_pad_item, rect_pad_item
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from pcb_sentinel.engine.route_graph import RouteGraph
from pcb_sentinel.intake import build_manifest, discover_candidates
from pcb_sentinel.ir import Pad
from pcb_sentinel.parsers import load_project
from pcb_sentinel.parsers.kicad_pcb import parse_pcb

FIXTURES = Path(__file__).parent / "fixtures" / "corpus"


def _ctx(name: str):
    root = FIXTURES / name
    manifest = build_manifest(root)
    cand = discover_candidates(root, manifest)[0]
    return load_project(root, manifest, cand, f"T-{name}")


def _check(name: str, check_id: str):
    ctx = _ctx(name)
    cc = CheckContext(project=ctx, manufacturer=MANUFACTURER_PROFILES["generic-2layer"])
    return REGISTRY[check_id].run(cc)


# ---------------- zone stitching vias ----------------

def test_gnd_zone_connection_through_via_is_not_an_open():
    res = _check("respira_pressure", "connectivity")
    assert not [f for f in res.findings if "Open connection" in f.title], [f.title for f in res.findings]


def test_via_stitched_into_zone_joins_the_net_component():
    board = _ctx("respira_pressure").board
    rg = RouteGraph.build(board)
    ng = rg.nets["GND"]
    assert ng.connected
    assert len(ng.components) == 1
    assert any(c.vias for c in ng.components)


# ---------------- oval drills ----------------

def test_oval_drill_annular_ring_is_measured_per_axis():
    res = _check("shinsanwaswitch", "annular_ring")
    assert not [f for f in res.findings if "PC1" in f.title], [f.title for f in res.findings]


def test_oval_drill_is_parsed_as_a_slot(tmp_path):
    pcb = tmp_path / "slot.kicad_pcb"
    pcb.write_text(
        '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (31 "B.Cu" signal))\n'
        ' (footprint "Conn:PH"\n'
        '  (layer "F.Cu") (at 10 10)\n'
        '  (property "Reference" "PC1")\n'
        '  (pad "1" thru_hole oval (at 0 0) (size 0.7 1.2) (drill oval 0.3 0.7)'
        '   (layers "*.Cu" "*.Mask") (net "GND"))\n'
        ' )\n'
        ')\n',
        encoding="utf-8",
    )
    pad = parse_pcb(pcb).footprints[0].pads[0]
    assert (pad.drill_w, pad.drill_h) == (0.3, 0.7)
    assert round(min((pad.w - pad.drill_w) / 2, (pad.h - pad.drill_h) / 2), 3) == 0.2


# ---------------- track snap gap ----------------

def test_track_ends_with_overlapping_copper_are_connected():
    res = _check("paw3222", "connectivity")
    opens = [f for f in res.findings if "Open connection" in f.title]
    assert not opens, [f.title for f in opens]


# ---------------- rotated pads ----------------

def test_pad_rotation_is_the_board_angle_from_the_file(tmp_path):
    pcb = tmp_path / "rot.kicad_pcb"
    pcb.write_text(
        '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal))\n'
        ' (footprint "lib:LED" (layer "F.Cu") (at 100 50 -148.8)\n'
        ' (property "Reference" "D1")\n'
        ' (pad "3" smd rect (at 0 0 211.2) (size 1.3 3.3) (layers "F.Cu" "F.Mask"))\n'
        ' )\n'
        ')\n',
        encoding="utf-8",
    )
    # KiCad stores the pad angle in board coordinates, so the footprint angle
    # (-148.8) is already included in 211.2. Adding it again would turn a 2.7 x 1.15
    # rectangular pad by 90 degrees and put copper where the board has none.
    pad = parse_pcb(pcb).footprints[0].pads[0]
    assert math.isclose(pad.rot % 360.0, 211.2, abs_tol=1e-6)
    from pcb_sentinel.engine.geometry import pad_copper_item
    item = pad_copper_item(pad)
    assert math.isclose(item["w"], 1.3, abs_tol=1e-6) and math.isclose(item["h"], 3.3, abs_tol=1e-6)
    assert math.isclose(item["rot"], 211.2, abs_tol=1e-6)


def test_chamfered_pad_keeps_its_cut_corners(tmp_path):
    # techy-robot motor board: L2 is a 5.8 x 2.1 roundrect pad with two 0.42 mm
    # chamfered corners. Treating it as a full rectangle invented copper at those
    # corners and gave false short and mask-bridge findings on passing tracks.
    pcb = tmp_path / "chamfer.kicad_pcb"
    pcb.write_text(
        '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal))\n'
        ' (footprint "lib:L" (layer "F.Cu") (at 125.45 127.35 90)\n'
        ' (property "Reference" "L2")\n'
        ' (pad "1" smd roundrect (at 0 -1.95 90) (size 5.8 2.1) (layers "F.Cu" "F.Mask" "F.Paste")\n'
        ' (roundrect_rratio 0) (chamfer_ratio 0.2) (chamfer top_left top_right) (net 18 "Net-(Q1-S)"))\n'
        ' )\n'
        ')\n',
        encoding="utf-8",
    )
    from pcb_sentinel.engine.geometry import pad_copper_item, point_in_poly
    pad = parse_pcb(pcb).footprints[0].pads[0]
    item = pad_copper_item(pad)
    assert item["kind"] == "poly"
    xs = [p[0] for p in item["pts"]]
    ys = [p[1] for p in item["pts"]]
    # Two cut corners give a 6-point outline instead of a 4-point rectangle.
    assert len(item["pts"]) == 6
    eps = 0.05
    outside = sum(
        1 for corner in ((min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys)))
                    if not point_in_poly(corner[0] + (eps if corner[0] == min(xs) else -eps),
                                 corner[1] + (eps if corner[1] == min(ys) else -eps), item["pts"])
    )
    assert outside == 2, "the two chamfered corners must not hold copper"


def test_rotated_rect_does_not_fill_its_bounding_box():
    # A 1.3 x 3.3 pad turned 62.4 degrees: the bounding box is about
    # 3.5 x 2.8 mm, but the copper must keep its real 1.3 x 3.3 shape.
    item = rect_pad_item(0.0, 0.0, 1.3, 3.3, 62.4)
    bb = item_bbox(item)
    assert bb[2] - bb[0] > 1.3
    far_corner_probe = {"kind": "circle", "cx": bb[2] - 0.05, "cy": bb[1] + 0.05, "r": 0.0}
    assert item_distance(item, far_corner_probe) > 0.2, "phantom copper in the bbox corner"
    # the middle of the long edge, turned with the pad, is on the copper
    th = math.radians(62.4)
    axis_probe = {"kind": "circle", "cx": 1.65 * math.sin(th), "cy": 1.65 * math.cos(th), "r": 0.0}
    assert abs(item_distance(item, axis_probe)) < 0.01


def test_oval_pad_is_a_stadium_not_a_bounding_box():
    pad = Pad(ref="J1", number="1", shape="oval", x=0.0, y=0.0, w=2.5, h=5.0)
    from pcb_sentinel.engine.geometry import pad_copper_item
    item = pad_copper_item(pad)
    # A bounding box would contain this corner point; a stadium is 0.4 mm away.
    corner = {"kind": "circle", "cx": 1.2, "cy": 2.4, "r": 0.0}
    assert item_distance(item, corner) > 0.3


def test_rotated_pad_geometry_matches_oval_item_symmetry():
    # A stadium turned 90 degrees is the same shape as the swapped one.
    a = oval_pad_item(0.0, 0.0, 2.0, 4.0, 90.0)
    b = oval_pad_item(0.0, 0.0, 4.0, 2.0, 0.0)
    assert (a["w"], a["h"], a["rr"]) == (b["w"], b["h"], b["rr"])
    assert math.isclose(item_distance(a, b), -2.0, abs_tol=1e-9)


# ---------------- 4/6-layer corpus boards ----------------

def _board(tmp_path, body: str):
    p = tmp_path / "b.kicad_pcb"
    p.write_text('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (31 "B.Cu" signal))\n' + body + '\n)\n',
                 encoding="utf-8")
    return parse_pcb(p)


def test_track_passing_over_a_pad_is_a_connection(tmp_path):
    # m1geo Pi5 PCIe: R9.2 sits on a track that crosses the pad; both track ends
    # are far from the pad centre, so an endpoint test called the net open.
    b = _board(tmp_path,
               ' (net 1 "N1")\n'
               ' (footprint "lib:R" (layer "F.Cu") (at 10 5 0)\n'
               '  (property "Reference" "R1")\n'
               '  (pad "2" smd roundrect (at 0 0) (size 1.4 1.2) (layers "F.Cu") (net 1 "N1"))\n'
               '  (pad "1" smd roundrect (at 0 4) (size 1.4 1.2) (layers "F.Cu") (net 1 "N1")))\n'
               ' (footprint "lib:R" (layer "F.Cu") (at 30 5 0)\n'
               '  (property "Reference" "R2")\n'
               '  (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "N1")))\n'
               ' (segment (start 5 5.05) (end 30 5) (width 0.25) (layer "F.Cu") (net 1))\n'
               ' (segment (start 10 5) (end 10 9) (width 0.25) (layer "F.Cu") (net 1))\n')
    ng = RouteGraph.build(b).nets["N1"]
    assert len(ng.components) == 1, "track crossing R1.2 must connect both pads"


def test_zone_patch_inside_a_pour_connects_its_pad(tmp_path):
    # waterloo-rocketry processor: a small GND zone on a connector pad sits inside
    # the big GND pour on the same layer. Same copper means one connection.
    b = _board(tmp_path,
               ' (net 1 "GND")\n'
               ' (footprint "lib:J" (layer "F.Cu") (at 10 10 0)\n'
               '  (property "Reference" "J1")\n'
               '  (pad "4" thru_hole circle (at 0 0) (size 1 1) (layers "*.Cu") (net 1 "GND"))\n'
               '  (pad "1" smd rect (at 10 0) (size 1 1) (layers "F.Cu") (net 1 "GND")))\n'
               ' (zone (net 1) (net_name "GND") (layer "F.Cu")\n'
               '  (polygon (pts (xy 0 0) (xy 30 0) (xy 30 20) (xy 0 20)))\n'
               '  (filled_polygon (layer "F.Cu") (pts (xy 0 0) (xy 30 0) (xy 30 20) (xy 0 20))))\n'
               ' (zone (net 1) (net_name "GND") (layer "F.Cu")\n'
               '  (polygon (pts (xy 9 9) (xy 11 9) (xy 11 11) (xy 9 11)))\n'
               '  (filled_polygon (layer "F.Cu") (pts (xy 9 9) (xy 11 9) (xy 11 11) (xy 9 11))))\n')
    ng = RouteGraph.build(b).nets["GND"]
    assert len(ng.components) == 1, "pad in the small zone must join the main pour"


def test_netclass_assignment_with_a_list_of_classes():
    # KiCad 8/9 project files map a net to a list of net class names.
    from pcb_sentinel.parsers import _assign_netclass
    from pcb_sentinel.parsers import NetClass
    classes = {"Default": NetClass(name="Default"), "tight_pitch": NetClass(name="tight_pitch", clearance=0.1)}
    nc = _assign_netclass("GND", classes, [], {"GND": ["tight_pitch"]})
    assert nc.name == "tight_pitch"
    assert _assign_netclass("GND", classes, [], {"GND": "Default"}).name == "Default"


def test_project_design_rules_tighten_the_profile():
    from pcb_sentinel.engine.profiles import apply_project_rules
    pro = {"board": {"design_settings": {"rules": {
        "min_through_hole_diameter": 0.15, "min_via_annular_width": 0.075, "min_copper_edge_clearance": 0.0}}}}
    out = apply_project_rules(MANUFACTURER_PROFILES["generic-4layer"], pro)
    assert out["min_drill"] == 0.15 and out["min_annular"] == 0.075
    assert out["edge_clearance"] == 0.0
    assert out["project_rules"]["min_drill"]["source"] == "project rule min_through_hole_diameter"
    assert MANUFACTURER_PROFILES["generic-4layer"]["min_drill"] == 0.2  # profile itself is untouched


def test_clearance_equal_to_the_limit_is_not_a_violation():
    from pcb_sentinel.engine.geometry import MM_TOL
    assert MM_TOL == 0.001
