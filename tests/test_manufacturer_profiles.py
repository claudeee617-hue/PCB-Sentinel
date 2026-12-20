"""Tests for manufacturer DFM profiles and traceable limit provenance."""
from __future__ import annotations

import datetime
import math
import re

from pcb_sentinel.engine.checks import REGISTRY
from pcb_sentinel.engine.checks.base import CheckContext
from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES, DEFAULT_MANUFACTURER
from pcb_sentinel.parsers import ProjectContext
from pcb_sentinel.parsers.kicad_pcb import parse_pcb

REQUIRED_KEYS = {
    "name", "version", "max_layers", "min_track", "min_clearance",
    "min_drill", "min_annular", "min_hole_to_hole", "edge_clearance",
    "min_silk_width", "min_mask_sliver", "verified_on", "source_urls", "limit_basis",
}
NUMERIC_LIMIT_KEYS = REQUIRED_KEYS - {"name", "version", "max_layers", "verified_on", "source_urls", "limit_basis"}
EXTRA_NUMERIC_KEYS = {"min_pad_hole_to_hole", "min_via_hole_to_hole"}
NAMES = ("jlcpcb-2layer", "jlcpcb-4layer", "pcbway-2layer", "pcbway-4layer")


def test_default_profile_exists():
    assert DEFAULT_MANUFACTURER in MANUFACTURER_PROFILES


def test_all_profiles_have_required_keys():
    for pid, profile in MANUFACTURER_PROFILES.items():
        missing = REQUIRED_KEYS - set(profile)
        assert not missing, f"{pid} missing keys: {sorted(missing)}"


def test_profile_values_are_finite_and_positive():
    for pid, profile in MANUFACTURER_PROFILES.items():
        assert isinstance(profile["max_layers"], int) and profile["max_layers"] >= 1
        for key in NUMERIC_LIMIT_KEYS:
            value = profile[key]
            assert isinstance(value, (int, float)), f"{pid}.{key} not numeric"
            assert math.isfinite(value), f"{pid}.{key} not finite"
            assert value > 0, f"{pid}.{key} not positive"


def test_new_manufacturer_profiles_present():
    for pid in NAMES:
        assert pid in MANUFACTURER_PROFILES, f"missing profile {pid}"


def test_version_and_verification_date_are_present():
    for pid, profile in MANUFACTURER_PROFILES.items():
        assert isinstance(profile["version"], str) and profile["version"].strip()
        vd = profile["verified_on"]
        assert isinstance(vd, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", vd), f"{pid} bad verified_on"
        datetime.date.fromisoformat(vd)  # raises if invalid


def test_every_limit_has_traceable_basis():
    for pid, profile in MANUFACTURER_PROFILES.items():
        numeric = NUMERIC_LIMIT_KEYS | (EXTRA_NUMERIC_KEYS & set(profile))
        assert set(profile["limit_basis"]) == numeric, f"{pid} basis keys do not match numeric limits"
        for key, basis in profile["limit_basis"].items():
            assert basis.get("basis") in ("published", "conservative_estimate"), f"{pid}.{key} bad basis"
            if basis["basis"] == "published":
                assert basis.get("source"), f"{pid}.{key} published limit needs a source URL"
                assert basis.get("quote"), f"{pid}.{key} published limit needs a quote"
                assert basis["source"] in profile["source_urls"], f"{pid}.{key} source not listed in source_urls"
            else:
                assert basis.get("note"), f"{pid}.{key} estimate needs an explanation note"
                assert not basis.get("source"), f"{pid}.{key} estimate must not pretend to be published"


def test_named_manufacturer_profiles_have_source_urls_and_dates():
    for pid in NAMES:
        profile = MANUFACTURER_PROFILES[pid]
        urls = profile["source_urls"]
        assert urls and all(str(u).startswith("https://") for u in urls), f"{pid} needs https source URLs"
        assert any(profile["limit_basis"][k]["basis"] == "published" for k in NUMERIC_LIMIT_KEYS)


def test_internal_generic_profiles_are_marked_estimates_not_published():
    for pid in ("generic-2layer", "generic-4layer"):
        profile = MANUFACTURER_PROFILES[pid]
        assert profile["internal"] is True
        assert profile["source_urls"] == []
        assert all(b["basis"] == "conservative_estimate" for b in profile["limit_basis"].values())


def test_critical_limits_for_each_named_profile():
    expected = {
        "jlcpcb-2layer": dict(min_track=0.10, min_clearance=0.10, min_drill=0.15, min_annular=0.18,
                              min_hole_to_hole=0.20, min_pad_hole_to_hole=0.45, edge_clearance=0.20,
                              min_silk_width=0.15, min_mask_sliver=0.10),
        "jlcpcb-4layer": dict(min_track=0.09, min_clearance=0.09, min_drill=0.15, min_annular=0.15,
                              min_hole_to_hole=0.20, min_pad_hole_to_hole=0.45, edge_clearance=0.20,
                              min_silk_width=0.15, min_mask_sliver=0.10),
        "pcbway-2layer": dict(min_track=0.10, min_clearance=0.10, min_drill=0.20, min_annular=0.15,
                              min_hole_to_hole=0.25, edge_clearance=0.30, min_silk_width=0.15,
                              min_mask_sliver=0.10),
        "pcbway-4layer": dict(min_track=0.10, min_clearance=0.10, min_drill=0.20, min_annular=0.15,
                              min_hole_to_hole=0.25, edge_clearance=0.30, min_silk_width=0.15,
                              min_mask_sliver=0.10),
    }
    for pid, limits in expected.items():
        profile = MANUFACTURER_PROFILES[pid]
        for key, value in limits.items():
            assert profile[key] == value, f"{pid}.{key}: expected {value}, got {profile[key]}"


def test_pcbway_published_vs_estimated_limits_are_explicit():
    for pid in ("pcbway-2layer", "pcbway-4layer"):
        basis = MANUFACTURER_PROFILES[pid]["limit_basis"]
        assert basis["min_track"]["basis"] == "published"
        assert basis["min_drill"]["basis"] == "published"
        assert basis["min_annular"]["basis"] == "published"
        assert basis["min_hole_to_hole"]["basis"] == "conservative_estimate"
        assert basis["min_mask_sliver"]["basis"] == "conservative_estimate"


def _spacing_result(tmp_path, body: str, profile_id: str):
    text = (
        '(kicad_pcb (version 20240108) (generator "pcbnew")\n'
        '  (general (thickness 1.6))\n'
        '  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))\n'
        '  (net 0 "") (net 1 "A")\n  ' + body + '\n)\n'
    )
    f = tmp_path / f"{profile_id}.kicad_pcb"
    f.write_text(text, encoding="utf-8")
    board = parse_pcb(f)
    ctx = CheckContext(project=ProjectContext(board=board), options={},
                       manufacturer=MANUFACTURER_PROFILES[profile_id])
    return REGISTRY["hole_spacing"].run(ctx)


def test_hole_spacing_uses_pad_and_via_limits_separately(tmp_path):
    vias = ('(via (at 10 10) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net 1))\n'
            '  (via (at 10.42 10) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net 1))')
    # 0.22 mm copper gap: passes JLCPCB via limit (0.2), fails generic (0.25)
    assert _spacing_result(tmp_path, vias, "jlcpcb-2layer").state == "PASS"
    assert _spacing_result(tmp_path, vias, "generic-2layer").state == "FAIL"

    pads = ('(footprint "P" (layer "F.Cu") (at 10 10)\n'
            '    (pad "1" thru_hole circle (at 0 0) (size 0.6 0.6) (drill 0.2) (layers "*.Cu" "*.Mask") (net 1 "A"))\n'
            '    (pad "2" thru_hole circle (at 0.6 0) (size 0.6 0.6) (drill 0.2) (layers "*.Cu" "*.Mask") (net 1 "A")))')
    # 0.40 mm copper gap: fails JLCPCB pad limit (0.45), passes generic (0.25)
    r = _spacing_result(tmp_path, pads, "jlcpcb-2layer")
    assert r.state == "FAIL"
    assert "0.450" in r.findings[0].title
    assert _spacing_result(tmp_path, pads, "generic-2layer").state == "PASS"


def test_source_urls_are_documented_in_file():
    text = open("pcb_sentinel/engine/profiles.py", encoding="utf-8").read()
    assert "https://jlcpcb.com/capabilities/pcb-capabilities" in text
    assert "https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html" in text
    assert "2026-12-20" in text
