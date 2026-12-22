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
        # Project baseline, not a vendor claim. Verify each limit with the chosen fab.
        "source": "project-baseline:generic-2layer (conservative default, not vendor-verified)",
        "source_date": "2026-12-20",
        "source_notes": "All limits are project defaults for a generic 2-layer process; they are not copied from a vendor page. Confirm with the fabricator before ordering.",
        "field_sources": {k: "project baseline (not vendor-verified), 2026-12-20" for k in (
            "max_layers", "min_track", "min_clearance", "min_drill", "min_annular", "min_hole_to_hole",
            "edge_clearance", "min_silk_width", "min_mask_sliver")},
    },
    "generic-4layer": {
        "name": "Generic 4-layer fab", "version": "2026.1", "max_layers": 4,
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.1,
        "min_hole_to_hole": 0.2, "edge_clearance": 0.25, "min_silk_width": 0.12, "min_mask_sliver": 0.08,
        "source": "project-baseline:generic-4layer (conservative default, not vendor-verified)",
        "source_date": "2026-12-20",
        "source_notes": "All limits are project defaults for a generic 4-layer process; they are not copied from a vendor page. Confirm with the fabricator before ordering.",
        "field_sources": {k: "project baseline (not vendor-verified), 2026-12-20" for k in (
            "max_layers", "min_track", "min_clearance", "min_drill", "min_annular", "min_hole_to_hole",
            "edge_clearance", "min_silk_width", "min_mask_sliver")},
    },
    "jlcpcb-2layer": {
        "name": "JLCPCB 2-layer standard", "version": "2026.1", "max_layers": 2,
        "min_track": 0.127, "min_clearance": 0.127, "min_drill": 0.3, "min_annular": 0.13,
        "min_hole_to_hole": 0.254, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "source": "https://jlcpcb.com/capabilities/pcb-capabilities",
        "source_date": "2026-12-20",
        "source_notes": "Values recorded from JLCPCB capabilities page on 2026-12-20; hole-to-hole, edge clearance, silk width and mask sliver are conservative process values unless shown on the page at that date.",
        "field_sources": {
            "max_layers": "JLCPCB capabilities, 2026-12-20",
            "min_track": "JLCPCB capabilities, 2026-12-20",
            "min_clearance": "JLCPCB capabilities, 2026-12-20",
            "min_drill": "JLCPCB capabilities, 2026-12-20",
            "min_annular": "JLCPCB capabilities, 2026-12-20",
            "min_hole_to_hole": "JLCPCB capabilities/order page limit, 2026-12-20; confirm current value",
            "edge_clearance": "JLCPCB capabilities, 2026-12-20",
            "min_silk_width": "JLCPCB capabilities, 2026-12-20",
            "min_mask_sliver": "JLCPCB capabilities, 2026-12-20",
        },
    },
    # Source: https://jlcpcb.com/capabilities/pcb-capabilities (retrieved 2026-12-20).
    # Multilayer (4+ layer) standard process, 1 oz outer copper. Track/space 0.09 mm,
    # via hole 0.25 mm, annular ring 0.15 mm, copper-to-edge 0.2 mm, silk 0.15 mm.
    "jlcpcb-4layer": {
        "name": "JLCPCB 4-layer standard", "version": "2026.1", "max_layers": 4,
        "min_track": 0.09, "min_clearance": 0.09, "min_drill": 0.25, "min_annular": 0.15,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.2, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "source": "https://jlcpcb.com/capabilities/pcb-capabilities",
        "source_date": "2026-12-20",
        "source_notes": "Multilayer (4+ layer), 1 oz outer copper: track/space 0.09 mm, via hole 0.25 mm, annular ring 0.15 mm, copper-to-edge 0.2 mm, silk 0.15 mm recorded 2026-12-20.",
        "field_sources": {
            "max_layers": "JLCPCB capabilities, 2026-12-20",
            "min_track": "JLCPCB capabilities, 2026-12-20",
            "min_clearance": "JLCPCB capabilities, 2026-12-20",
            "min_drill": "JLCPCB capabilities, 2026-12-20",
            "min_annular": "JLCPCB capabilities, 2026-12-20",
            "min_hole_to_hole": "JLCPCB capabilities, 2026-12-20; confirm current value",
            "edge_clearance": "JLCPCB capabilities, 2026-12-20",
            "min_silk_width": "JLCPCB capabilities, 2026-12-20",
            "min_mask_sliver": "JLCPCB capabilities, 2026-12-20",
        },
    },
    # Source: https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html (retrieved 2026-12-20).
    # Standard 2-layer process. Min trace/spacing 0.1 mm manufacturable (0.15 mm recommended),
    # min drill 0.2 mm, annular ring 0.15 mm. Hole-to-hole and edge clearance are not
    # published as single numbers on that page; conservative values are used here.
    "pcbway-2layer": {
        "name": "PCBWay 2-layer standard", "version": "2026.1", "max_layers": 2,
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.15,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "source": "https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html",
        "source_date": "2026-12-20",
        "source_notes": "Min trace/spacing, min drill and annular ring recorded from PCBWay tolerances page on 2026-12-20. Hole-to-hole, edge clearance, silk width and mask sliver are conservative project values, not single published numbers on that page.",
        "field_sources": {
            "max_layers": "PCBWay 2-layer standard, 2026-12-20",
            "min_track": "PCBWay tolerances page, 2026-12-20",
            "min_clearance": "PCBWay tolerances page, 2026-12-20",
            "min_drill": "PCBWay tolerances page, 2026-12-20",
            "min_annular": "PCBWay tolerances page, 2026-12-20",
            "min_hole_to_hole": "conservative project default (not published on cited page), 2026-12-20",
            "edge_clearance": "conservative project default (not published on cited page), 2026-12-20",
            "min_silk_width": "conservative project default (not published on cited page), 2026-12-20",
            "min_mask_sliver": "conservative project default (not published on cited page), 2026-12-20",
        },
    },
    # Source: https://www.pcbway.com/pcb_prototype/4_Layer_pcb/150x100mm.html (retrieved 2026-12-20).
    # Standard 4-layer process. Min trace/spacing 4 mil (0.1 mm), min hole 0.2 mm.
    # Annular ring, hole-to-hole and edge clearance follow the PCBWay standard values above.
    "pcbway-4layer": {
        "name": "PCBWay 4-layer standard", "version": "2026.1", "max_layers": 4,
        "min_track": 0.1, "min_clearance": 0.1, "min_drill": 0.2, "min_annular": 0.15,
        "min_hole_to_hole": 0.25, "edge_clearance": 0.3, "min_silk_width": 0.15, "min_mask_sliver": 0.1,
        "source": "https://www.pcbway.com/pcb_prototype/4_Layer_pcb/150x100mm.html",
        "source_date": "2026-12-20",
        "source_notes": "4-layer standard process: min trace/spacing 0.1 mm and min hole 0.2 mm recorded from PCBWay 4-layer page on 2026-12-20. Annular, hole-to-hole, edge clearance, silk and mask values are inherited conservative values from the PCBWay 2-layer profile.",
        "field_sources": {
            "max_layers": "PCBWay 4-layer page, 2026-12-20",
            "min_track": "PCBWay 4-layer page, 2026-12-20",
            "min_clearance": "PCBWay 4-layer page, 2026-12-20",
            "min_drill": "PCBWay 4-layer page, 2026-12-20",
            "min_annular": "inherited from pcbway-2layer profile (not on cited 4-layer page), 2026-12-20",
            "min_hole_to_hole": "inherited from pcbway-2layer profile (not on cited 4-layer page), 2026-12-20",
            "edge_clearance": "inherited from pcbway-2layer profile (not on cited 4-layer page), 2026-12-20",
            "min_silk_width": "inherited from pcbway-2layer profile (not on cited 4-layer page), 2026-12-20",
            "min_mask_sliver": "inherited from pcbway-2layer profile (not on cited 4-layer page), 2026-12-20",
        },
    },
}

DEFAULT_MANUFACTURER = "generic-2layer"
