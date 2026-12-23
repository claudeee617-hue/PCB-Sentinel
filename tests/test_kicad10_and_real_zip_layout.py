"""Regression tests for real-world KiCad ZIPs.

Covers:
- KiCad 9/10 net references written as (net "name") with no numeric id;
- a BOM with both a Package (text) and a Footprint (library id) column;
- exports/ and reports/ kept in a sibling folder of project/;
- two BOM files in one ZIP (only the first is used);
- a footprint kept out of the BOM (mounting hole) and a root-local net name;
- an empty B silkscreen layer with no Gerber file.
"""
from __future__ import annotations

from pathlib import Path

from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from pcb_sentinel.intake import build_manifest, discover_candidates
from pcb_sentinel.ir import Board, Footprint, GerberLayer, Pad, Schematic, SchSymbol, SilkItem
from pcb_sentinel.parsers import ProjectContext, load_project
from pcb_sentinel.parsers.assembly import _find_col, parse_bom_csv
from pcb_sentinel.parsers.kicad_pcb import parse_pcb

KICAD10_PCB = """(kicad_pcb
\t(version 20260206)
\t(generator "pcbnew")
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(31 "B.Cu" signal)
\t\t(37 "F.SilkS" user "F.Silkscreen")
\t\t(44 "Edge.Cuts" user)
\t)
\t(footprint "Resistor_THT:R_Axial"
\t\t(layer "F.Cu")
\t\t(at 10 10)
\t\t(property "Reference" "R1")
\t\t(property "Value" "10k")
\t\t(pad "1" thru_hole circle (at 0 0) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask") (net "+12V"))
\t\t(pad "2" thru_hole circle (at 7.62 0) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask") (net "GND"))
\t)
\t(segment (start 10 10) (end 20 10) (width 0.5) (layer "F.Cu") (net "+12V"))
\t(segment (start 20 10) (end 30 10) (width 0.5) (layer "B.Cu") (net "GND"))
\t(via (at 20 10) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net "+12V"))
\t(zone (net 3) (net_name "GND") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 40 0) (xy 40 20) (xy 0 20))))
)
"""

# Legacy form: a numeric id plus a top-level net table must keep working.
LEGACY_PCB = """(kicad_pcb
\t(version 20240108)
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(31 "B.Cu" signal)
\t)
\t(net 0 "")
\t(net 3 "SIG")
\t(segment (start 0 0) (end 5 0) (width 0.25) (layer "F.Cu") (net 3))
)
"""


def _write(tmp_path: Path, rel: str, text: str) -> None:
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_kicad10_named_net_refs(tmp_path):
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text(KICAD10_PCB, encoding="utf-8")
    board = parse_pcb(pcb)
    assert sorted(n for n in board.nets.values() if n) == ["+12V", "GND"]
    assert [t.net_name for t in board.tracks] == ["+12V", "GND"]
    assert board.vias[0].net_name == "+12V"
    assert board.zones[0].net_name == "GND"
    pad_nets = {p.number: p.net_name for p in board.footprints[0].pads}
    assert pad_nets == {"1": "+12V", "2": "GND"}
    # two different names must not share one id
    ids = {t.net_name: t.net_id for t in board.tracks}
    assert ids["+12V"] != ids["GND"]


def test_legacy_numeric_net_refs_still_work(tmp_path):
    pcb = tmp_path / "old.kicad_pcb"
    pcb.write_text(LEGACY_PCB, encoding="utf-8")
    board = parse_pcb(pcb)
    assert board.tracks[0].net_name == "SIG"


def test_bom_footprint_column_wins_over_package(tmp_path):
    header = ["Designator", "Value", "Package", "Footprint", "Qty"]
    assert _find_col(header, ["footprint", "package"]) == 3
    csv_path = tmp_path / "bom.csv"
    csv_path.write_text(
        "Designator,Value,Part / MPN,Package,Footprint,Qty\n"
        'D1,SB540,SB540,"DO-201AD axial, 15.24 mm (THT)",Diode_THT:D_DO-201AD_P15.24mm_Horizontal,1\n',
        encoding="utf-8",
    )
    line = parse_bom_csv(csv_path)[0]
    assert line.footprint == "Diode_THT:D_DO-201AD_P15.24mm_Horizontal"


def test_sibling_exports_are_loaded_and_first_bom_wins(tmp_path):
    _write(tmp_path, "proj/proj.kicad_pro", '{"meta": {"filename": "proj.kicad_pro"}}')
    _write(tmp_path, "proj/proj.kicad_pcb", KICAD10_PCB)
    _write(tmp_path, "exports/gerbers/proj-F_Cu.gtl", "%FSLAX46Y46*%\n%MOMM*%\nG01*\nM02*\n")
    _write(tmp_path, "reports/bom_a.csv", "Reference,Value,Footprint\nR1,10k,Resistor_THT:R_Axial\n")
    _write(tmp_path, "reports/bom_b.csv", "Reference,Value,Footprint\nR1,10k,Resistor_THT:R_Axial\n")

    manifest = build_manifest(tmp_path)
    cand = discover_candidates(tmp_path, manifest)[0]
    assert cand["root"] == "proj"
    ctx = load_project(tmp_path, manifest, cand, "T-ZIP")
    assert ctx.gerbers, "gerbers in a sibling exports/ folder must be found"
    assert ctx.boms, "BOM in a sibling reports/ folder must be found"
    assert len(ctx.bom_files) == 1, "extra BOM copies must not be merged"
    assert sorted(r for line in ctx.boms for r in line.refs) == ["R1"]


def _parity_ctx() -> ProjectContext:
    sch = Schematic(file="proj.kicad_sch")
    sch.symbols = [
        SchSymbol(ref="D1", value="SB540", footprint="Diode_THT:D", in_bom=True, on_board=True),
        # a mounting hole is on the board but kept out of the BOM
        SchSymbol(ref="H1", value="MountingHole", footprint="MountingHole:3.2mm",
                  in_bom=False, on_board=True),
    ]
    sch.nets = {"MOTOR_MID": [("D1", "1")]}
    board = Board(file="proj.kicad_pcb", copper_layers=["F.Cu", "B.Cu"])
    board.footprints = [
        Footprint(ref="D1", pads=[Pad(ref="D1", number="1", net_name="/MOTOR_MID", net_id=1)]),
        Footprint(ref="H1", pads=[Pad(ref="H1", number="1", ptype="np_thru_hole")]),
    ]
    return ProjectContext(project_id="T", schematic=sch, board=board)


def test_parity_accepts_mounting_hole_and_root_slash():
    res = REGISTRY["sch_pcb_parity"].run(CheckContext(project=_parity_ctx()))
    assert res.state == "PASS", [f.title for f in res.findings]


def test_parity_still_reports_a_real_missing_footprint():
    ctx = _parity_ctx()
    ctx.board.footprints = [f for f in ctx.board.footprints if f.ref != "H1"]
    res = REGISTRY["sch_pcb_parity"].run(CheckContext(project=ctx))
    assert res.state == "FAIL"
    assert any("H1" in f.title and "missing on the PCB" in f.title for f in res.findings)


def _gerber_ctx(with_b_silk_file: bool, draw_b_silk: bool) -> ProjectContext:
    board = Board(file="proj.kicad_pcb", copper_layers=["F.Cu", "B.Cu"])
    board.silk = [SilkItem(layer="F.Silkscreen", pts=[(0, 0), (1, 0)], width=0.15)]
    if draw_b_silk:
        board.silk.append(SilkItem(layer="B.Silkscreen", pts=[(0, 0), (1, 0)], width=0.15))
    layers = ["F.Cu", "B.Cu", "F.Mask", "B.Mask", "Edge.Cuts", "F.Silkscreen"]
    if with_b_silk_file:
        layers.append("B.Silkscreen")
    gerbers = [GerberLayer(file=f"proj-{name}.gbr", layer=name) for name in layers]
    return ProjectContext(project_id="T", board=board, gerbers=gerbers)


def test_empty_b_silkscreen_layer_needs_no_gerber():
    res = REGISTRY["gerber_completeness"].run(CheckContext(project=_gerber_ctx(False, False)))
    assert res.state == "PASS", [f.title for f in res.findings]


def test_empty_b_silkscreen_gerber_is_not_unexpected():
    res = REGISTRY["gerber_completeness"].run(CheckContext(project=_gerber_ctx(True, False)))
    assert res.state == "PASS", [f.title for f in res.findings]


def test_silkscreen_layer_with_graphics_must_be_plotted():
    res = REGISTRY["gerber_completeness"].run(CheckContext(project=_gerber_ctx(False, True)))
    assert res.state == "WARNING"
    assert any("B.Silkscreen is missing" in f.title for f in res.findings)


# ---------------- real board kept as a regression fixture ----------------

FIXTURE = Path(__file__).parent / "fixtures" / "kicad10_motor_pwm"


def _fixture_ctx() -> ProjectContext:
    manifest = build_manifest(FIXTURE)
    cand = discover_candidates(FIXTURE, manifest)[0]
    return load_project(FIXTURE, manifest, cand, "T-REAL")


def test_real_kicad10_board_parses_nets_and_artifacts():
    ctx = _fixture_ctx()
    assert ctx.board is not None and ctx.schematic is not None
    assert {t.net_name for t in ctx.board.tracks} == {
        "+12V", "/DRAIN", "/GATE", "/GATE_DRV", "/MOTOR_MID", "GND"}
    assert ctx.gerbers and ctx.drills and ctx.boms


def test_real_kicad10_board_has_no_failing_checks():
    ctx = _fixture_ctx()
    cc = CheckContext(project=ctx, manufacturer=MANUFACTURER_PROFILES["generic-2layer"])
    for cid in ("clearance", "connectivity", "sch_pcb_parity", "bom_checks",
                "bom_vs_pcb", "drill_vs_pcb", "gerber_vs_pcb"):
        res = REGISTRY[cid].run(cc)
        assert res.state != "FAIL", (cid, [f.title for f in res.findings])
    # the real defect on this board: 0.12 mm silkscreen lines
    silk = REGISTRY["silk_width"].run(cc)
    assert silk.state == "WARNING"
    assert any("0.12" in f.title for f in silk.findings)
