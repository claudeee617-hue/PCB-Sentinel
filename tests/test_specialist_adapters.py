"""Tests for P2 thermal, SI/PI and RF specialist adapters."""
from __future__ import annotations

from pcb_sentinel.engine.adapters import adapter_registry
from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.engine.orchestrator import select_checks
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES
from test_intake_and_parsers import _load_sample_ctx


def _ctx(project, options):
    return CheckContext(project=project, options=options, manufacturer=MANUFACTURER_PROFILES["generic-2layer"])


def _tracks_nets(ctx):
    return sorted({t.net_name for t in ctx.board.tracks if t.net_name})


def test_specialist_checks_registered_in_profiles():
    assert {"thermal", "sipi", "rf"} <= set(REGISTRY)
    assert "thermal" in select_checks("Deep")
    assert {"sipi", "rf"} <= set(select_checks("High-Speed"))
    assert "emc" not in REGISTRY  # EMC stays intentionally unsupported


def test_thermal_missing_power_is_blocked(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    r = REGISTRY["thermal"].run(_ctx(ctx, {}))
    assert r.state == "BLOCKED"
    assert r.metrics["missing"] == ["options.power_dissipation_w"]
    assert "no component power data" in r.findings[0].title


def test_thermal_junction_estimate_warning_and_pass(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    base = {"theta_ja_c_per_w": {"R1": 200}, "ambient_c": 25, "max_junction_c": 125}
    ok = REGISTRY["thermal"].run(_ctx(ctx, {**base, "power_dissipation_w": {"R1": 0.1}}))
    assert ok.state == "PASS"
    assert ok.metrics["parts_analyzed"] == 1
    assert ok.findings[0].observed == 45.0 and ok.findings[0].unit == "C"
    assert ok.findings[0].evidence_type == "analytically_estimated"
    hot = REGISTRY["thermal"].run(_ctx(ctx, {**base, "power_dissipation_w": {"R1": 1.0}}))
    assert hot.state == "WARNING" and hot.findings[0].observed == 225.0
    assert hot.metrics["max_tj_c"] == 225.0
    # Unknown part/invalid value produce warnings, not invented results.
    bad = REGISTRY["thermal"].run(_ctx(ctx, {"power_dissipation_w": {"R1": -1, "NOPE": 1}}))
    assert bad.state == "WARNING" and bad.metrics["parts_analyzed"] == 0
    assert any("must be a finite positive" in f.title for f in bad.findings)
    assert any("unknown part" in f.title for f in bad.findings)


def test_thermal_default_copper_estimate_is_marked_low_confidence(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    r = REGISTRY["thermal"].run(_ctx(ctx, {"power_dissipation_w": {"R1": 0.05}}))
    assert r.metrics["parts_analyzed"] == 1
    assert r.findings[0].confidence == "low"
    assert "1/(h*A)" in r.findings[0].evidence
    assert "no CFD/FEA" in " ".join(r.metrics["limitations"])


def test_sipi_missing_inputs_blocked_and_partial_result_reported(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    r = REGISTRY["sipi"].run(_ctx(ctx, {}))
    assert r.state == "BLOCKED"
    assert any("options.stackup" in m for m in r.metrics["missing_inputs"])
    assert "options.high_speed_nets" in r.metrics["missing_inputs"]
    assert "options.net_currents" in r.metrics["missing_inputs"]
    assert any(f.state == "BLOCKED" for f in r.findings)


def test_sipi_impedance_return_path_decoupling_and_ir_drop(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    nets = _tracks_nets(ctx)
    assert nets
    opts = {
        "stackup": {"er": 4.3, "h_mm": 0.2, "t_mm": 0.035, "type": "microstrip"},
        "high_speed_nets": nets[:3],
        "net_currents": {nets[0]: 0.2},
        "target_impedance_ohm": 50,
        "decoupling_radius_mm": 10,
    }
    r = REGISTRY["sipi"].run(_ctx(ctx, opts))
    assert r.metrics["impedance_estimates"] >= 1
    assert r.metrics["return_path_checks"] >= 1
    assert r.metrics["ir_drop_estimates"] >= 1
    assert r.evidence_type == "analytically_estimated"
    assert any("estimated impedance" in f.title for f in r.findings)
    assert any("estimated IR drop" in f.title for f in r.findings)
    assert any("not a field solver" in f.evidence or "field solver" in f.evidence for f in r.findings)
    assert "no field solver" in " ".join(r.metrics["limitations"])


def test_rf_missing_inputs_blocked(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    r = REGISTRY["rf"].run(_ctx(ctx, {}))
    assert r.state == "BLOCKED"
    assert any("rf_frequency_hz" in m for m in r.metrics["missing_inputs"])
    assert "EMC compliance is not supported" in " ".join(r.metrics["limitations"])


def test_rf_impedance_electrical_length_and_matching_overview(sample_zip, tmp_path, no_external_tools):
    ctx, *_ = _load_sample_ctx(sample_zip, tmp_path)
    nets = _tracks_nets(ctx)
    # Prefer a net that has a passive component in the schematic (e.g. FILT has R2/C1).
    net = "FILT" if "FILT" in nets else nets[0]
    opts = {
        "stackup": {"er": 4.3, "h_mm": 0.2, "t_mm": 0.035, "type": "microstrip"},
        "rf_nets": [net], "rf_frequency_hz": 1e9, "rf_target_impedance_ohm": 50,
        "rf_max_electrical_length_deg": 90,
    }
    r = REGISTRY["rf"].run(_ctx(ctx, opts))
    assert r.metrics["impedance_estimates"] == 1
    line = r.metrics["lines"][0]
    assert line["net"] == net and line["z0_ohm"] > 0 and line["electrical_length_deg"] > 0
    assert any(f"{net} estimated Z0" in f.title for f in r.findings)
    assert any("matching/termination" in f.title or "no matching/termination" in f.title for f in r.findings)
    assert "no full-wave EM simulation" in " ".join(r.metrics["limitations"])
    assert r.evidence_type == "analytically_estimated"


def test_adapter_registry_reports_implemented_adapters_and_emc_unsupported():
    empty = {a["id"]: a for a in adapter_registry({}, {})}
    for aid in ("thermal", "si_pi", "rf"):
        assert empty[aid]["status"] == "implemented"
        assert empty[aid]["evidence_type"] == "analytically_estimated"
        assert "BLOCKED" in empty[aid]["state"]
    ready = {a["id"]: a for a in adapter_registry({
        "power_dissipation_w": {"U1": 0.5},
        "stackup": {"er": 4.3, "h_mm": 0.2, "t_mm": 0.035},
        "high_speed_nets": ["CLK"], "net_currents": {"VCC": 0.2},
        "rf_nets": ["ANT"], "rf_frequency_hz": 2.4e9,
    }, {})}
    assert ready["thermal"]["state"] == "READY"
    assert ready["si_pi"]["state"] == "READY"
    assert ready["rf"]["state"] == "READY"
    assert ready["emc"]["status"] == "not_supported"
    assert "NOT SUPPORTED" in ready["emc"]["state"]
    assert ready["em_solver"]["status"] == "planned"
