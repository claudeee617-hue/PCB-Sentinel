"""Safe generated SPICE decks, real ngspice runs and convergence/failure reporting."""
from __future__ import annotations

import shutil
import stat

import pytest

from pcb_sentinel.engine.checks.simulation import (
    _FORBIDDEN_SPICE_RE,
    _ngspice_circuit,
    build_passive_netlist,
)

CIRCUITS = {
    "rc_lowpass": {"id": "rc_lp", "type": "rc_lowpass", "R": {"value": 1000.0}, "C": {"value": 1e-7}},
    "rc_highpass": {"id": "rc_hp", "type": "rc_highpass", "R": {"value": 1000.0}, "C": {"value": 1e-7}},
    "rl_lowpass": {"id": "rl_lp", "type": "rl_lowpass", "R": {"value": 100.0}, "L": {"value": 1e-3}},
    "lc_lowpass": {"id": "lc_lp", "type": "lc_lowpass", "L": {"value": 1e-3}, "C": {"value": 1e-7}},
    "divider": {"id": "div", "type": "divider", "R1": {"value": 10000.0}, "R2": {"value": 4700.0}},
}


@pytest.mark.parametrize("kind", sorted(CIRCUITS))
def test_generated_decks_are_safe_and_self_contained(kind):
    deck = build_passive_netlist(CIRCUITS[kind], vin=5.0, step_v=1.0)
    assert deck.startswith("* PCB Sentinel generated passive testbench")
    assert deck.rstrip().endswith(".end")
    assert not _FORBIDDEN_SPICE_RE.search(deck)
    assert ".control" not in deck.lower() and ".include" not in deck.lower() and ".lib" not in deck.lower()
    if kind == "divider":
        assert ".op" in deck and "DC 5" in deck
    else:
        assert ".print tran v(in) v(out)" in deck and ".tran" in deck


@pytest.mark.parametrize("kind,bad", [
    ("rc_lowpass", {"R": {"value": float("nan")}, "C": {"value": 1e-7}}),
    ("rc_lowpass", {"R": {"value": -1.0}, "C": {"value": 1e-7}}),
    ("rl_lowpass", {"R": {"value": 100.0}, "L": {"value": 0.0}}),
    ("divider", {"R1": {"value": float("inf")}, "R2": {"value": 10.0}}),
])
def test_invalid_values_are_rejected(kind, bad):
    c = {"id": "bad", "type": kind, **bad}
    assert build_passive_netlist(c) == ""


def test_convergence_failure_is_reported_not_hidden(tmp_path):
    fake = tmp_path / "ngspice-convergence"
    fake.write_text(
        "#!/bin/sh\n"
        "LOG=''\n"
        "while [ $# -gt 0 ]; do case \"$1\" in -o) shift; LOG=\"$1\" ;; esac; shift; done\n"
        "printf 'doAnalyses: TRAN: Timestep too small; initial point rejected.\\nrun simulation(s) aborted\\n' > \"$LOG\"\n"
        "exit 0\n",
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    ok, wf, log, kind = _ngspice_circuit(str(fake), CIRCUITS["rc_lowpass"])
    assert ok is False and wf is None
    assert kind == "convergence" and "Timestep too small" in log


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not installed")
@pytest.mark.parametrize("kind", sorted(CIRCUITS))
def test_real_ngspice_runs_every_passive_topology(kind):
    target = CIRCUITS[kind]
    ok, wf, log, err = _ngspice_circuit(shutil.which("ngspice"), target)
    assert ok and err == ""
    assert len(wf["time"]) >= 2 and len(wf["signals"]["v(out)"]) == len(wf["time"])
    assert "v(in)" in wf["signals"]
    if kind == "divider":
        assert abs(wf["signals"]["v(out)"][0] - 5.0 * 4700.0 / 14700.0) < 0.01
    else:
        assert max(wf["signals"]["v(out)"]) > 0.5
