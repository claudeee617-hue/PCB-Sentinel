# Cross-artifact check gap list (p1/cross-artifact-checks)

## Existing checks
- sch_pcb_parity: schematic symbols/footprints and net-to-pad assignment vs PCB.
- gerber_completeness: Gerber layer set vs PCB layers.
- gerber_vs_pcb: Gerber geometry vs native PCB.
- drill_vs_pcb: Excellon holes vs PCB holes.
- bom_checks: BOM internal completeness/consistency.
- bom_vs_pcb: BOM references vs PCB footprints.
- placement_vs_pcb: pick-and-place references/position/rotation vs PCB.
- models3d: 3D model references/resolution vs PCB.

## Implemented in this item
- sch_bom_parity: schematic references vs BOM references.
- bom_placement_parity: BOM references vs pick-and-place references.
- sch_placement_parity: schematic references vs pick-and-place references.
- bom_sch_value_footprint: BOM value and footprint vs schematic symbol.
- gerber_drill_alignment: drill hits vs Gerber board outline.

## Remaining gaps
- Placement side/position vs schematic placement hints: not implementable because schematic has no placement hints.
- Additional value/footprint comparison for PCB footprints vs BOM (partly covered by bom_vs_pcb).

## Notes
Each implemented check returns NOT_APPLICABLE when a required artifact is missing.
