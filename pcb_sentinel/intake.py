"""Safe ZIP intake: validation, secure extraction, manifest and project discovery."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .models import new_id

DEFAULT_LIMITS = {
    "max_compressed_bytes": 100 * 1024 * 1024,
    "max_expanded_bytes": 300 * 1024 * 1024,
    "max_files": 3000,
    "max_file_bytes": 100 * 1024 * 1024,
    "max_depth": 16,
    "max_ratio": 150.0,          # expanded/compressed for files larger than ratio_min_bytes
    "ratio_min_bytes": 1 * 1024 * 1024,
}


class ArchiveRejected(Exception):
    def __init__(self, reason: str, details: list[str] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.details = details or []


@dataclass
class IntakeResult:
    ok: bool
    reason: str = ""
    details: list[str] = field(default_factory=list)
    source_dir: Path | None = None
    zip_sha256: str = ""
    zip_name: str = ""
    files: list[dict] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _norm(name: str) -> str:
    return name.replace("\\", "/")


def inspect_zip(zip_path: Path, limits: dict | None = None) -> tuple[bool, str, list[str]]:
    lim = dict(DEFAULT_LIMITS)
    if limits:
        lim.update(limits)
    details: list[str] = []
    if not zip_path.exists():
        return False, "Archive not found", details
    size = zip_path.stat().st_size
    if size > lim["max_compressed_bytes"]:
        return False, "Compressed size exceeds limit", [f"{size} > {lim['max_compressed_bytes']}"]
    if not zipfile.is_zipfile(zip_path):
        return False, "Malformed archive (not a ZIP)", details
    try:
        zf = zipfile.ZipFile(zip_path)
    except Exception as e:
        return False, "Malformed archive", [str(e)]
    with zf:
        infos = zf.infolist()
        if len(infos) > lim["max_files"]:
            return False, "File count exceeds limit", [f"{len(infos)} > {lim['max_files']}"]
        total_expanded = 0
        seen: dict[str, str] = {}
        for info in infos:
            raw = info.filename
            name = _norm(raw)
            if info.flag_bits & 0x1:
                details.append(f"Encrypted entry: {raw}")
                continue
            if not name or name.endswith("/") and info.file_size == 0:
                # directory entry; still validate path
                pass
            if name.startswith("/") or (len(name) > 1 and name[1] == ":") or name.startswith("//"):
                details.append(f"Absolute path: {raw}")
                continue
            parts = [p for p in name.split("/") if p != ""]
            if any(p == ".." for p in parts):
                details.append(f"Path traversal: {raw}")
                continue
            if any(p == "." for p in parts):
                details.append(f"Suspicious relative path: {raw}")
                continue
            if any("\x00" in p for p in parts):
                details.append(f"NUL byte in path: {raw!r}")
                continue
            if len(parts) > lim["max_depth"]:
                details.append(f"Path too deep: {raw}")
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            ftype = stat.S_IFMT(mode)
            if ftype == stat.S_IFLNK:
                details.append(f"Symlink entry: {raw}")
                continue
            if ftype not in (0, stat.S_IFREG, stat.S_IFDIR):
                details.append(f"Special file entry: {raw}")
                continue
            key = "/".join(parts).lower()
            if key in seen:
                details.append(f"Duplicate path collision: {raw} (also {seen[key]})")
                continue
            seen[key] = raw
            if info.file_size > lim["max_file_bytes"]:
                details.append(f"File too large: {raw} ({info.file_size})")
                continue
            if info.file_size > lim["ratio_min_bytes"] and info.compress_size > 0:
                ratio = info.file_size / info.compress_size
                if ratio > lim["max_ratio"]:
                    details.append(f"Suspicious compression ratio {ratio:.0f}:1: {raw}")
                    continue
            if info.compress_size == 0 and info.file_size > lim["ratio_min_bytes"]:
                details.append(f"Suspicious zero compressed size: {raw}")
                continue
            total_expanded += info.file_size
        if total_expanded > lim["max_expanded_bytes"]:
            details.append(f"Expanded size {total_expanded} exceeds limit {lim['max_expanded_bytes']}")
        if details:
            reason = details[0].split(":")[0]
            return False, reason, details
        # Verify CRCs before extraction
        try:
            bad = zf.testzip()
            if bad is not None:
                return False, "Malformed archive (CRC failure)", [f"CRC failure in {bad}"]
        except Exception as e:
            return False, "Malformed archive", [str(e)]
    return True, "", details


def extract_zip_safe(zip_path: Path, dest_root: Path, limits: dict | None = None) -> tuple[list[str], list[str]]:
    """Extract a validated ZIP entry by entry. Returns (extracted rel paths, rejected details)."""
    lim = dict(DEFAULT_LIMITS)
    if limits:
        lim.update(limits)
    ok, reason, details = inspect_zip(zip_path, lim)
    if not ok:
        raise ArchiveRejected(reason, details)
    extracted: list[str] = []
    rejected: list[str] = []
    dest_root.mkdir(parents=True, exist_ok=True)
    root_resolved = dest_root.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = _norm(info.filename)
            parts = [p for p in name.split("/") if p != ""]
            if not parts:
                continue
            target = (dest_root / Path(*parts)).resolve()
            if not str(target).startswith(str(root_resolved) + os.sep) and target != root_resolved:
                rejected.append(name)
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > lim["max_file_bytes"]:
                        break
                    dst.write(chunk)
            if written > lim["max_file_bytes"]:
                target.unlink(missing_ok=True)
                rejected.append(name)
                continue
            try:
                os.chmod(target, 0o444)  # source tree is read-only input
            except OSError:
                pass
            extracted.append("/".join(parts))
    return extracted, rejected


# ---------------- discovery ----------------

def _read_head(path: Path, n: int = 4096) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(n)
    except OSError:
        return b""


def classify_file(rel: str, path: Path) -> tuple[str, str, str, str]:
    """Return (artifact_type, role, parser, status). Extension is only a hint; content is checked."""
    name = os.path.basename(rel)
    lower = name.lower()
    ext = os.path.splitext(lower)[1]
    head = _read_head(path, 8192)
    htxt = head.decode("utf-8", errors="ignore")

    if lower.endswith((".kicad_pro",)):
        try:
            json.loads(path.read_text(encoding="utf-8"))
            return ("kicad_project_settings", "project", "kicad_pro_json", "parsed")
        except Exception:
            return ("kicad_project_settings", "project", "kicad_pro_json", "malformed")
    if lower.endswith(".kicad_prl"):
        return ("kicad_local_settings", "settings", "none", "indexed")
    if ext == ".kicad_sch":
        if htxt.lstrip().startswith("(kicad_sch"):
            return ("kicad_schematic", "design", "kicad_sch", "ready")
        return ("kicad_schematic", "design", "kicad_sch", "malformed")
    if ext == ".kicad_pcb":
        if htxt.lstrip().startswith("(kicad_pcb"):
            return ("kicad_pcb", "design", "kicad_pcb", "ready")
        return ("kicad_pcb", "design", "kicad_pcb", "malformed")
    if ext == ".kicad_sym":
        return ("kicad_symbol_lib", "library", "index", "indexed")
    if ext == ".kicad_mod":
        return ("kicad_footprint", "library", "index", "indexed")
    if lower in ("sym-lib-table", "fp-lib-table"):
        return ("kicad_lib_table", "library", "index", "indexed")
    if ext in (".step", ".stp") and "ISO-10303-21" in htxt:
        return ("step_model", "model", "step_bbox", "ready")
    if ext == ".wrl" and ("#VRML" in htxt or "vrml" in htxt.lower()):
        return ("wrl_model", "model", "wrl_bbox", "ready")
    if ext == ".stl":
        return ("mesh_model", "model", "none", "unsupported")
    if ext == ".3mf":
        return ("mesh_model", "model", "none", "unsupported")
    if lower.endswith(".gbrjob"):
        return ("gerber_job", "fabrication", "index", "indexed")
    # Gerber by content
    is_gerber = ("%FS" in htxt and ("%MO" in htxt or "D0" in htxt or "D1" in htxt)) or "%TF.FileFunction" in htxt
    if is_gerber and ext not in (".pdf",):
        layer, ambiguous = classify_gerber_layer(name, htxt)
        return ("gerber", "fabrication", "gerber", "ready" if layer else "ambiguous")
    # Excellon drill by content
    first = htxt[:400]
    is_drill = ("M48" in first and ("T01" in htxt or "T1" in htxt or "FMAT" in htxt or "%" in first)) or ext in (".drl", ".xln", ".exc", ".ncd")
    if is_drill and ext != ".pdf":
        if "M48" in htxt or re_drill_tool(htxt):
            return ("excellon_drill", "fabrication", "excellon", "ready")
        return ("excellon_drill", "fabrication", "excellon", "malformed")
    if ext == ".pdf" or htxt.startswith("%PDF"):
        return ("pdf", "evidence", "index", "indexed")
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image", "preview", "index", "indexed")
    if head.startswith(b"\xff\xd8\xff"):
        return ("image", "preview", "index", "indexed")
    if ext == ".svg" and ("<svg" in htxt.lower()):
        return ("image", "preview", "index", "indexed")
    if ext in (".csv", ".tsv"):
        kind = classify_csv(name, htxt)
        if kind == "bom":
            return ("bom", "assembly", "csv", "ready")
        if kind == "placement":
            return ("placement", "assembly", "csv", "ready")
        return ("csv_other", "evidence", "index", "indexed")
    if ext in (".txt", ".md", ".rst", ".log", ".json", ".yml", ".yaml", ".ini", ".cfg"):
        if ext == ".json" and ("drc" in lower or "erc" in lower):
            return ("prior_report", "evidence", "index", "indexed")
        return ("text_document", "evidence", "index", "indexed")
    if ext in (".net", ".xml"):
        if "<export" in htxt or "netlist" in lower:
            return ("netlist", "design", "netlist_xml", "ready")
        return ("xml", "evidence", "index", "indexed")
    if ext in (".cir", ".lib", ".mod", ".sub", ".sp", ".spice"):
        return ("spice_model", "model", "spice", "indexed")
    if ext in (".kicad_wks", ".kicad_dru"):
        return ("kicad_aux", "settings", "index", "indexed")
    return ("unknown", "other", "none", "unsupported")


def re_drill_tool(text: str) -> bool:
    import re
    return bool(re.search(r"(?m)^T\d+C[\d.]+", text))


GERBER_EXT_MAP = {
    ".gtl": "F.Cu", ".gbl": "B.Cu", ".gts": "F.Mask", ".gbs": "B.Mask",
    ".gto": "F.Silkscreen", ".gbo": "B.Silkscreen", ".gtp": "F.Paste", ".gbp": "B.Paste",
    ".gko": "Edge.Cuts", ".gm1": "Edge.Cuts", ".g1": "In1.Cu", ".g2": "In2.Cu",
    ".g3": "In3.Cu", ".g4": "In4.Cu", ".g5": "In5.Cu", ".g6": "In6.Cu",
}


def classify_gerber_layer(name: str, head_text: str) -> tuple[str, bool]:
    """Return (layer name or '', ambiguous)."""
    import re
    # X2 file function attribute is the most reliable
    m = re.search(r"%TF\.FileFunction,([^*]+)\*%", head_text)
    if m:
        val = m.group(1).lower()
        side = "F" if "top" in val else ("B" if "bot" in val else "")
        if val.startswith("copper"):
            if side == "F":
                return ("F.Cu", False)
            if side == "B":
                return ("B.Cu", False)
            lm = re.search(r"l(\d+)", val)
            if lm and int(lm.group(1)) > 1:
                return (f"In{int(lm.group(1)) - 1}.Cu", False)
            return ("", True)
        if val.startswith("soldermask"):
            return ((side or "F") + ".Mask", False if side else True)
        if val.startswith("legend") or val.startswith("silkscreen"):
            return ((side or "F") + ".Silkscreen", False if side else True)
        if val.startswith("paste"):
            return ((side or "F") + ".Paste", False if side else True)
        if val.startswith("profile"):
            return ("Edge.Cuts", False)
        if val.startswith("drill") or val.startswith("other"):
            return ("", True)
        return ("", True)
    low = name.lower()
    ext = os.path.splitext(low)[1]
    if ext in GERBER_EXT_MAP:
        return (GERBER_EXT_MAP[ext], False)
    patterns = [
        (r"f[._-]?cu", "F.Cu"), (r"b[._-]?cu", "B.Cu"),
        (r"in(\d+)[._-]?cu", None),
        (r"f[._-]?(mask|soldermask)", "F.Mask"), (r"b[._-]?(mask|soldermask)", "B.Mask"),
        (r"f[._-]?(silk|silkscreen|legend)", "F.Silkscreen"), (r"b[._-]?(silk|silkscreen|legend)", "B.Silkscreen"),
        (r"f[._-]?(paste)", "F.Paste"), (r"b[._-]?(paste)", "B.Paste"),
        (r"(edge|outline|profile|cutout)", "Edge.Cuts"),
    ]
    base = low
    for pat, layer in patterns:
        m = re.search(pat, base)
        if m:
            if layer is None:
                return (f"In{int(m.group(1))}.Cu", False)
            return (layer, False)
    return ("", True)


def classify_csv(name: str, head_text: str) -> str:
    import csv
    import io
    lines = [l for l in head_text.splitlines() if l.strip()]
    if not lines:
        return "other"
    try:
        rows = list(csv.reader(io.StringIO("\n".join(lines[:5]))))
    except Exception:
        return "other"
    if not rows:
        return "other"
    hdr = [c.strip().lower() for c in rows[0]]
    joined = " ".join(hdr)
    if any(t in joined for t in ("posx", "pos x", "mid x", "center-x")) or ("x" in hdr and "y" in hdr and any("rot" in h for h in hdr)):
        return "placement"
    if any(t in joined for t in ("reference", "designator", "refdes", "part", "quantity", "qty", "comment")) and "bom" in name.lower():
        return "bom"
    if any(h in ("reference", "designator", "ref", "refdes") for h in hdr) and any(h in ("value", "footprint", "quantity", "qty", "mpn", "comment") for h in hdr):
        return "bom"
    if "bom" in name.lower() or "bill of materials" in joined:
        return "bom"
    return "other"


def build_manifest(source_dir: Path, originals: dict[str, str] | None = None) -> list[dict]:
    manifest: list[dict] = []
    for root, dirs, files in os.walk(source_dir):
        dirs.sort()
        for fn in sorted(files):
            p = Path(root) / fn
            rel = p.relative_to(source_dir).as_posix()
            atype, role, parser, status = classify_file(rel, p)
            entry = {
                "path": rel,
                "type": atype,
                "role": role,
                "parser": parser,
                "status": status,
                "size": p.stat().st_size,
                "sha256": sha256_file(p),
            }
            if atype == "gerber":
                layer, amb = classify_gerber_layer(fn, _read_head(p, 8192).decode("utf-8", "ignore"))
                entry["layer"] = layer
                entry["ambiguous_layer"] = amb
                if amb:
                    entry["status"] = "ambiguous"
            if atype == "excellon_drill":
                low = fn.lower()
                if "npth" in low or "non-plated" in low or "nonplated" in low:
                    entry["plating"] = "NPTH"
                elif "pth" in low or "plated" in low:
                    entry["plating"] = "PTH"
                else:
                    head = _read_head(p, 2048).decode("utf-8", "ignore")
                    if "NON_PLATED" in head or "NPTH" in head:
                        entry["plating"] = "NPTH"
                    elif "PTH" in head and "NPTH" not in head:
                        entry["plating"] = "PTH"
                    else:
                        entry["plating"] = "ambiguous"
            manifest.append(entry)
    return manifest


def discover_candidates(source_dir: Path, manifest: list[dict]) -> list[dict]:
    """Find KiCad project candidates. Handles nested top-level folders and multiple projects."""
    pros = [m for m in manifest if m["type"] == "kicad_project_settings"]
    pcb_files = [m for m in manifest if m["type"] == "kicad_pcb"]
    sch_files = [m for m in manifest if m["type"] == "kicad_schematic"]
    cands: list[dict] = []
    used_dirs: set[str] = set()

    def base_noext(p: str) -> str:
        return os.path.splitext(p)[0]

    for pro in pros:
        d = os.path.dirname(pro["path"])
        stem = os.path.splitext(os.path.basename(pro["path"]))[0]
        files = {"project": pro["path"]}
        sch = next((s["path"] for s in sch_files if s["path"] == base_noext(pro["path"]) + ".kicad_sch"), None)
        pcb = next((b["path"] for b in pcb_files if b["path"] == base_noext(pro["path"]) + ".kicad_pcb"), None)
        if not pcb:
            pcb = next((b["path"] for b in pcb_files if os.path.dirname(b["path"]) == d), None)
        if not sch:
            sch = next((s["path"] for s in sch_files if os.path.dirname(s["path"]) == d), None)
        if sch:
            files["schematic"] = sch
        if pcb:
            files["pcb"] = pcb
        cands.append({
            "id": new_id("P-"),
            "name": stem or (os.path.basename(d) or "project"),
            "root": d or ".",
            "files": files,
            "has_schematic": bool(sch),
            "has_pcb": bool(pcb),
            "source": "kicad_pro",
        })
        used_dirs.add(d)

    # Files not covered by any .kicad_pro
    orphans = [b for b in pcb_files + sch_files if not any(
        (os.path.dirname(f) == os.path.dirname(b["path"])) for c in cands for f in c["files"].values()
    )]
    groups: dict[str, list[dict]] = {}
    for m in orphans:
        key = base_noext(m["path"])
        groups.setdefault(key, []).append(m)
    for key, items in groups.items():
        d = os.path.dirname(items[0]["path"])
        files = {}
        for it in items:
            if it["type"] == "kicad_pcb":
                files["pcb"] = it["path"]
            elif it["type"] == "kicad_schematic":
                files["schematic"] = it["path"]
        if not files:
            continue
        cands.append({
            "id": new_id("P-"),
            "name": os.path.basename(key) or "project",
            "root": d or ".",
            "files": files,
            "has_schematic": "schematic" in files,
            "has_pcb": "pcb" in files,
            "source": "inferred",
        })

    # Mark relationships: when several candidates exist in the same directory
    dir_counts: dict[str, int] = {}
    for c in cands:
        dir_counts[c["root"]] = dir_counts.get(c["root"], 0) + 1
    for c in cands:
        c["shared_directory"] = dir_counts.get(c["root"], 1) > 1
        # relationship evidence from nearby artifacts
        d = c["root"]
        near = [m["type"] for m in manifest if (os.path.dirname(m["path"]) == d or not d)]
        c["related_artifacts"] = sorted(set(
            t for t in near if t in ("gerber", "excellon_drill", "bom", "placement", "step_model", "wrl_model")
        ))
    return cands
