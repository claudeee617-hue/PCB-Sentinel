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

## Gaps identified
- Schematic vs BOM reference parity (implemented: sch_bom_parity).
- BOM vs placement reference parity (implemented: bom_placement_parity).
- Schematic vs placement reference parity (not yet implemented).
- Gerber vs drill alignment (not yet implemented).
- BOM value/footprint vs schematic symbol value/footprint (not yet implemented).
- Placement side/position vs schematic placement hints (not yet implemented).

## Notes
Each implemented check returns NOT_APPLICABLE when a required artifact is missing.
