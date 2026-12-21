"""Tests for the safe SPICE testbench builder."""
from pathlib import Path

from pcb_sentinel.engine.testbench import build_testbenches
from test_intake_and_parsers import _load_sample_ctx


def _ctx(sample_zip, tmp_path):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    return ctx


def test_build_testbenches_generates_safe_decks(sample_zip, tmp_path):
    res = build_testbenches(_ctx(sample_zip, tmp_path))
    assert res["count"] >= 1
    for tb in res["testbenches"]:
        text = tb["netlist"].lower()
        assert ".control" not in text
        assert ".include" not in text
        assert ".lib" not in text
        assert ".end" in text
        assert "nan" not in text and "inf" not in text


def test_build_testbenches_invalid_step_voltage_warns(sample_zip, tmp_path):
    res = build_testbenches(_ctx(sample_zip, tmp_path), {"step_voltage_v": 0})
    assert any("step_voltage_v" in w for w in res["warnings"])
    assert res["count"] >= 1


def test_build_testbenches_skips_invalid_component_value(sample_zip, tmp_path):
    ctx = _ctx(sample_zip, tmp_path)
    base = build_testbenches(ctx)
    assert base["count"] >= 1
    # Break the first resistor value in the schematic; the builder must skip bad values.
    for sym in ctx.schematic.symbols:
        if sym.ref.upper().startswith("R") and sym.value:
            sym.value = "NaN"
            break
    res = build_testbenches(ctx)
    assert res["count"] <= base["count"]
