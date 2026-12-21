# Manufacturer DFM profiles

Profiles live in `pcb_sentinel/engine/profiles.py` (`MANUFACTURER_PROFILES`). Every profile
has a `verified_on` date, a `source_urls` list, and a `limit_basis` entry for each numeric
limit. A basis is either:

- `published` — the fabricator page states the value; `source` and `quote` are included.
- `conservative_estimate` — the public page does not state a usable single value; `note`
  explains the assumption. This is a project design target, not a fabricator promise.

Generic profiles (`generic-2layer`, `generic-4layer`) are internal defaults, not fab
publications. They have `internal: true`, no source URLs and only conservative estimates.

## Verified profiles (2026-12-20)

| Profile | Source | Published minimums used | Conservative estimates |
| --- | --- | --- | --- |
| `jlcpcb-2layer` | https://jlcpcb.com/capabilities/pcb-capabilities | track/space 0.10 mm, drill 0.15 mm, annular 0.18 mm (absolute min, 1 oz), via hole spacing 0.20 mm, pad hole spacing 0.45 mm, routed edge 0.20 mm, silk 0.15 mm, mask bridge 0.10 mm | none |
| `jlcpcb-4layer` | https://jlcpcb.com/capabilities/pcb-capabilities , https://jlcpcb.com/features/4-layer-pcb | track/space 0.09 mm, drill 0.15 mm, annular 0.15 mm (absolute min, 1 oz), via hole spacing 0.20 mm, pad hole spacing 0.45 mm, routed edge 0.20 mm, silk 0.15 mm, mask bridge 0.10 mm | none |
| `pcbway-2layer` | https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html , https://www.pcbway.com/pcb_prototype/Annular_rings.html , https://www.pcbway.com/helpcenter/Engineering_Questions/The_spacing_from_one_hole_to_another_is_too_narrow.html | track/space 0.10 mm, drill 0.20 mm, annular 0.15 mm, edge 0.30 mm, silk 0.15 mm | hole-to-hole 0.25 mm, mask sliver 0.10 mm |
| `pcbway-4layer` | https://www.pcbway.com/pcb_prototype/4_Layer_pcb/100x100mm.html , https://www.pcbway.com/pcb_prototype/PCB_Manufacturing_tolerances.html , https://www.pcbway.com/pcb_prototype/Annular_rings.html , https://www.pcbway.com/helpcenter/Engineering_Questions/The_spacing_from_one_hole_to_another_is_too_narrow.html | track/space 0.10 mm, drill 0.20 mm, annular 0.15 mm, edge 0.30 mm, silk 0.15 mm | hole-to-hole 0.25 mm, mask sliver 0.10 mm |

The fabricator pages can change. Re-check the source and update `verified_on` and the basis
before changing a limit. Do not treat these profiles as a quote or a guarantee; tight
geometry can add cost or require engineering review.
