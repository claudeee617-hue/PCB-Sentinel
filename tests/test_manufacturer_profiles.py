"""Tests for manufacturer DFM profiles (p1/manufacturer-dfm-profiles)."""
from __future__ import annotations

import math

from pcb_sentinel.engine.profiles import MANUFACTURER_PROFILES, DEFAULT_MANUFACTURER


REQUIRED_KEYS = {
    "name", "version", "max_layers", "min_track", "min_clearance",
    "min_drill", "min_annular", "min_hole_to_hole", "edge_clearance",
    "min_silk_width", "min_mask_sliver",
}


def test_default_profile_exists():
    assert DEFAULT_MANUFACTURER in MANUFACTURER_PROFILES


def test_all_profiles_have_required_keys():
    for pid, profile in MANUFACTURER_PROFILES.items():
        missing = REQUIRED_KEYS - set(profile)
        assert not missing, f"{pid} missing keys: {sorted(missing)}"


def test_profile_values_are_finite_and_positive():
    numeric_keys = REQUIRED_KEYS - {"name", "version", "max_layers"}
    for pid, profile in MANUFACTURER_PROFILES.items():
        assert isinstance(profile["max_layers"], int) and profile["max_layers"] >= 1
        for key in numeric_keys:
            value = profile[key]
            assert isinstance(value, (int, float)), f"{pid}.{key} not numeric"
            assert math.isfinite(value), f"{pid}.{key} not finite"
            assert value > 0, f"{pid}.{key} not positive"


def test_new_manufacturer_profiles_present():
    for pid in ("jlcpcb-4layer", "pcbway-2layer", "pcbway-4layer"):
        assert pid in MANUFACTURER_PROFILES, f"missing profile {pid}"


def test_version_strings_are_nonempty():
    for pid, profile in MANUFACTURER_PROFILES.items():
        assert isinstance(profile["version"], str) and profile["version"].strip()


def test_source_comments_present():
    text = open("pcb_sentinel/engine/profiles.py", encoding="utf-8").read()
    assert "https://jlcpcb.com/capabilities/pcb-capabilities" in text
    assert "https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html" in text
    assert "retrieved 2026-12-20" in text
PY