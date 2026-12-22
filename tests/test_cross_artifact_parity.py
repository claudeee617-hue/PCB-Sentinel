"""Positive and negative tests for new cross-artifact parity checks."""
from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.ir import BomLine, PlacementRow
from test_intake_and_parsers import _load_sample_ctx


def _ctx(sample_zip, tmp_path):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    return ctx


def test_sch_bom_parity_negative(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    res = REGISTRY["sch_bom_parity"].run(CheckContext(project=ctx))
    assert res.state == "FAIL"
    assert len(res.findings) >= 1


def test_sch_bom_parity_positive(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    sch_refs = {s.ref for s in ctx.schematic.symbols
                if getattr(s, "on_board", True) and getattr(s, "in_bom", True)
                and not getattr(s, "is_power", False)}
    ctx.boms = [BomLine(refs=sorted(sch_refs))]
    res = REGISTRY["sch_bom_parity"].run(CheckContext(project=ctx))
    assert res.state == "PASS"
    assert res.findings == []


def test_sch_bom_parity_na(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    ctx.boms = []
    res = REGISTRY["sch_bom_parity"].run(CheckContext(project=ctx))
    assert res.state == "NOT_APPLICABLE"


def test_bom_placement_parity_negative(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    res = REGISTRY["bom_placement_parity"].run(CheckContext(project=ctx))
    assert res.state == "FAIL"
    assert len(res.findings) >= 1


def test_bom_placement_parity_positive(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    bom_refs = {r for line in ctx.boms for r in line.refs}
    ctx.placements = [PlacementRow(ref=r) for r in sorted(bom_refs)]
    res = REGISTRY["bom_placement_parity"].run(CheckContext(project=ctx))
    assert res.state == "PASS"
    assert res.findings == []


def test_bom_placement_parity_na(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    ctx.placements = []
    res = REGISTRY["bom_placement_parity"].run(CheckContext(project=ctx))
    assert res.state == "NOT_APPLICABLE"


def test_sch_placement_parity_negative(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    # remove one placement to create mismatch
    ctx.placements = ctx.placements[1:]
    res = REGISTRY["sch_placement_parity"].run(CheckContext(project=ctx))
    assert res.state == "FAIL"


def test_sch_placement_parity_positive(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    sch_refs = {s.ref for s in ctx.schematic.symbols
                if getattr(s, "on_board", True) and not getattr(s, "is_power", False)}
    from pcb_sentinel.ir import PlacementRow
    ctx.placements = [PlacementRow(ref=r) for r in sorted(sch_refs)]
    res = REGISTRY["sch_placement_parity"].run(CheckContext(project=ctx))
    assert res.state == "PASS"


def test_sch_placement_parity_na(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    ctx.placements = []
    res = REGISTRY["sch_placement_parity"].run(CheckContext(project=ctx))
    assert res.state == "NOT_APPLICABLE"


def test_bom_sch_value_footprint_negative(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    # tamper first BOM line value
    if ctx.boms:
        ctx.boms[0].value = "TAMPERED_VALUE_999"
    res = REGISTRY["bom_sch_value_footprint"].run(CheckContext(project=ctx))
    assert res.state == "FAIL"


def test_bom_sch_value_footprint_positive(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    # align BOM values/footprints to schematic
    sym_by_ref = {s.ref: s for s in ctx.schematic.symbols}
    for line in ctx.boms:
        for r in line.refs:
            sym = sym_by_ref.get(r)
            if sym:
                line.value = sym.value
                line.footprint = sym.footprint
    res = REGISTRY["bom_sch_value_footprint"].run(CheckContext(project=ctx))
    assert res.state == "PASS"


def test_bom_sch_value_footprint_na(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    ctx.boms = []
    res = REGISTRY["bom_sch_value_footprint"].run(CheckContext(project=ctx))
    assert res.state == "NOT_APPLICABLE"


def test_gerber_drill_alignment_negative(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    # push a drill hit far outside outline
    for d in ctx.drills:
        if d.hits:
            d.hits[0].x = 1e6
            break
    res = REGISTRY["gerber_drill_alignment"].run(CheckContext(project=ctx))
    assert res.state == "FAIL"


def test_gerber_drill_alignment_positive(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    res = REGISTRY["gerber_drill_alignment"].run(CheckContext(project=ctx))
    assert res.state == "PASS"


def test_gerber_drill_alignment_na(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    ctx.gerbers = [g for g in ctx.gerbers if g.layer != "Edge.Cuts"]
    res = REGISTRY["gerber_drill_alignment"].run(CheckContext(project=ctx))
    assert res.state == "NOT_APPLICABLE"


def test_bom_sch_footprint_ignores_library_prefix(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    sym = next(s for s in ctx.schematic.symbols if s.footprint and ":" in s.footprint)
    ctx.boms = [BomLine(refs=[sym.ref], value=sym.value, footprint=sym.footprint.split(":")[-1])]
    res = REGISTRY["bom_sch_value_footprint"].run(CheckContext(project=ctx))
    assert res.findings == []
