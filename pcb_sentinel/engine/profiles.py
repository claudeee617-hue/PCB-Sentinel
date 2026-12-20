"""Verification profiles and manufacturer capability profiles."""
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
                   "power_integrity", "simulation"],
    },
    "High-Speed": {
        "description": "Deep plus differential pairs, length/skew, impedance estimates, return paths and transmission-line analysis where data exists.",
        "checks": ["project_integrity", "schematic_parse", "pcb_parse", "native_erc", "native_drc",
                   "schematic_static", "connectivity", "board_outline", "track_width", "clearance",
                   "copper_edge", "annular_ring", "hole_spacing", "courtyard_overlap", "via_checks",
                   "zone_checks", "silk_width", "silk_over_pad", "mask_sliver", "mask_bridge", "gerber_completeness", "gerber_vs_pcb", "drill_vs_pcb",
                   "sch_pcb_parity", "bom_checks", "bom_vs_pcb", "sch_bom_parity", "sch_placement_parity", "bom_placement_parity", "bom_sch_value_footprint", "placement_vs_pcb", "models3d",
                   "power_integrity", "simulation", "highspeed"],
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

MANUFACTURER_PROFILES = {
    "generic-2layer": {
        "name": "Generic 2-layer fab", "version": "2026.1", "max_layers": 2,
        "min_track": 0.15, "min_clearance": 0.15, "min_drill": 0.3, "min_annular": 0.13,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
    },
    "generic-4layer": {
        "name": "Generic 4-layer fab", "version": "2026.1", "max_layers": 4,
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.1,
        "min_hole_to_hole": 0.2, "edge_clearance": 0.25, "min_silk_width": 0.12, "min_mask_sliver": 0.08,
    },
    "jlcpcb-2layer": {
        "name": "JLCPCB 2-layer standard", "version": "2026.1", "max_layers": 2,
        "min_track": 0.127, "min_clearance": 0.127, "min_drill": 0.3, "min_annular": 0.13,
        "min_hole_to_hole": 0.254, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
    },
}

DEFAULT_MANUFACTURER = "generic-2layer"
