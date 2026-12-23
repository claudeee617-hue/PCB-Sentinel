"""Verification profiles and manufacturer DFM capability profiles.

Each numeric limit in a manufacturer profile has an entry in ``limit_basis`` that says
whether it is published by the fabricator or a conservative project estimate, with the
source URL and quote/note. Do not change a value without updating its evidence.
"""
from __future__ import annotations

PROFILES = {
    "Quick": {
        "description": "Project integrity, discovery, ERC/DRC, connectivity and basic manufacturing checks.",
        "checks": ["project_integrity", "schematic_parse", "pcb_parse", "native_erc", "native_drc",
                   "schematic_static", "connectivity", "board_outline", "gerber_completeness"],
    },
    "Standard": {
        "description": "Quick plus full route graph, width/clearance/zone checks, BOM, schematic-to-PCB parity and power heuristics.",
        "checks": ["project_integrity", "schematic_parse", "pcb_parse", "native_erc", "native_drc",
                   "schematic_static", "connectivity", "board_outline", "track_width", "clearance",
                   "copper_edge", "annular_ring", "hole_spacing", "courtyard_overlap", "via_checks",
                   "zone_checks", "silk_width", "silk_over_pad", "mask_sliver", "mask_bridge", "gerber_completeness", "gerber_vs_pcb", "drill_vs_pcb",
                   "sch_pcb_parity", "bom_checks", "bom_vs_pcb", "sch_bom_parity", "sch_placement_parity", "bom_placement_parity", "bom_sch_value_footprint", "placement_vs_pcb", "models3d",
                   "power_integrity"],
    },
    "Deep": {
        "description": "Standard plus circuit simulation where models exist, geometry coverage, power estimates and detailed report.",
        "checks": ["project_integrity", "schematic_parse", "pcb_parse", "native_erc", "native_drc",
                   "schematic_static", "connectivity", "board_outline", "track_width", "clearance",
                   "copper_edge", "annular_ring", "hole_spacing", "courtyard_overlap", "via_checks",
                   "zone_checks", "silk_width", "silk_over_pad", "mask_sliver", "mask_bridge", "gerber_completeness", "gerber_vs_pcb", "drill_vs_pcb",
                   "sch_pcb_parity", "bom_checks", "bom_vs_pcb", "sch_bom_parity", "sch_placement_parity", "bom_placement_parity", "bom_sch_value_footprint", "placement_vs_pcb", "models3d",
                   "power_integrity", "thermal", "sipi", "simulation"],
    },
    "High-Speed": {
        "description": "Deep plus differential pairs, length/skew, impedance estimates, return paths and transmission-line analysis where data exists.",
        "checks": ["project_integrity", "schematic_parse", "pcb_parse", "native_erc", "native_drc",
                   "schematic_static", "connectivity", "board_outline", "track_width", "clearance",
                   "copper_edge", "annular_ring", "hole_spacing", "courtyard_overlap", "via_checks",
                   "zone_checks", "silk_width", "silk_over_pad", "mask_sliver", "mask_bridge", "gerber_completeness", "gerber_vs_pcb", "drill_vs_pcb",
                   "sch_pcb_parity", "bom_checks", "bom_vs_pcb", "sch_bom_parity", "sch_placement_parity", "bom_placement_parity", "bom_sch_value_footprint", "placement_vs_pcb", "models3d",
                   "power_integrity", "thermal", "simulation", "highspeed", "sipi", "rf"],
    },
    "Manufacturing": {
        "description": "Fabrication profile checks, Gerber/drill inspection, assembly outputs and DFM.",
        "checks": ["project_integrity", "pcb_parse", "native_drc", "board_outline", "track_width",
                   "clearance", "copper_edge", "annular_ring", "hole_spacing", "via_checks",
                   "silk_width", "silk_over_pad", "mask_sliver", "mask_bridge", "gerber_completeness", "gerber_vs_pcb", "drill_vs_pcb", "bom_checks",
                   "bom_vs_pcb", "sch_bom_parity", "sch_placement_parity", "bom_placement_parity", "bom_sch_value_footprint", "placement_vs_pcb", "models3d"],
    },
    "Custom": {
        "description": "User selects checks, rule sets and external engines.",
        "checks": None,  # all checks unless options["checks"] narrows it
    },
}

_VERIFIED = "2026-12-20"
_JLC_URL = "https://jlcpcb.com/capabilities/pcb-capabilities"
_PCBWAY_TOL_URL = "https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html"
_PCBWAY_4L_URL = "https://www.pcbway.com/pcb_prototype/4_Layer_pcb/100x100mm.html"
_PCBWAY_RING_URL = "https://www.pcbway.com/pcb_prototype/Annular_rings.html"
_PCBWAY_HOLE_URL = "https://www.pcbway.com/helpcenter/Engineering_Questions/The_spacing_from_one_hole_to_another_is_too_narrow.html"


def _published(source: str, quote: str) -> dict:
    return {"basis": "published", "source": source, "quote": quote}


def _estimate(note: str) -> dict:
    return {"basis": "conservative_estimate", "source": "", "note": note}


def _generic_limit(value_note: str) -> dict:
    return {"basis": "conservative_estimate", "source": "", "note": f"Internal default, not a fab publication: {value_note}"}


MANUFACTURER_PROFILES = {
    "generic-2layer": {
        "name": "Generic 2-layer fab", "version": "2026.1", "internal": True, "max_layers": 2,
        "verified_on": _VERIFIED, "source_urls": [],
        "min_track": 0.15, "min_clearance": 0.15, "min_drill": 0.3, "min_annular": 0.13,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "limit_basis": {
            "min_track": _generic_limit("0.15 mm common prototype geometry"),
            "min_clearance": _generic_limit("0.15 mm common prototype geometry"),
            "min_drill": _generic_limit("0.30 mm common prototype drill"),
            "min_annular": _generic_limit("0.13 mm common prototype ring"),
            "min_hole_to_hole": _generic_limit("0.25 mm common prototype spacing"),
            "edge_clearance": _generic_limit("0.30 mm common prototype copper pullback"),
            "min_silk_width": _generic_limit("0.15 mm common legend width"),
            "min_mask_sliver": _generic_limit("0.10 mm common mask dam target"),
        },
        "notes": ["Internal reference values only. Select a named manufacturer profile for source-backed limits."],
    },
    "generic-4layer": {
        "name": "Generic 4-layer fab", "version": "2026.1", "internal": True, "max_layers": 4,
        "verified_on": _VERIFIED, "source_urls": [],
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.1,
        "min_hole_to_hole": 0.2, "edge_clearance": 0.25, "min_silk_width": 0.12, "min_mask_sliver": 0.08,
        "limit_basis": {
            "min_track": _generic_limit("0.10 mm common multilayer geometry"),
            "min_clearance": _generic_limit("0.10 mm common multilayer geometry"),
            "min_drill": _generic_limit("0.20 mm common multilayer drill"),
            "min_annular": _generic_limit("0.10 mm common multilayer ring"),
            "min_hole_to_hole": _generic_limit("0.20 mm common multilayer spacing"),
            "edge_clearance": _generic_limit("0.25 mm common multilayer pullback"),
            "min_silk_width": _generic_limit("0.12 mm common legend width"),
            "min_mask_sliver": _generic_limit("0.08 mm common mask dam target"),
        },
        "notes": ["Internal reference values only. Select a named manufacturer profile for source-backed limits."],
    },
    # JLCPCB 2-layer standard (1 oz outer copper), retrieved 2026-12-20.
    "jlcpcb-2layer": {
        "name": "JLCPCB 2-layer standard (1 oz)", "version": "2026.1", "max_layers": 2,
        "verified_on": _VERIFIED, "source_urls": [_JLC_URL],
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.15, "min_annular": 0.18,
        "min_hole_to_hole": 0.2, "min_pad_hole_to_hole": 0.45, "min_via_hole_to_hole": 0.2,
        "edge_clearance": 0.2, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "limit_basis": {
            "min_track": _published(_JLC_URL, "Min. track width and spacing (1 oz): 1- and 2-layer 0.10 / 0.10 mm (4 / 4 mil)."),
            "min_clearance": _published(_JLC_URL, "Min. track width and spacing (1 oz): 1- and 2-layer 0.10 / 0.10 mm (4 / 4 mil)."),
            "min_drill": _published(_JLC_URL, "Drill Diameter: 2-layer 0.15-6.3 mm. Min. via hole size/diameter: 0.15/0.25 mm (0.1/0.2 mm only for board thickness <=1 mm with ENIG/OSP)."),
            "min_annular": _published(_JLC_URL, "PTH annular ring 2-layer 1 oz: recommended 0.25 mm or above; absolute minimum 0.18 mm."),
            "min_hole_to_hole": _published(_JLC_URL, "Via Hole-to-Hole Spacing: 0.2 mm."),
            "min_pad_hole_to_hole": _published(_JLC_URL, "Pad Hole-to-Hole Spacing: 0.45 mm."),
            "min_via_hole_to_hole": _published(_JLC_URL, "Via Hole-to-Hole Spacing: 0.2 mm."),
            "edge_clearance": _published(_JLC_URL, "Routed: copper clearance from routed board edges >=0.2 mm. V-cut edges require 0.4 mm."),
            "min_silk_width": _published(_JLC_URL, "Legend minimum line width >=0.15 mm."),
            "min_mask_sliver": _published(_JLC_URL, "Soldermask bridge 1 oz: minimum pad spacing 0.10 mm (green, red, yellow, blue, purple); 0.13 mm for black/white."),
        },
        "notes": [
            "Published minimums. Designs near these limits can cost more or need review.",
            "The profile uses the routed-edge pullback (0.2 mm); use 0.4 mm for V-cut edges.",
            "The profile uses green/standard mask bridge (0.10 mm); black/white mask needs 0.13 mm.",
        ],
    },
    # JLCPCB multilayer standard (4-layer, 1 oz outer copper), retrieved 2026-12-20.
    "jlcpcb-4layer": {
        "name": "JLCPCB 4-layer standard (1 oz)", "version": "2026.1", "max_layers": 4,
        "verified_on": _VERIFIED, "source_urls": [_JLC_URL, "https://jlcpcb.com/features/4-layer-pcb"],
        "min_track": 0.09, "min_clearance": 0.09, "min_drill": 0.15, "min_annular": 0.15,
        "min_hole_to_hole": 0.2, "min_pad_hole_to_hole": 0.45, "min_via_hole_to_hole": 0.2,
        "edge_clearance": 0.2, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "limit_basis": {
            "min_track": _published(_JLC_URL, "Min. track width and spacing (1 oz): Multilayer 0.09 / 0.09 mm (3.5 / 3.5 mil)."),
            "min_clearance": _published(_JLC_URL, "Min. track width and spacing (1 oz): Multilayer 0.09 / 0.09 mm (3.5 / 3.5 mil)."),
            "min_drill": _published(_JLC_URL, "Drill Diameter: Multilayer 0.15-6.3 mm. Min. via hole size/diameter: 0.15/0.25 mm (0.1/0.2 mm only for board thickness <=1 mm with ENIG/OSP)."),
            "min_annular": _published(_JLC_URL, "PTH annular ring Multilayer 1 oz: recommended 0.20 mm or above; absolute minimum 0.15 mm."),
            "min_hole_to_hole": _published(_JLC_URL, "Via Hole-to-Hole Spacing: 0.2 mm."),
            "min_pad_hole_to_hole": _published(_JLC_URL, "Pad Hole-to-Hole Spacing: 0.45 mm."),
            "min_via_hole_to_hole": _published(_JLC_URL, "Via Hole-to-Hole Spacing: 0.2 mm."),
            "edge_clearance": _published(_JLC_URL, "Routed: copper clearance from routed board edges >=0.2 mm. V-cut edges require 0.4 mm."),
            "min_silk_width": _published(_JLC_URL, "Legend minimum line width >=0.15 mm."),
            "min_mask_sliver": _published(_JLC_URL, "Soldermask bridge 1 oz: minimum pad spacing 0.10 mm (green, red, yellow, blue, purple); 0.13 mm for black/white."),
        },
        "notes": [
            "Published minimums for 1 oz outer copper multilayer boards.",
            "The profile uses the routed-edge pullback (0.2 mm); use 0.4 mm for V-cut edges.",
            "0.09 mm track/space is the published minimum; 3 mil is accepted only in BGA fan-out areas.",
        ],
    },
    # PCBWay standard 2-layer process, tolerance page retrieved 2026-12-20.
    "pcbway-2layer": {
        "name": "PCBWay 2-layer standard", "version": "2026.1", "max_layers": 2,
        "verified_on": _VERIFIED,
        "source_urls": [_PCBWAY_TOL_URL, _PCBWAY_4L_URL, _PCBWAY_RING_URL, _PCBWAY_HOLE_URL],
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.15,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "limit_basis": {
            "min_track": _published(_PCBWAY_TOL_URL, "Min Trace 0.1 mm/4 mil; strongly suggest above 6 mil (0.15 mm) to save cost."),
            "min_clearance": _published(_PCBWAY_TOL_URL, "Min Spacing: min manufacturable spacing is 4 mil (0.1 mm), strongly suggest above 6 mil (0.15 mm)."),
            "min_drill": _published(_PCBWAY_TOL_URL, "Drill Sizes (CNC) 0.2-6.3 mm; min drill size is 0.2 mm."),
            "min_annular": _published(_PCBWAY_RING_URL, "Typically, the minimum width of the annular ring is 0.15 mm (6 mil)."),
            "min_hole_to_hole": _estimate("The tolerance page gives no single cross-net hole-to-hole value. The help centre lists 0.3 mm for same-net PTH, 0.15 mm for vias and 0.2 mm for NPTH at 1 oz; 0.25 mm is used here as a conservative design target. Confirm tight hole arrays with PCBWay."),
            "edge_clearance": _published(_PCBWAY_TOL_URL, "Table: Normal Width between profile and copper 0.3 mm (min 0.25 mm in the tolerance table)."),
            "min_silk_width": _published(_PCBWAY_TOL_URL, "Minimum Character Width (Legend) 0.15 mm; minimum height 0.8 mm."),
            "min_mask_sliver": _estimate("The public tolerance page does not state a solder-mask bridge minimum. 0.10 mm is used as a conservative project target; confirm with PCBWay for the chosen mask colour and copper weight."),
        },
        "notes": [
            "Published minimums where stated; two values are clearly marked conservative estimates.",
            "PCBWay recommends 0.15 mm trace/space for cost, while 0.10 mm is the published minimum.",
            "Annular ring 0.15 mm applies to pads with a via in the middle; the tolerance table lists 0.2 mm PTH pad single-side width as a normal value.",
        ],
    },
    # PCBWay standard 4-layer process, product and tolerance pages retrieved 2026-12-20.
    "pcbway-4layer": {
        "name": "PCBWay 4-layer standard", "version": "2026.1", "max_layers": 4,
        "verified_on": _VERIFIED,
        "source_urls": [_PCBWAY_TOL_URL, _PCBWAY_4L_URL, _PCBWAY_RING_URL, _PCBWAY_HOLE_URL],
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.15,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "limit_basis": {
            "min_track": _published(_PCBWAY_4L_URL, "4-layer order options: Min. Line Spacing & Min. Line Width: 4/4 mil (0.10 mm)."),
            "min_clearance": _published(_PCBWAY_4L_URL, "4-layer order options: Min. Line Spacing & Min. Line Width: 4/4 mil (0.10 mm)."),
            "min_drill": _published(_PCBWAY_4L_URL, "4-layer order options: Min hole size 0.2 mm / 0.25 mm / 0.3 mm and up."),
            "min_annular": _published(_PCBWAY_RING_URL, "Typically, the minimum width of the annular ring is 0.15 mm (6 mil)."),
            "min_hole_to_hole": _estimate("The tolerance page gives no single cross-net hole-to-hole value. The help centre lists 0.3 mm for same-net PTH, 0.15 mm for vias and 0.2 mm for NPTH at 1 oz; 0.25 mm is used here as a conservative design target. Confirm tight hole arrays with PCBWay."),
            "edge_clearance": _published(_PCBWAY_TOL_URL, "Table: Normal Width between profile and copper 0.3 mm (min 0.25 mm in the tolerance table)."),
            "min_silk_width": _published(_PCBWAY_TOL_URL, "Minimum Character Width (Legend) 0.15 mm; minimum height 0.8 mm."),
            "min_mask_sliver": _estimate("The public tolerance page does not state a solder-mask bridge minimum. 0.10 mm is used as a conservative project target; confirm with PCBWay for the chosen mask colour and copper weight."),
        },
        "notes": [
            "Published minimums where stated; hole-to-hole and mask sliver are conservative estimates.",
            "Inner copper options are 1 oz / 1.5 oz (35 / 50 um) per the tolerance page.",
        ],
    },
}


def _derive_citation_fields(profiles: dict) -> None:
    """Expose flat citation fields (source, source_date, source_notes, field_sources).

    ``limit_basis`` stays the single source of truth; these fields are derived from it so
    the API and dashboard can show a short citation without a second copy that could drift.
    """
    for pid, prof in profiles.items():
        basis = prof.get("limit_basis") or {}
        urls = list(prof.get("source_urls") or [])
        date = prof.get("verified_on", "")
        prof["source"] = urls[0] if urls else f"project-baseline:{pid} (conservative default, not vendor-verified)"
        prof["source_date"] = date
        published = sorted(k for k, b in basis.items() if b.get("basis") == "published")
        estimated = sorted(k for k, b in basis.items() if b.get("basis") != "published")
        notes = []
        if published:
            notes.append("Published by the fabricator on " + date + ": " + ", ".join(published) + ".")
        if estimated:
            notes.append("Conservative project estimates (not a fab publication): " + ", ".join(estimated) + ".")
        notes.append("Confirm with the fabricator before ordering.")
        prof["source_notes"] = " ".join(notes)
        fs = {}
        for key, b in basis.items():
            fs[key] = (f"{b.get('source')}, {date}" if b.get("basis") == "published"
                       else f"conservative project estimate (not published), {date}")
        fs["max_layers"] = f"{prof.get('name')}, {date}" if urls else f"project baseline (not vendor-verified), {date}"
        prof["field_sources"] = fs


_derive_citation_fields(MANUFACTURER_PROFILES)

DEFAULT_MANUFACTURER = "generic-2layer"

# Project design rule (board.design_settings.rules in .kicad_pro) -> profile limit
_PROJECT_RULE_LIMITS = {
    "min_clearance": "min_clearance",
    "min_track_width": "min_track",
    "min_through_hole_diameter": "min_drill",
    "min_via_annular_width": "min_annular",
    "min_hole_to_hole": "min_hole_to_hole",
    "min_copper_edge_clearance": "edge_clearance",
}


def apply_project_rules(profile: dict, pro_data: dict | None) -> dict:
    """Use the board's own KiCad design rules when they are tighter than the profile.

    A board that declares 0.25 mm via drills in its project rules is checked against
    0.25 mm, not against a generic 0.30 mm guess. The applied limits are recorded in
    the returned profile under ``project_rules`` so the report shows their source.
    """
    out = dict(profile)
    if not isinstance(pro_data, dict):
        return out
    rules = ((pro_data.get("board") or {}).get("design_settings") or {}).get("rules") or {}
    if not isinstance(rules, dict):
        return out
    applied: dict[str, dict] = {}
    for rule_key, limit_key in _PROJECT_RULE_LIMITS.items():
        val = rules.get(rule_key)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
            continue
        current = out.get(limit_key)
        # A declared 0 is KiCad's "no limit" and is applied as such.
        if isinstance(current, (int, float)) and val < float(current):
            out[limit_key] = float(val)
            applied[limit_key] = {"value": float(val), "source": f"project rule {rule_key}"}
    if applied:
        out["project_rules"] = applied
        out["notes"] = list(profile.get("notes") or []) + [
            "Limits in project_rules come from the board's own KiCad design rules and are tighter than the selected profile."]
    return out
