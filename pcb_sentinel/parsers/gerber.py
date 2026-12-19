"""RS-274X Gerber parser (apertures, draws, flashes, regions, polarity, extents)."""
from __future__ import annotations

import re
from pathlib import Path

from ..ir import GerberFeature, GerberLayer

_COORD_RE = re.compile(r"(?:X([+-]?\d+))?(?:Y([+-]?\d+))?(?:I([+-]?\d+))?(?:J([+-]?\d+))?(?:D0?([123]))?$")


def _fmt_val(s: str, int_digits: int, dec_digits: int, zero_mode: str) -> float:
    neg = s.startswith("-")
    digits = s.lstrip("+-")
    try:
        n = int(digits)
    except ValueError:
        return 0.0
    if zero_mode == "T":
        total = int_digits + dec_digits
        val = n * (10 ** max(0, total - len(digits))) / (10 ** dec_digits)
    else:
        val = n / (10 ** dec_digits)
    return -val if neg else val


def _split_commands(text: str):
    """Yield (extended: bool, command: str)."""
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in "\r\n \t":
            i += 1
            continue
        if c == "%":
            j = text.find("%", i + 1)
            if j < 0:
                yield True, text[i + 1:]
                break
            for part in text[i + 1:j].split("*"):
                part = part.strip()
                if part:
                    yield True, part
            i = j + 1
        else:
            j = text.find("*", i)
            if j < 0:
                cmd = text[i:].strip()
                if cmd:
                    yield False, cmd
                break
            cmd = text[i:j].strip()
            if cmd:
                yield False, cmd
            i = j + 1


def parse_gerber(path: Path, layer: str = "", ambiguous: bool = False) -> GerberLayer:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    gl = GerberLayer(file=path.name, layer=layer, ambiguous=ambiguous, line_count=text.count("\n") + 1)

    fs_x = (4, 6)
    fs_y = (4, 6)
    zero_mode = "L"
    factor = 1.0  # to mm
    cur_x = 0.0
    cur_y = 0.0
    cur_ap = None
    polarity = "D"
    in_region = False
    region_pts: list[tuple[float, float]] = []
    macros: dict[str, list[str]] = {}
    seen_arc = False
    seen_macro_flash = False

    def upd(x: float, y: float, ap=None):
        r = 0.0
        if ap:
            shape, p = ap
            if shape == "C":
                r = (p[0] if p else 0.0) / 2.0
            elif shape in ("R", "O"):
                r = max(p[0] if p else 0.0, p[1] if len(p) > 1 else 0.0) / 2.0
            elif shape == "P":
                r = (p[0] if p else 0.0) / 2.0
            else:
                r = 0.5
        if gl.extents is None:
            gl.extents = (x - r, y - r, x + r, y + r)
        else:
            x0, y0, x1, y1 = gl.extents
            gl.extents = (min(x0, x - r), min(y0, y - r), max(x1, x + r), max(y1, y + r))

    for ext, cmd in _split_commands(text):
        if cmd.startswith("G04"):
            continue
        if ext:
            if cmd.startswith("FS"):
                m = re.match(r"FS([LT])([AI])X(\d)(\d)Y(\d)(\d)", cmd)
                if m:
                    zero_mode = m.group(1)
                    m.group(2)
                    fs_x = (int(m.group(3)), int(m.group(4)))
                    fs_y = (int(m.group(5)), int(m.group(6)))
            elif cmd.startswith("MO"):
                if cmd[2:4].upper() == "IN":
                    gl.units = "in"
                    factor = 25.4
                else:
                    gl.units = "mm"
                    factor = 1.0
            elif cmd.startswith("LP"):
                polarity = "C" if cmd[2:3].upper() == "C" else "D"
            elif cmd.startswith("TF.FileFunction"):
                gl.x2_function = cmd.split(",", 1)[1] if "," in cmd else ""
            elif cmd.startswith("ADD"):
                m = re.match(r"ADD(\d+)([A-Za-z_][A-Za-z0-9_.$]*)?(?:,(.*))?$", cmd)
                if m:
                    code = int(m.group(1))
                    name = m.group(2) or "C"
                    params_str = m.group(3) or ""
                    params: list[float] = []
                    if params_str:
                        for tok in params_str.split("X"):
                            try:
                                params.append(float(tok))
                            except ValueError:
                                params.append(0.0)
                    if name in ("C", "R", "O", "P"):
                        gl.apertures[code] = (name, params)
                    else:
                        # aperture macro: approximate size from parameters (mm)
                        macros.setdefault(name, [])
                        size = params[0] if params else 1.0
                        gl.apertures[code] = ("M", [size, name])
                        gl.warnings.append(f"Aperture macro '{name}' on D{code} is approximated by its first parameter")
            elif cmd.startswith("AM"):
                parts = cmd.split("*", 1)
                macros[parts[0][2:]] = [parts[1]] if len(parts) > 1 else []
            elif cmd.startswith("IN"):
                pass
            continue
        # normal commands
        if cmd in ("M02", "M00", "M01"):
            continue
        if "G36" in cmd:
            in_region = True
            region_pts = []
        if "G37" in cmd:
            in_region = False
            if len(region_pts) >= 3:
                gl.features.append(GerberFeature(kind="region", pts=region_pts[:], polarity=polarity))
                for px, py in region_pts:
                    upd(px, py, None)
            region_pts = []
            continue
        if "G02" in cmd or "G03" in cmd:
            if not seen_arc:
                seen_arc = True
                gl.warnings.append("G02/G03 arc interpolation approximated by chord endpoints")
        # aperture select
        m = re.match(r"(?:G54)?D(\d+)$", cmd)
        if m and not cmd.startswith("G0") and int(m.group(1)) >= 10:
            code = int(m.group(1))
            cur_ap = (code, gl.apertures.get(code))
            if code not in gl.apertures:
                gl.warnings.append(f"Undefined aperture D{code} selected")
            continue
        if cmd.startswith("G01") and "X" not in cmd and "Y" not in cmd:
            continue
        if cmd.startswith("G75") or cmd.startswith("G74") or cmd.startswith("G70") or cmd.startswith("G71"):
            if cmd.startswith("G70"):
                gl.units, factor = "in", 25.4
            elif cmd.startswith("G71"):
                gl.units, factor = "mm", 1.0
            continue
        m = _COORD_RE.match(cmd)
        if not m or not any(m.group(i) for i in (1, 2, 5)):
            continue
        nx = _fmt_val(m.group(1), fs_x[0], fs_x[1], zero_mode) * factor if m.group(1) else cur_x
        ny = _fmt_val(m.group(2), fs_y[0], fs_y[1], zero_mode) * factor if m.group(2) else cur_y
        dcode = m.group(5)
        if in_region:
            if dcode in ("1", "2"):
                if not region_pts:
                    region_pts.append((cur_x, cur_y))
                region_pts.append((nx, ny))
                cur_x, cur_y = nx, ny
                continue
        if dcode == "2":
            cur_x, cur_y = nx, ny
            continue
        apinfo = cur_ap[1] if cur_ap else None
        apinfo[1] if apinfo else []
        if dcode == "1":
            if apinfo is None:
                gl.warnings.append("Draw command without selected aperture")
                cur_x, cur_y = nx, ny
                continue
            shape, params = apinfo
            if shape == "C":
                width = params[0] if params else 0.0
            elif shape in ("R", "O"):
                width = min(params[0] if params else 0.0, params[1] if len(params) > 1 else (params[0] if params else 0.0))
            elif shape == "P":
                width = params[0] if params else 0.0
            else:
                width = params[0] if params else 0.5
            gl.features.append(GerberFeature(
                kind="draw", pts=[(cur_x, cur_y), (nx, ny)], width=width, shape=shape,
                w=width, h=width, polarity=polarity,
            ))
            upd(cur_x, cur_y, ("C", [width]))
            upd(nx, ny, ("C", [width]))
            cur_x, cur_y = nx, ny
        elif dcode == "3":
            if apinfo is None:
                gl.warnings.append("Flash command without selected aperture")
                cur_x, cur_y = nx, ny
                continue
            shape, params = apinfo
            if shape == "C":
                w = h = params[0] if params else 0.0
            elif shape in ("R", "O"):
                w = params[0] if params else 0.0
                h = params[1] if len(params) > 1 else w
            elif shape == "P":
                w = h = params[0] if params else 0.0
            else:
                if not seen_macro_flash:
                    seen_macro_flash = True
                w = h = params[0] if params else 1.0
                gl.warnings.append("Macro aperture flash approximated by bounding box")
            gl.features.append(GerberFeature(
                kind="flash", pts=[(nx, ny)], shape=shape, w=w, h=h, polarity=polarity,
            ))
            upd(nx, ny, ("C", [max(w, h)]))
            cur_x, cur_y = nx, ny
    # close open region
    if in_region and len(region_pts) >= 3:
        gl.features.append(GerberFeature(kind="region", pts=region_pts[:], polarity=polarity))
    return gl
