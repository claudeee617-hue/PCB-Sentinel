"""3D model reference resolution and bounding boxes (STEP / WRL)."""
from __future__ import annotations

import math
import os
import re
from pathlib import Path

from ..ir import Board, Footprint, ModelRef

_STEP_PT = re.compile(r"CARTESIAN_POINT\s*\(\s*''\s*,\s*\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)\s*\)")
_WRL_PT = re.compile(r"point\s*\[\s*([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s*\]")


def _bbox_step(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    xs, ys, zs = [], [], []
    for m in _STEP_PT.finditer(text):
        try:
            xs.append(float(m.group(1)))
            ys.append(float(m.group(2)))
            zs.append(float(m.group(3)))
        except ValueError:
            continue
    if not xs:
        return None, "no CARTESIAN_POINT coordinates found"
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)), ""


def _bbox_wrl(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    xs, ys, zs = [], [], []
    for m in _WRL_PT.finditer(text):
        try:
            xs.append(float(m.group(1)) * 2.54)  # KiCad WRL convention: 0.1 inch units
            ys.append(float(m.group(2)) * 2.54)
            zs.append(float(m.group(3)) * 2.54)
        except ValueError:
            continue
    if not xs:
        return None, "no VRML point coordinates found"
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)), ""


def _resolve_path(raw_path: str, source_dir: Path, all_files: dict[str, str]) -> tuple[str, str]:
    """Find model inside project source tree. Returns (resolved rel path or '', error)."""
    p = raw_path.replace("\\", "/")
    low_files = {k.lower(): k for k in all_files}
    candidates: list[str] = []
    # env-var prefixes like ${KICAD8_3DMODEL_DIR}/Package_SO.3dshapes/SOIC-8.step
    m = re.match(r"^\$\{[^}]+\}/(.*)$", p)
    if m:
        candidates.append(m.group(1))
    candidates.append(p)
    base = os.path.basename(p)
    for c in candidates:
        c = c.lstrip("./")
        if c.lower() in low_files:
            rel = low_files[c.lower()]
            return rel, ""
        # suffix match: project may contain .pretty/xxx.pretty/../xxx.3dshapes/base
        for low, rel in low_files.items():
            if low.endswith("/" + c.lower()) or low == c.lower():
                return rel, ""
        for low, rel in low_files.items():
            if os.path.basename(low) == base.lower() and (".3dshapes/" in "/" + low or "/models/" in "/" + low or "/3d/" in "/" + low or low.startswith("models/")):
                return rel, ""
    return "", "Model file not found in project"


def resolve_models(board: Board, source_dir: Path, manifest: list[dict]) -> None:
    all_files = {m["path"]: m["path"] for m in manifest}
    for fp in board.footprints:
        for mref in fp.models:
            rel, err = _resolve_path(mref.path, source_dir, all_files)
            if err:
                mref.resolved = ""
                mref.exists = False
                mref.error = err
                continue
            abs_path = source_dir / rel
            mref.resolved = rel
            mref.exists = abs_path.exists()
            if not mref.exists:
                mref.error = "Resolved path missing on disk"
                continue
            low = rel.lower()
            if low.endswith((".step", ".stp")):
                bb, berr = _bbox_step(abs_path)
            elif low.endswith(".wrl"):
                bb, berr = _bbox_wrl(abs_path)
            else:
                bb, berr = None, "Unsupported 3D model format"
            if bb is None:
                mref.error = berr
            else:
                mref.bbox_min = (bb[0], bb[1], bb[2])
                mref.bbox_max = (bb[3], bb[4], bb[5])


def _rot_xyz(x: float, y: float, z: float, rx: float, ry: float, rz: float):
    # KiCad model rotate values are degrees; apply X, then Y, then Z
    ax, ay, az = math.radians(rx), math.radians(ry), math.radians(rz)
    y, z = y * math.cos(ax) - z * math.sin(ax), y * math.sin(ax) + z * math.cos(ax)
    x, z = x * math.cos(ay) + z * math.sin(ay), -x * math.sin(ay) + z * math.cos(ay)
    x, y = x * math.cos(az) - y * math.sin(az), x * math.sin(az) + y * math.cos(az)
    return x, y, z


def model_world_bbox(fp: Footprint, m: ModelRef):
    if not m.exists or not m.bbox_min or not m.bbox_max:
        return None
    pts = []
    for x in (m.bbox_min[0], m.bbox_max[0]):
        for y in (m.bbox_min[1], m.bbox_max[1]):
            for z in (m.bbox_min[2], m.bbox_max[2]):
                sx = x * m.scale[0] + m.offset[0]
                sy = y * m.scale[1] + m.offset[1]
                sz = z * m.scale[2] + m.offset[2]
                rx, ry, rz = _rot_xyz(sx, sy, sz, m.rotate[0], m.rotate[1], m.rotate[2])
                # footprint placement transform about Z
                th = math.radians(fp.rot)
                bx = rx * math.cos(th) + ry * math.sin(th)
                by = -rx * math.sin(th) + ry * math.cos(th)
                pts.append((fp.x + bx, fp.y + by, rz))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
