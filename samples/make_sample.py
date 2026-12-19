"""Generate the DemoBoard KiCad project, Gerbers, drills, BOM, placement, 3D model and ZIP.

The sample contains intentional defects so every check family has something real to find:
- C1 pad 2 has the wrong net on the PCB (schematic/PCB parity mismatch, and trace passes near)
- LED_A track is 0.1 mm wide (below net class and fab minimum) -> Tier A width repair
- FILT stub ends near LED_A track -> clearance violation + dangling endpoint
- One orphan GND track fragment -> Tier A remove repair
- Small via annular ring (0.5/0.4)
- FILT net is unrouted to J2.1 -> open connection
- R6.2 is unconnected in schematic -> unconnected pin + parity mismatch
- R3 has no footprint assignment
- U1 3D model is missing
- BOM misses U1, has extra R99, R1 quantity 2, missing MPNs
- Placement misses R6, R4 offset 0.3 mm, C1 rotation 5 deg
- Edge.Cuts Gerber is 0.8 mm wider than the native outline -> Gerber/PCB mismatch
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "DemoBoard"


def n(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".")


# ------------------------------------------------------------------ schematic

LIB_SYMBOLS = """
  (lib_symbols
    (symbol "Device:R" (pin_numbers hide) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "R" (at 2 0 90) (effects (font (size 1.27 1.27))))
      (property "Value" "R" (at 0 0 90) (effects (font (size 1.27 1.27))))
      (symbol "R_0_1" (rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none))))
      (symbol "R_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin passive line (at 0 -3.81 90) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))))
    (symbol "Device:C" (pin_numbers hide) (pin_names (offset 0.254)) (in_bom yes) (on_board yes)
      (property "Reference" "C" (at 0.635 2.54 0) (effects (font (size 1.27 1.27)) (justify left)))
      (property "Value" "C" (at 0.635 -2.54 0) (effects (font (size 1.27 1.27)) (justify left)))
      (symbol "C_0_1" (polyline (pts (xy -2.032 -0.762) (xy 2.032 -0.762)) (stroke (width 0.508) (type default)) (fill (type none)))
                       (polyline (pts (xy -2.032 0.762) (xy 2.032 0.762)) (stroke (width 0.508) (type default)) (fill (type none))))
      (symbol "C_1_1"
        (pin passive line (at 0 3.81 270) (length 2.794) (name "~" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin passive line (at 0 -3.81 90) (length 2.794) (name "~" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))))
    (symbol "Device:LED" (pin_numbers hide) (pin_names (offset 1.016) hide) (in_bom yes) (on_board yes)
      (property "Reference" "D" (at 0 2.54 0) (effects (font (size 1.27 1.27))))
      (property "Value" "LED" (at 0 -2.54 0) (effects (font (size 1.27 1.27))))
      (symbol "LED_0_1" (polyline (pts (xy -1.27 -1.27) (xy -1.27 1.27)) (stroke (width 0.254) (type default)) (fill (type none))))
      (symbol "LED_1_1"
        (pin passive line (at 0 3.81 270) (length 2.54) (name "K" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin passive line (at 0 -3.81 90) (length 2.54) (name "A" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))))
    (symbol "Connector:Conn_01x02" (pin_names (offset 1.016) hide) (in_bom yes) (on_board yes)
      (property "Reference" "J" (at 0 2.54 0) (effects (font (size 1.27 1.27))))
      (property "Value" "Conn_01x02" (at 0 -2.54 0) (effects (font (size 1.27 1.27))))
      (symbol "Conn_01x02_1_1"
        (pin passive line (at 0 2.54 270) (length 2.54) (name "Pin_1" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin passive line (at 0 -2.54 90) (length 2.54) (name "Pin_2" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))))
    (symbol "Regulator:REG3" (pin_names (offset 1.016)) (in_bom yes) (on_board yes)
      (property "Reference" "U" (at 0 5.08 0) (effects (font (size 1.27 1.27))))
      (property "Value" "REG3" (at 0 -5.08 0) (effects (font (size 1.27 1.27))))
      (symbol "REG3_0_1" (rectangle (start -5.08 5.08) (end 5.08 -5.08) (stroke (width 0.254) (type default)) (fill (type background))))
      (symbol "REG3_1_1"
        (pin power_in line (at 0 5.08 270) (length 2.54) (name "VIN" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin power_in line (at 0 -5.08 90) (length 2.54) (name "GND" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
        (pin power_out line (at 5.08 0 180) (length 2.54) (name "VOUT" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))))
    (symbol "power:+5V" (power) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "#PWR" (at 0 -3.81 0) (effects (font (size 1.27 1.27)) hide))
      (property "Value" "+5V" (at 0 3.556 0) (effects (font (size 1.27 1.27))))
      (symbol "+5V_1_1" (pin power_in line (at 0 0 90) (length 0) (hide yes) (name "+5V" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))))
    (symbol "power:+3V3" (power) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "#PWR" (at 0 -3.81 0) (effects (font (size 1.27 1.27)) hide))
      (property "Value" "+3V3" (at 0 3.556 0) (effects (font (size 1.27 1.27))))
      (symbol "+3V3_1_1" (pin power_in line (at 0 0 90) (length 0) (hide yes) (name "+3V3" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))))
    (symbol "power:GND" (power) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "#PWR" (at 0 -6.35 0) (effects (font (size 1.27 1.27)) hide))
      (property "Value" "GND" (at 0 -3.81 0) (effects (font (size 1.27 1.27))))
      (symbol "GND_1_1" (pin power_in line (at 0 0 270) (length 0) (hide yes) (name "GND" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))))
  )
"""

_uid = 0


def uid() -> str:
    global _uid
    _uid += 1
    return f"00000000-0000-4000-8000-{_uid:012d}"


def sch_symbol(lib_id: str, ref: str, value: str, footprint: str, x: float, y: float, pins: list[str]) -> str:
    pin_lines = " ".join(f'(pin "{p}" (uuid "{uid()}"))' for p in pins)
    return f"""  (symbol (lib_id "{lib_id}") (at {n(x)} {n(y)} 0) (unit 1)
    (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid()}")
    (property "Reference" "{ref}" (at {n(x + 2.54)} {n(y - 1.27)} 0) (effects (font (size 1.27 1.27)) (justify left)))
    (property "Value" "{value}" (at {n(x + 2.54)} {n(y + 1.27)} 0) (effects (font (size 1.27 1.27)) (justify left)))
    (property "Footprint" "{footprint}" (at {n(x)} {n(y)} 0) (effects (font (size 1.27 1.27)) hide))
    {pin_lines}
    (instances (project "DemoBoard" (path "/{uid()}" (reference "{ref}") (unit 1))))
  )"""


def build_schematic() -> str:
    body = []
    wires = []
    labels = []

    def wire(x1, y1, x2, y2):
        wires.append(f'  (wire (pts (xy {n(x1)} {n(y1)}) (xy {n(x2)} {n(y2)})) (stroke (width 0) (type default)) (uuid "{uid()}"))')

    def label(text, x, y):
        labels.append(f'  (label "{text}" (at {n(x)} {n(y)} 0) (effects (font (size 1.27 1.27)) (justify left bottom)) (uuid "{uid()}"))')

    # components: (lib_id, ref, value, footprint, x, y, ytop_pin, ybot_pin, pins, top_label, bot_label)
    comps = [
        ("Device:R", "R1", "10k", "Resistor_SMD:R_0603", 40, 30, 26.19, 33.81, ["1", "2"], "+5V", "LED_A"),
        ("Device:LED", "D1", "LED", "LED_SMD:LED_0603", 55, 30, 26.19, 33.81, ["1", "2"], "LED_A", "GND"),
        ("Device:R", "R2", "1k", "Resistor_SMD:R_0603", 75, 30, 26.19, 33.81, ["1", "2"], "+5V", "FILT"),
        ("Device:C", "C1", "100nF", "Capacitor_SMD:C_0603", 90, 30, 26.19, 33.81, ["1", "2"], "FILT", "GND"),
        ("Device:R", "R3", "10k", "", 110, 30, 26.19, 33.81, ["1", "2"], "+5V", "DIV_OUT"),
        ("Device:R", "R4", "4.7k", "Resistor_SMD:R_0603", 125, 30, 26.19, 33.81, ["1", "2"], "DIV_OUT", "GND"),
        ("Device:R", "R6", "100k", "Resistor_SMD:R_0603", 140, 30, 26.19, 33.81, ["1", "2"], "+5V", ""),
        ("Device:C", "C2", "100nF", "Capacitor_SMD:C_0603", 185, 30, 26.19, 33.81, ["1", "2"], "+3V3", "GND"),
        ("Connector:Conn_01x02", "J2", "Conn_01x02", "Connector:Conn_01x02", 200, 30, 27.46, 32.54, ["1", "2"], "FILT", "GND"),
    ]
    for lib, ref, val, fp, x, y, ytop, ybot, pins, tl, bl in comps:
        body.append(sch_symbol(lib, ref, val, fp, x, y, pins))
        if tl:
            wire(x, ytop, x, ytop - 2)
            label(tl, x, ytop - 2)
        if bl:
            wire(x, ybot, x, ybot + 2)
            label(bl, x, ybot + 2)

    # J1 with power symbols
    body.append(sch_symbol("Connector:Conn_01x02", "J1", "Conn_01x02", "Connector:Conn_01x02", 20, 30, ["1", "2"]))
    body.append(sch_symbol("power:+5V", "#PWR01", "+5V", "", 20, 24, ["1"]))
    body.append(sch_symbol("power:GND", "#PWR02", "GND", "", 20, 36, ["1"]))
    wire(20, 24, 20, 27.46)
    wire(20, 32.54, 20, 36)

    # U1 regulator
    body.append(sch_symbol("Regulator:REG3", "U1", "REG3", "Package_TO_SOT_SMD:SOT-23", 165, 30, ["1", "2", "3"]))
    wire(165, 24.92, 165, 22.92)
    label("+5V", 165, 22.92)
    wire(165, 35.08, 165, 37.08)
    label("GND", 165, 37.08)
    wire(170.08, 30, 173.0, 30)
    label("+3V3", 173.0, 30)

    return f"""(kicad_sch (version 20231120) (generator "eeschema") (generator_version "8.0")
  (uuid "{uid()}")
  (paper "A4")
  (title_block (title "DemoBoard - PCB Sentinel sample") (date "2026-12-18") (rev "1.0"))
{LIB_SYMBOLS}
{chr(10).join(body)}
{chr(10).join(wires)}
{chr(10).join(labels)}
  (sheet_instances (path "/" (page "1")))
)
"""


# ------------------------------------------------------------------ PCB data

NETS = {"": 0, "+5V": 1, "GND": 2, "LED_A": 3, "FILT": 4, "DIV_OUT": 5, "+3V3": 6, "Net-(C1-Pad2)": 7}

# footprint: (ref, value, fp_name, x, y, layer, pads, models)
# pad: (number, ptype, shape, rel_x, rel_y, w, h, drill, net, layers)
def smd_fp(ref, value, fp_name, x, y, n1, n2, net1, net2, models=None):
    return {
        "ref": ref, "value": value, "fp": fp_name, "x": x, "y": y, "layer": "F.Cu",
        "pads": [
            ("1", "smd", "roundrect", -0.8, 0.0, 0.8, 0.9, 0.0, net1, ["F.Cu", "F.Paste", "F.Mask"]),
            ("2", "smd", "roundrect", 0.8, 0.0, 0.8, 0.9, 0.0, net2, ["F.Cu", "F.Paste", "F.Mask"]),
        ],
        "models": models or [],
    }


def conn_fp(ref, x, y, net1, net2):
    return {
        "ref": ref, "value": "Conn_01x02", "fp": "Connector:Conn_01x02", "x": x, "y": y, "layer": "F.Cu",
        "pads": [
            ("1", "thru_hole", "circle", 0.0, -1.27, 1.6, 1.6, 1.0, net1, ["*.Cu", "*.Mask"]),
            ("2", "thru_hole", "circle", 0.0, 1.27, 1.6, 1.6, 1.0, net2, ["*.Cu", "*.Mask"]),
        ],
        "models": [],
    }


FOOTPRINTS = [
    conn_fp("J1", 4, 10, "+5V", "GND"),
    conn_fp("J2", 36, 8, "FILT", "GND"),
    smd_fp("R1", "10k", "Resistor_SMD:R_0603", 12, 8, "1", "2", "+5V", "LED_A",
           models=[("3d/R0603.step", (0, 0, 0), (1, 1, 1), (0, 0, 0))]),
    smd_fp("D1", "LED", "LED_SMD:LED_0603", 20, 8, "1", "2", "LED_A", "GND"),
    smd_fp("R2", "1k", "Resistor_SMD:R_0603", 12, 16, "1", "2", "+5V", "FILT"),
    smd_fp("C1", "100nF", "Capacitor_SMD:C_0603", 20, 16, "1", "2", "FILT", "Net-(C1-Pad2)"),
    smd_fp("R3", "10k", "Resistor_SMD:R_0603", 12, 24, "1", "2", "+5V", "DIV_OUT"),
    smd_fp("R4", "4.7k", "Resistor_SMD:R_0603", 22, 24, "1", "2", "DIV_OUT", "GND"),
    smd_fp("R6", "100k", "Resistor_SMD:R_0603", 28, 24, "1", "2", "+5V", ""),
    smd_fp("C2", "100nF", "Capacitor_SMD:C_0603", 28, 10, "1", "2", "+3V3", "GND"),
    {
        "ref": "U1", "value": "REG3", "fp": "Package_TO_SOT_SMD:SOT-23", "x": 32, "y": 8, "layer": "F.Cu",
        "pads": [
            ("1", "smd", "roundrect", -1.0, -0.95, 0.6, 0.6, 0.0, "+5V", ["F.Cu", "F.Paste", "F.Mask"]),
            ("2", "smd", "roundrect", -1.0, 0.95, 0.6, 0.6, 0.0, "GND", ["F.Cu", "F.Paste", "F.Mask"]),
            ("3", "smd", "roundrect", 1.0, 0.0, 0.6, 0.6, 0.0, "+3V3", ["F.Cu", "F.Paste", "F.Mask"]),
        ],
        "models": [("3d/U1.step", (0, 0, 0), (1, 1, 1), (0, 0, 0))],
    },
]

# tracks: (net, width, layer, [(x,y), ...])
TRACKS = [
    # +5V on F.Cu (0.4 mm, net class Power): top trunk + left branch + drop to R6
    ("+5V", 0.4, "F.Cu", [(4, 8.73), (4, 5.5)]),
    ("+5V", 0.4, "F.Cu", [(4, 5.5), (30, 5.5)]),
    ("+5V", 0.4, "F.Cu", [(30, 5.5), (31, 7.05)]),
    ("+5V", 0.4, "F.Cu", [(11.2, 5.5), (11.2, 8)]),
    ("+5V", 0.4, "F.Cu", [(11.2, 8), (11.2, 16)]),
    ("+5V", 0.4, "F.Cu", [(11.2, 16), (11.2, 24)]),
    ("+5V", 0.4, "F.Cu", [(25.5, 5.5), (25.5, 24)]),
    ("+5V", 0.4, "F.Cu", [(25.5, 24), (27.2, 24)]),
    ("LED_A", 0.1, "F.Cu", [(12.8, 8), (19.2, 8)]),          # narrow track, Tier A repair
    ("FILT", 0.25, "F.Cu", [(12.8, 16), (19.2, 16)]),
    ("FILT", 0.25, "F.Cu", [(14, 16), (14, 8.35)]),           # dangling + clearance violation
    ("DIV_OUT", 0.25, "F.Cu", [(12.8, 24), (21.2, 24)]),
    ("+3V3", 0.25, "F.Cu", [(27.2, 10), (27.2, 11.5)]),
    ("+3V3", 0.25, "F.Cu", [(27.2, 11.5), (33, 11.5)]),
    ("+3V3", 0.25, "F.Cu", [(33, 11.5), (33, 8)]),
    # GND: short F.Cu stubs from SMD pads to stitching vias
    ("GND", 0.25, "F.Cu", [(20.8, 8), (20.8, 6.5)]),
    ("GND", 0.25, "F.Cu", [(28.8, 10), (30.5, 10.3)]),
    ("GND", 0.25, "F.Cu", [(31, 8.95), (32.0, 7.3)]),
    ("GND", 0.25, "F.Cu", [(22.8, 24), (24.5, 25.5)]),
    # GND on B.Cu: routes between vias and through-hole pads
    ("GND", 0.25, "B.Cu", [(4, 11.27), (7, 11.27)]),
    ("GND", 0.25, "B.Cu", [(7, 11.27), (7, 27)]),
    ("GND", 0.25, "B.Cu", [(7, 27), (10, 27)]),
    ("GND", 0.25, "B.Cu", [(10, 27), (24.5, 27)]),
    ("GND", 0.25, "B.Cu", [(24.5, 27), (24.5, 25.5)]),
    ("GND", 0.25, "B.Cu", [(24.5, 27), (36, 27)]),
    ("GND", 0.25, "B.Cu", [(36, 27), (36, 9.27)]),
    ("GND", 0.25, "B.Cu", [(7, 11.27), (7, 3.5)]),
    ("GND", 0.25, "B.Cu", [(7, 3.5), (32.0, 3.5)]),
    ("GND", 0.25, "B.Cu", [(32.0, 3.5), (32.0, 7.3)]),
    ("GND", 0.25, "B.Cu", [(20.8, 3.5), (20.8, 6.5)]),
    ("GND", 0.25, "B.Cu", [(30.5, 3.5), (30.5, 10.3)]),
    ("GND", 0.25, "F.Cu", [(26, 25), (27, 26)]),              # orphan fragment
]

VIAS = [
    ("GND", 20.8, 6.5, 0.6, 0.3),
    ("GND", 30.5, 10.3, 0.6, 0.3),
    ("GND", 32.0, 7.3, 0.6, 0.3),
    ("GND", 24.5, 25.5, 0.6, 0.3),
    ("GND", 10, 27, 0.5, 0.4),   # small annular ring (intentional)
]

ZONE_RECT = (24, 4, 39, 13)


def pad_abs(fp, pad):
    return fp["x"] + pad[3], fp["y"] + pad[4]


def build_pcb() -> str:
    out = ['(kicad_pcb (version 20240108) (generator "pcbnew") (generator_version "8.0")']
    out.append('  (general (thickness 1.6) (legacy_teardrops no))')
    out.append('  (paper "A4")')
    out.append('  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user) (37 "F.SilkS" user) (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (35 "F.Paste" user) (34 "B.Paste" user) (46 "F.CrtYd" user) (47 "B.CrtYd" user))')
    out.append('  (setup (pad_to_mask_clearance 0))')
    out.append('  (net 0 "")')  # real KiCad requires the unconnected net 0
    for name, nid in NETS.items():
        if nid == 0:
            continue
        out.append(f'  (net {nid} "{name}")')
    for fp in FOOTPRINTS:
        out.append(f'  (footprint "{fp["fp"]}" (layer "{fp["layer"]}") (at {n(fp["x"])} {n(fp["y"])}) (uuid "{uid()}")')
        out.append(f'    (property "Reference" "{fp["ref"]}" (at 0 -2 0) (layer "F.SilkS") (uuid "{uid()}") (effects (font (size 1 1) (thickness 0.15))))')
        out.append(f'    (property "Value" "{fp["value"]}" (at 0 2 0) (layer "F.Fab") (uuid "{uid()}") (effects (font (size 1 1) (thickness 0.15))))')
        out.append('    (attr smd)' if fp["fp"].startswith(("Resistor", "Capacitor", "LED", "Package")) else '    (attr through_hole)')
        for (num, ptype, shape, rx, ry, w, h, drill, net, layers) in fp["pads"]:
            lay = " ".join(f'"{l}"' for l in layers)
            drill_tok = f" (drill {n(drill)})" if drill > 0 else ""
            net_tok = f' (net {NETS[net]} "{net}")' if net else ""
            out.append(f'    (pad "{num}" {ptype} {shape} (at {n(rx)} {n(ry)}) (size {n(w)} {n(h)}){drill_tok} (layers {lay}){net_tok} (uuid "{uid()}"))')
        out.append(f'    (fp_rect (start -1.6 -1.1) (end 1.6 1.1) (stroke (width 0.05) (type default)) (fill none) (layer "F.CrtYd") (uuid "{uid()}"))')
        for (mpath, off, sc, rot) in fp["models"]:
            out.append(f'    (model "{mpath}" (offset (xyz {off[0]} {off[1]} {off[2]})) (scale (xyz {sc[0]} {sc[1]} {sc[2]})) (rotate (xyz {rot[0]} {rot[1]} {rot[2]})))')
        out.append('  )')
    for net, width, layer, pts in TRACKS:
        a, b = pts[0], pts[1]
        out.append(f'  (segment (start {n(a[0])} {n(a[1])}) (end {n(b[0])} {n(b[1])}) (width {n(width)}) (layer "{layer}") (net {NETS[net]}) (uuid "{uid()}"))')
    for net, x, y, size, drill in VIAS:
        out.append(f'  (via (at {n(x)} {n(y)}) (size {n(size)}) (drill {n(drill)}) (layers "F.Cu" "B.Cu") (net {NETS[net]}) (uuid "{uid()}"))')
    x0, y0, x1, y1 = ZONE_RECT
    out.append(f'  (zone (net {NETS["GND"]}) (net_name "GND") (layer "B.Cu") (uuid "{uid()}") (hatch edge 0.5) (connect_pads (clearance 0.5)) (min_thickness 0.25) (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5))')
    out.append(f'    (polygon (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})))')
    out.append(f'    (filled_polygon (layer "B.Cu") (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})))')
    out.append('  )')
    out.append('  (gr_rect (start 0 0) (end 40 30) (stroke (width 0.1) (type default)) (fill none) (layer "Edge.Cuts") (uuid "' + uid() + '"))')
    out.append('  (gr_text "DemoBoard" (at 20 29 0) (layer "F.SilkS") (uuid "' + uid() + '") (effects (font (size 1 1) (thickness 0.15))))')
    out.append(')')
    return "\n".join(out) + "\n"


def build_project_settings() -> str:
    data = {
        "board": {"design_settings": {"rules": {"min_clearance": 0.2, "min_track_width": 0.25}}},
        "meta": {"filename": "DemoBoard.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3,
                 "diff_pair_width": 0.2, "diff_pair_gap": 0.25},
                {"name": "Power", "clearance": 0.25, "track_width": 0.4, "via_diameter": 0.8, "via_drill": 0.4,
                 "diff_pair_width": 0.2, "diff_pair_gap": 0.25},
            ],
            "netclass_assignments": {},
            "netclass_patterns": [{"netclass": "Power", "pattern": "+5V"}],
        },
    }
    import json
    return json.dumps(data, indent=2)


# ------------------------------------------------------------------ Gerbers / drill / assembly

def gerber_header() -> str:
    return "G04 Generated by PCB Sentinel sample*\n%FSLAX46Y46*%\n%MOMM*%\n"


def mm(v: float) -> int:
    return int(round(v * 1e6))


def gp(x: float, y: float) -> str:
    return f"X{mm(x)}Y{mm(y)}"


def build_gerber(layer: str) -> str:
    out = [gerber_header()]
    out.append(f"%TF.FileFunction,{_file_function(layer)}*%")
    out.append("%LPD*%")
    # apertures: D10 0.25, D11 0.1, D12 0.5, D13 0.8x0.9 rect, D14 1.6 circle, D15 0.1 line
    out.append("%ADD10C,0.25*%")
    out.append("%ADD11C,0.1*%")
    out.append("%ADD12C,0.5*%")
    out.append("%ADD13R,0.8X0.9*%")
    out.append("%ADD14C,1.6*%")
    out.append("%ADD15C,0.1*%")
    out.append("%ADD16C,0.6*%")
    out.append("%ADD17C,0.4*%")
    out.append("G01*")
    if layer == "F.Cu":
        for net, width, tl, pts in TRACKS:
            if tl != "F.Cu":
                continue
            d = {0.25: "D10", 0.1: "D11", 0.4: "D17"}.get(round(width, 3), "D10")
            out.append(f"{d}*")
            out.append(f"{gp(*pts[0])}D02*")
            out.append(f"{gp(*pts[1])}D01*")
        for fp in FOOTPRINTS:
            for pad in fp["pads"]:
                x, y = pad_abs(fp, pad)
                if pad[1] == "smd":
                    out.append("D13*")
                else:
                    out.append("D14*")
                out.append(f"{gp(x, y)}D03*")
        for net, x, y, size, drill in VIAS:
            out.append("D16*" if abs(size - 0.6) < 1e-6 else "D12*")
            out.append(f"{gp(x, y)}D03*")
    elif layer == "B.Cu":
        for net, width, tl, pts in TRACKS:
            if tl != "B.Cu":
                continue
            out.append("D10*")
            out.append(f"{gp(*pts[0])}D02*")
            out.append(f"{gp(*pts[1])}D01*")
        for net, x, y, size, drill in VIAS:
            out.append("D16*" if abs(size - 0.6) < 1e-6 else "D12*")
            out.append(f"{gp(x, y)}D03*")
        for fp in FOOTPRINTS:
            for pad in fp["pads"]:
                if pad[1] == "thru_hole":
                    x, y = pad_abs(fp, pad)
                    out.append("D14*")
                    out.append(f"{gp(x, y)}D03*")
        x0, y0, x1, y1 = ZONE_RECT
        out.append("G36*")
        out.append(f"{gp(x0, y0)}D02*")
        out.append(f"{gp(x1, y0)}D01*")
        out.append(f"{gp(x1, y1)}D01*")
        out.append(f"{gp(x0, y1)}D01*")
        out.append(f"{gp(x0, y0)}D01*")
        out.append("G37*")
    elif layer in ("F.Mask", "B.Mask"):
        for fp in FOOTPRINTS:
            for pad in fp["pads"]:
                if layer == "F.Mask" and "F.Mask" not in pad[9] and "*.Mask" not in pad[9]:
                    continue
                if layer == "B.Mask" and "B.Mask" not in pad[9] and "*.Mask" not in pad[9]:
                    continue
                x, y = pad_abs(fp, pad)
                out.append("D13*" if pad[1] == "smd" else "D14*")
                out.append(f"{gp(x, y)}D03*")
    elif layer == "F.Paste":
        for fp in FOOTPRINTS:
            for pad in fp["pads"]:
                if pad[1] == "smd":
                    x, y = pad_abs(fp, pad)
                    out.append("D13*")
                    out.append(f"{gp(x, y)}D03*")
    elif layer in ("F.Silkscreen", "B.Silkscreen"):
        for fp in FOOTPRINTS:
            if fp["layer"] != ("F.Cu" if layer == "F.Silkscreen" else "B.Cu"):
                continue
            out.append("D15*")
            out.append(f"{gp(fp['x'] - 1.5, fp['y'] - 1.0)}D02*")
            out.append(f"{gp(fp['x'] + 1.5, fp['y'] - 1.0)}D01*")
    elif layer == "Edge.Cuts":
        # stale outline: 0.8 mm wider than the native PCB on the right side
        out.append("D15*")
        for (x, y) in [(0, 0), (40.8, 0), (40.8, 30), (0, 30), (0, 0)]:
            pass
        out.append(f"{gp(0, 0)}D02*")
        out.append(f"{gp(40.8, 0)}D01*")
        out.append(f"{gp(40.8, 30)}D01*")
        out.append(f"{gp(0, 30)}D01*")
        out.append(f"{gp(0, 0)}D01*")
    out.append("M02*")
    return "\n".join(out) + "\n"


def _file_function(layer: str) -> str:
    m = {
        "F.Cu": "Copper,L1,Top", "B.Cu": "Copper,L2,Bot", "F.Mask": "Soldermask,Top", "B.Mask": "Soldermask,Bot",
        "F.Silkscreen": "Legend,Top", "B.Silkscreen": "Legend,Bot", "F.Paste": "Paste,Top",
        "Edge.Cuts": "Profile,NP",
    }
    return m.get(layer, "Other")


def build_drill(plating: str) -> str:
    holes = []
    if plating == "PTH":
        for fp in FOOTPRINTS:
            for pad in fp["pads"]:
                if pad[1] == "thru_hole":
                    x, y = pad_abs(fp, pad)
                    holes.append((x, y, pad[7]))
        for net, x, y, size, drill in VIAS:
            holes.append((x, y, drill))
    else:
        holes = []
    tools: dict[float, int] = {}
    for (_, _, d) in holes:
        if d not in tools:
            tools[d] = len(tools) + 1
    out = ["M48", ";FILE_FORMAT=3:3", "FMAT,2", "METRIC,TZ"]
    for d, tid in tools.items():
        out.append(f"T{tid}C{n(d)}")
    out += ["%", "G90", "G05"]
    for d, tid in tools.items():
        out.append(f"T{tid}")
        for (x, y, hd) in holes:
            if hd == d:
                out.append(f"X{int(round(x * 1000)):06d}Y{int(round(y * 1000)):06d}")
    out += ["T0", "M30"]
    return "\n".join(out) + "\n"


def build_step() -> str:
    pts = []
    for x in (-0.8, 0.8):
        for y in (-0.4, 0.4):
            for z in (0.0, 0.45):
                pts.append(x, )
    lines = ["ISO-10303-21;", "HEADER;", "FILE_DESCRIPTION(('R0603 3D model'),'2;1');",
             "FILE_NAME('R0603.step','2026-12-18T00:00:00',('PCB Sentinel'),('Demo'),'','','');",
             "FILE_SCHEMA(('CONFIG_CONTROL_DESIGN'));", "ENDSEC;", "DATA;"]
    idx = 1
    for x in (-0.8, 0.8):
        for y in (-0.4, 0.4):
            for z in (0.0, 0.45):
                lines.append(f"#{idx}=CARTESIAN_POINT('',({x},{y},{z}));")
                idx += 1
    lines += ["ENDSEC;", "END-ISO-10303-21;"]
    return "\n".join(lines) + "\n"


def main() -> Path:
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "3d").mkdir(exist_ok=True)
    (ROOT / "DemoBoard.kicad_pro").write_text(build_project_settings(), encoding="utf-8")
    (ROOT / "DemoBoard.kicad_sch").write_text(build_schematic(), encoding="utf-8")
    (ROOT / "DemoBoard.kicad_pcb").write_text(build_pcb(), encoding="utf-8")
    (ROOT / "3d" / "R0603.step").write_text(build_step(), encoding="utf-8")
    gerber_dir = ROOT / "gerbers"
    gerber_dir.mkdir(exist_ok=True)
    layer_files = {
        "F.Cu": "DemoBoard-F_Cu.gbr", "B.Cu": "DemoBoard-B_Cu.gbr", "F.Mask": "DemoBoard-F_Mask.gbr",
        "B.Mask": "DemoBoard-B_Mask.gbr", "F.Silkscreen": "DemoBoard-F_Silkscreen.gbr",
        "B.Silkscreen": "DemoBoard-B_Silkscreen.gbr", "F.Paste": "DemoBoard-F_Paste.gbr",
        "Edge.Cuts": "DemoBoard-Edge_Cuts.gbr",
    }
    for layer, fn in layer_files.items():
        (gerber_dir / fn).write_text(build_gerber(layer), encoding="utf-8")
    (gerber_dir / "DemoBoard-PTH.drl").write_text(build_drill("PTH"), encoding="utf-8")
    (gerber_dir / "DemoBoard-NPTH.drl").write_text(build_drill("NPTH"), encoding="utf-8")
    (ROOT / "bom.csv").write_text(
        "Reference,Value,Footprint,Manufacturer Part Number,Quantity\n"
        '"R1",10k,Resistor_SMD:R_0603,RC0603FR-0710KL,2\n'
        '"R2",1k,Resistor_SMD:R_0603,RC0603FR-071KL,1\n'
        '"R3",10k,Resistor_SMD:R_0603,,1\n'
        '"R4",4.7k,Resistor_SMD:R_0603,RC0603FR-074K7L,1\n'
        '"R6",100k,Resistor_SMD:R_0603,RC0603FR-07100KL,1\n'
        '"C1",100nF,Capacitor_SMD:C_0603,,1\n'
        '"C2",100nF,Capacitor_SMD:C_0603,CL10B104KB8NNNC,1\n'
        '"D1",LED,LED_SMD:LED_0603,LTST-C190KGKT,1\n'
        '"J1",Conn_01x02,Connector:Conn_01x02,,1\n'
        '"J2",Conn_01x02,Connector:Conn_01x02,PH2.0-2P,1\n'
        '"R99",1k,Resistor_SMD:R_0603,RC0603FR-071KL,1\n',
        encoding="utf-8",
    )
    (ROOT / "placement.csv").write_text(
        "Ref,Val,Package,PosX,PosY,Rot,Side\n"
        "R1,10k,R_0603,12,-8,0,Top\n"
        "R2,1k,R_0603,12,-16,0,Top\n"
        "R3,10k,R_0603,12,-24,0,Top\n"
        "R4,4.7k,R_0603,22,-24.3,0,Top\n"
        "C1,100nF,C_0603,20,-16,5,Top\n"
        "C2,100nF,C_0603,28,-10,0,Top\n"
        "D1,LED,LED_0603,20,-8,0,Top\n"
        "U1,REG3,SOT-23,32,-8,0,Top\n"
        "J1,Conn_01x02,Conn_01x02,4,-10,0,Top\n"
        "J2,Conn_01x02,Conn_01x02,36,-8,0,Top\n",
        encoding="utf-8",
    )
    (ROOT / "README.md").write_text(
        "# DemoBoard\n\nSample KiCad project for PCB Sentinel. It contains intentional defects for demonstration.\n",
        encoding="utf-8",
    )
    (ROOT / "schematic-preview.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80"><rect width="200" height="80" fill="#111"/>'
        '<text x="10" y="40" fill="#eee" font-size="14">DemoBoard schematic preview</text></svg>\n',
        encoding="utf-8",
    )
    zip_path = ROOT.parent / "DemoBoard.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(ROOT.rglob("*")):
            if p.is_file():
                zf.write(p, "DemoBoard/" + p.relative_to(ROOT).as_posix())
    print(f"Wrote {ROOT} and {zip_path}")
    return zip_path


if __name__ == "__main__":
    main()
