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
