"""Excellon drill file parser."""
from __future__ import annotations

import re
from pathlib import Path

from ..ir import DrillFile, DrillHit, DrillSlot


def _plating_from_text(name: str, text: str) -> tuple[str, str]:
    """Return (plating, source). 'ambiguous' when no reliable hint exists."""
    low = name.lower()
    if "npth" in low or "non-plated" in low or "nonplated" in low or "non_plated" in low:
        return "NPTH", "filename"
    if "pth" in low or "plated" in low:
        return "PTH", "filename"
    head = "\n".join(text.splitlines()[:40]).upper()
    if "MIXEDPLATING" in head.replace(" ", ""):
        # KiCad writes one mixed-plating file; each tool carries its own plating.
        return "mixed", "file_comment"
    if "NON_PLATED" in head or "NPTH" in head or "TYPE=NON_PLATED" in head:
        return "NPTH", "file_comment"
    # ;TYPE=PLATED must not match NON_PLATED
    for line in head.splitlines():
        if "PLATED" in line and "NON" not in line and "NPTH" not in line:
            return "PTH", "file_comment"
    return "ambiguous", ""


def parse_drill(path: Path, plating_hint: str = "") -> DrillFile:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    df = DrillFile(file=path.name)
    lines = text.splitlines()

    units = "mm"
    fmt = "3:3"
    zero = "TZ"  # trailing zeros kept (leading omitted)
    explicit_plating = plating_hint if plating_hint in ("PTH", "NPTH") else ""
    # header scan
    pending_plating = ""
    for line in lines[:80]:
        u = line.strip().upper()
        if "APERFUNCTION" in u:
            flat = u.replace("_", "").replace(" ", "")
            if "NONPLATED" in flat or "NPTH" in flat:
                pending_plating = "NPTH"
            elif "PLATED" in flat or "PTH" in flat:
                pending_plating = "PTH"
        m = re.match(r"^T(\d+)C([\d.]+)", u)
        if m and pending_plating:
            df.tool_plating[f"T{int(m.group(1)):02d}"] = pending_plating
        if u.startswith("METRIC"):
            units = "mm"
            if "TZ" in u:
                zero = "TZ"
            elif "LZ" in u:
                zero = "LZ"
        elif u.startswith("INCH"):
            units = "in"
            if "TZ" in u:
                zero = "TZ"
            elif "LZ" in u:
                zero = "LZ"
        elif u.startswith("FMAT"):
            pass
        elif "FILE_FORMAT" in u:
            m = re.search(r"FILE_FORMAT\s*=\s*(\d+)\s*:\s*(\d+)", u)
            if m:
                fmt = f"{m.group(1)}:{m.group(2)}"
    # plating
    p, src = _plating_from_text(path.name, text)
    if explicit_plating:
        df.plating, df.plating_source = explicit_plating, "manifest"
    elif p != "ambiguous":
        df.plating, df.plating_source = p, src
    else:
        df.plating, df.plating_source = "ambiguous", "none"
    int_digits, dec_digits = (int(x) for x in fmt.split(":"))

    def parse_coord(tok: str) -> float:
        tok = tok.strip()
        if not tok:
            return 0.0
        sign = -1.0 if tok.startswith("-") else 1.0
        digits = tok.lstrip("+-")
        if "." in digits:
            try:
                val = float(digits)
            except ValueError:
                val = 0.0
        else:
            try:
                n = int(digits)
            except ValueError:
                return 0.0
            if zero == "TZ":
                val = n / (10 ** dec_digits)
            else:  # LZ: leading zeros kept, trailing zeros omitted
                total = int_digits + dec_digits
                val = n * (10 ** max(0, total - len(digits))) / (10 ** dec_digits)
        if units == "in":
            val *= 25.4
        return sign * val

    df.units = units
    df.format = fmt

    def hit_plating(tool: str) -> str:
        plat = df.tool_plating.get(tool, "")
        if plat:
            return plat
        return "ambiguous" if df.plating == "mixed" else df.plating

    def add_hit(x: float, y: float, tool: str):
        dia = df.tools.get(tool, 0.0)
        df.hits.append(DrillHit(x=x, y=y, diameter=dia, tool=tool, plated=hit_plating(tool)))
        e = df.extents
        if e is None:
            df.extents = (x, y, x, y)
        else:
            df.extents = (min(e[0], x), min(e[1], y), max(e[2], x), max(e[3], y))

    header_done = False
    active_tool = ""
    tool_re = re.compile(r"^T(\d+)(?:C([\d.]+))?(F[\d]+|S[\d]+)?$")
    coord_re = re.compile(r"^X([+-]?[\d.]+)?Y([+-]?[\d.]+)?$")
    slot_re = re.compile(r"^X([+-]?[\d.]+)Y([+-]?[\d.]+)G85X([+-]?[\d.]+)Y([+-]?[\d.]+)$")
    cur_x = cur_y = 0.0
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        u = s.upper()
        if u == "M48":
            continue
        if not header_done:
            if u == "%" or u == "M95":
                header_done = True
                continue
            m = tool_re.match(u)
            if m and m.group(2):
                code = f"T{int(m.group(1)):02d}"
                try:
                    dia = float(m.group(2))
                    if units == "in":
                        dia *= 25.4
                    df.tools[code] = dia
                except ValueError:
                    df.errors.append(f"Bad tool definition: {s}")
            continue
        if u in ("%", "M95"):
            continue
        if u.startswith("M30") or u.startswith("M00"):
            break
        if u.startswith("G04") or u.startswith("G05") or u.startswith("M47"):
            continue
        if u in ("G90", "G91", "G93", "M71", "M72"):
            continue
        m = tool_re.match(u)
        if m:
            active_tool = f"T{int(m.group(1)):02d}"
            if m.group(2):
                try:
                    dia = float(m.group(2))
                    if units == "in":
                        dia *= 25.4
                    df.tools[active_tool] = dia
                except ValueError:
                    pass
            continue
        m = slot_re.match(u)
        if m:
            x1, y1 = parse_coord(m.group(1)), parse_coord(m.group(2))
            x2, y2 = parse_coord(m.group(3)), parse_coord(m.group(4))
            dia = df.tools.get(active_tool, 0.0)
            df.slots.append(DrillSlot(x1, y1, x2, y2, dia, active_tool, hit_plating(active_tool)))
            for x, y in ((x1, y1), (x2, y2)):
                e = df.extents
                df.extents = (x, y, x, y) if e is None else (min(e[0], x), min(e[1], y), max(e[2], x), max(e[3], y))
            continue
        m = coord_re.match(u)
        if m:
            x = parse_coord(m.group(1)) if m.group(1) else cur_x
            y = parse_coord(m.group(2)) if m.group(2) else cur_y
            cur_x, cur_y = x, y
            if not active_tool or active_tool == "T00":
                df.warnings.append("Coordinate without active tool")
                continue
            if active_tool not in df.tools:
                df.warnings.append(f"Tool {active_tool} used but not defined")
            add_hit(x, y, active_tool)
            continue
        # other G commands with coordinates are ignored
    if df.plating == "ambiguous":
        df.warnings.append("Plated/non-plated classification is ambiguous (no filename or header hint)")
    return df
