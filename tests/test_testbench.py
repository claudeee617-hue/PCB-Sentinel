"""Tests for the safe SPICE testbench builder."""
from pathlib import Path

from types import SimpleNamespace

from pcb_sentinel.engine import testbench as tb_mod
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


def test_every_generated_line_passes_the_allow_list(sample_zip, tmp_path):
    res = build_testbenches(_ctx(sample_zip, tmp_path))
    assert res["count"] >= 1
    for tb in res["testbenches"]:
        assert tb_mod._deck_is_safe(tb["netlist"]), tb["netlist"]


def test_reference_with_newline_cannot_inject_netlist_lines(monkeypatch):
    evil = "R1\n.system touch /tmp/pwned\n.end\n* "
    passives = [
        {"ref": evil, "kind": "R", "value": 1000.0, "n1": "IN", "n2": "OUT"},
        {"ref": "C1", "kind": "C", "value": 1e-6, "n1": "OUT", "n2": "GND"},
    ]
    monkeypatch.setattr(tb_mod, "_extract_passives", lambda ctx: passives)
    res = build_testbenches(SimpleNamespace())
    assert res["count"] == 1
    tb = res["testbenches"][0]
    assert "\n" not in tb["id"] and " " not in tb["id"]
    assert ".system" not in tb["netlist"]
    assert tb["netlist"].count(".end") == 1 and tb["netlist"].endswith(".end\n")
    assert tb_mod._deck_is_safe(tb["netlist"])


def test_deck_allow_list_rejects_foreign_lines():
    good = "* PCB Sentinel generated testbench: x\nV1 IN 0 DC 1\nR1 IN OUT 1000\nR2 OUT 0 1000\n.op\n.end\n"
    assert tb_mod._deck_is_safe(good)
    for bad in (
        good.replace(".op\n", ".op\n.system id\n"),
        good.replace(".op\n", ".op\n.control\nshell id\n.endc\n"),
        good.replace("* PCB", "*\x00 PCB"),
        good.replace(".end\n", ".end\n.op\n"),
        good.replace(".end\n", ""),
        good.replace("R1 IN OUT 1000", "R1 IN OUT 1000 ; x"),
    ):
        assert not tb_mod._deck_is_safe(bad), bad
