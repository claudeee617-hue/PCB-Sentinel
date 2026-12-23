"""BOM and pick-and-place CSV parsers."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ..ir import BomLine, PlacementRow


def _read_csv(path: Path) -> list[list[str]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    sample = text[:4096]
    delim = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        delim = dialect.delimiter
    except Exception:
        if ";" in sample.splitlines()[0] if sample.splitlines() else False:
            delim = ";"
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    return [r for r in rows if any(c.strip() for c in r)]


def _find_col(header: list[str], candidates: list[str]) -> int | None:
    # Exact names first, in the caller's priority order: a BOM may have both
    # "Package" (a description) and "Footprint" (a library id) columns.
    for c in candidates:
        for i, h in enumerate(header):
            hl = h.strip().lower().replace("_", " ").replace("-", " ")
            if hl == c:
                return i
    for i, h in enumerate(header):
        hl = h.strip().lower().replace("_", " ").replace("-", " ")
        for c in candidates:
            if c in hl:
                return i
    return None


def _split_refs(s: str) -> list[str]:
    return [t for t in re.split(r"[,;\s]+", s.strip()) if t]


def parse_bom_csv(path: Path) -> list[BomLine]:
    rows = _read_csv(path)
    if not rows:
        return []
    hdr = rows[0]
    ci_ref = _find_col(hdr, ["reference", "references", "designator", "designators", "refdes", "refs", "ref", "part"])
    ci_val = _find_col(hdr, ["value", "comment", "val"])
    ci_fp = _find_col(hdr, ["footprint", "package"])
    ci_mpn = _find_col(hdr, ["mpn", "manufacturer part number", "manufacturer part", "part number", "lcsc part", "lcsc"])
    ci_qty = _find_col(hdr, ["qty", "quantity", "count"])
    if ci_ref is None:
        return []
    out: list[BomLine] = []
    for idx, r in enumerate(rows[1:], start=2):
        def cell(ci):
            return r[ci].strip() if ci is not None and ci < len(r) else ""
        refs = _split_refs(cell(ci_ref))
        if not refs:
            continue
        try:
            qty = float(cell(ci_qty)) if cell(ci_qty) else float(len(refs))
        except ValueError:
            qty = float(len(refs))
        raw = {hdr[i].strip(): (r[i].strip() if i < len(r) else "") for i in range(len(hdr))}
        out.append(BomLine(refs=refs, value=cell(ci_val), footprint=cell(ci_fp), mpn=cell(ci_mpn),
                           qty=qty, raw=raw, line=idx))
    return out


def _num(s: str) -> float:
    s = s.strip().lower().replace("mm", "").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0


def parse_placement_csv(path: Path) -> list[PlacementRow]:
    rows = _read_csv(path)
    if not rows:
        return []
    hdr = rows[0]
    ci_ref = _find_col(hdr, ["ref", "reference", "designator", "refdes"])
    ci_x = _find_col(hdr, ["posx", "pos x", "mid x", "center x", "locationx", "x"])
    ci_y = _find_col(hdr, ["posy", "pos y", "mid y", "center y", "locationy", "y"])
    ci_rot = _find_col(hdr, ["rot", "rotation", "angle", "orientation"])
    ci_side = _find_col(hdr, ["side", "layer", "layer side", "tb"])
    if ci_ref is None or ci_x is None or ci_y is None:
        return []
    out: list[PlacementRow] = []
    for idx, r in enumerate(rows[1:], start=2):
        def cell(ci):
            return r[ci].strip() if ci is not None and ci < len(r) else ""
        ref = cell(ci_ref)
        if not ref:
            continue
        side_raw = cell(ci_side).lower()
        if side_raw.startswith("b") or side_raw == "bottom":
            side = "B"
        else:
            side = "F"
        out.append(PlacementRow(
            ref=ref, x=_num(cell(ci_x)), y=_num(cell(ci_y)), rot=_num(cell(ci_rot)), side=side,
            line=idx, raw={hdr[i].strip(): (r[i].strip() if i < len(r) else "") for i in range(len(hdr))},
        ))
    return out
