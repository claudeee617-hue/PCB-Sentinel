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

def test_pad_rotation_includes_footprint_rotation(tmp_path):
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
    pad = parse_pcb(pcb).footprints[0].pads[0]
    assert math.isclose(pad.rot % 360.0, 62.4, abs_tol=1e-6)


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
