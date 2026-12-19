"""Repair planner and constrained patch applier with backup, diff, approval, undo and regression."""
from __future__ import annotations

import csv
import difflib
import io
import os
import re
import shutil
from pathlib import Path

from ..intake import build_manifest
from ..models import CheckResult, Finding, new_id, now_iso
from ..parsers import load_project
from .profiles import MANUFACTURER_PROFILES, DEFAULT_MANUFACTURER
from .orchestrator import execute_checks, select_checks, compute_gate, compute_coverage


def plan_repairs(ctx, findings: list[Finding], toolchain: dict) -> list[dict]:
    plan: list[dict] = []
    seen_auto: set = set()
    files = ctx.candidate.get("files", {})
    pcb_rel = files.get("pcb", "")
    bom_rel = ctx.bom_files[0] if ctx.bom_files else ""
    kicad_ok = bool((toolchain.get("kicad-cli") or {}).get("available"))

    for f in findings:
        action = f.repair_action or ""
        if action.startswith("fix_track_width:"):
            parts = action.split(":")
            try:
                idx = int(parts[1])
                new_w = float(parts[2])
            except (IndexError, ValueError):
                continue
            if not pcb_rel or not f.source_line:
                continue
            # merge conflicting edits on the same track: keep the largest requested width
            merged = None
            for a in plan:
                if a["kind"] == "fix_track_width" and (a["params"].get("track_index") == idx):
                    merged = a
                    break
            if merged is not None:
                old_w = float(merged["params"]["new_width"])
                final_w = max(old_w, new_w)
                merged["params"]["new_width"] = round(final_w, 4)
                merged["params"]["line"] = f.source_line or merged["params"].get("line")
                merged["finding_ids"] = list(set(merged.get("finding_ids", []) + [f.id]))
                merged["title"] = f"Set track width to {final_w:.3f} mm (net {f.refs.get('net') or 'n/a'})"
                seen_auto.add(("fix_track_width", idx, round(final_w, 4)))
                continue
            key = ("fix_track_width", idx, round(new_w, 4))
            if key in seen_auto:
                continue
            seen_auto.add(key)
            plan.append({
                "id": new_id("R-"), "tier": "A", "kind": "fix_track_width",
                "title": f"Set track width to {new_w:.3f} mm (net {f.refs.get('net') or 'n/a'})",
                "description": f"Rewrite the width of the track segment at line {f.source_line} in {pcb_rel} from {f.observed} mm to {new_w:.3f} mm.",
                "file": pcb_rel, "params": {"track_index": idx, "new_width": round(new_w, 4), "line": f.source_line},
                "auto_applicable": True, "risk": "low", "finding_ids": [f.id], "status": "proposed",
            })
        elif action.startswith("remove_orphan_track:"):
            try:
                idx = int(action.split(":")[1])
            except (IndexError, ValueError):
                continue
            key = ("remove_orphan_track", idx)
            if key in seen_auto or not pcb_rel or not f.source_line:
                continue
            seen_auto.add(key)
            plan.append({
                "id": new_id("R-"), "tier": "A", "kind": "remove_orphan_track",
                "title": f"Remove orphan track segment on net {f.refs.get('net') or 'n/a'}",
                "description": f"Delete the single orphan segment block at line {f.source_line} in {pcb_rel}. The segment is not connected to any pad or via.",
                "file": pcb_rel, "params": {"track_index": idx, "line": f.source_line},
                "auto_applicable": True, "risk": "low", "finding_ids": [f.id], "status": "proposed",
            })
        elif action == "fix_bom_metadata":
            key = ("fix_bom_qty", f.source_line, f.expected)
            if key in seen_auto or not bom_rel or not f.source_line:
                continue
            seen_auto.add(key)
            plan.append({
                "id": new_id("R-"), "tier": "A", "kind": "fix_bom_qty",
                "title": f"Fix BOM quantity on line {f.source_line} to {f.expected}",
                "description": f"Set the quantity column of BOM line {f.source_line} in {bom_rel} to match the listed references.",
                "file": bom_rel, "params": {"line": f.source_line, "qty": f.expected},
                "auto_applicable": True, "risk": "low", "finding_ids": [f.id], "status": "proposed",
            })
        elif action == "regenerate_exports":
            key = ("kicad_export",)
            if key in seen_auto or not kicad_ok or not pcb_rel:
                continue
            seen_auto.add(key)
            plan.append({
                "id": new_id("R-"), "tier": "A", "kind": "kicad_export",
                "title": "Regenerate Gerber and drill exports with kicad-cli",
                "description": f"Run kicad-cli on the working copy of {pcb_rel} to regenerate Gerber and Excellon outputs.",
                "file": pcb_rel, "params": {}, "auto_applicable": True, "risk": "low",
                "finding_ids": [f.id], "status": "proposed",
            })
        elif action.startswith("fix_silk_width:"):
            parts = action.split(":")
            if len(parts) >= 4 and pcb_rel and f.source_line:
                try:
                    line = int(f.source_line); req = float(parts[2])
                except ValueError:
                    continue
                ckind = parts[3] if parts[3] in ("line", "text") else "line"
                key = ("fix_silk_width", line, round(req, 4), ckind)
                if key in seen_auto:
                    continue
                seen_auto.add(key)
                what = "text stroke" if ckind == "text" else "line"
                plan.append({
                    "id": new_id("R-"), "tier": "B", "kind": "fix_silk_width",
                    "title": f"Set silkscreen {what} width to {req:.3f} mm (line {line})",
                    "description": f"Rewrite the {what} width of the silkscreen item at line {line} in {pcb_rel} to the fab minimum {req:.3f} mm. Layout position does not change.",
                    "file": pcb_rel, "params": {"line": line, "new_width": round(req, 4), "ckind": ckind},
                    "auto_applicable": True, "risk": "medium", "finding_ids": [f.id], "status": "proposed",
                })
        elif action.startswith("fix_via_size:"):
            parts = action.split(":")
            if len(parts) >= 3 and pcb_rel and f.source_line:
                try:
                    via_idx = int(parts[1]); size = float(parts[2])
                except ValueError:
                    continue
                # merge conflicting edits on the same via: keep the largest requested size
                merged = None
                for a in plan:
                    if a["kind"] == "fix_via_size" and (a["params"].get("via_index") == via_idx):
                        merged = a
                        break
                if merged is not None:
                    old_size = float(merged["params"]["new_size"])
                    new_size = max(old_size, size)
                    merged["params"]["new_size"] = round(new_size, 4)
                    merged["params"]["line"] = f.source_line or merged["params"].get("line")
                    merged["finding_ids"] = list(set(merged.get("finding_ids", []) + [f.id]))
                    merged["title"] = f"Set via {via_idx} diameter to {new_size:.3f} mm (net {f.refs.get('net') or 'n/a'})"
                    seen_auto.add(("fix_via_size", via_idx, round(new_size, 4)))
                    continue
                key = ("fix_via_size", via_idx, round(size, 4))
                if key in seen_auto:
                    continue
                seen_auto.add(key)
                plan.append({
                    "id": new_id("R-"), "tier": "B", "kind": "fix_via_size",
                    "title": f"Set via {via_idx} diameter to {size:.3f} mm (net {f.refs.get('net') or 'n/a'})",
                    "description": f"Rewrite the (size ...) of the via at line {f.source_line} in {pcb_rel} to {size:.3f} mm. The drill size is unchanged.",
                    "file": pcb_rel, "params": {"via_index": via_idx, "new_size": round(size, 4), "line": f.source_line},
                    "auto_applicable": True, "risk": "medium", "finding_ids": [f.id], "status": "proposed",
                })
        elif action.startswith("remove_dangling_track:"):
            try:
                trk = int(action.split(":")[1])
            except (IndexError, ValueError):
                continue
            key = ("remove_dangling_track", trk)
            if key in seen_auto or not pcb_rel or not f.source_line:
                continue
            seen_auto.add(key)
            plan.append({
                "id": new_id("R-"), "tier": "B", "kind": "remove_dangling_track",
                "title": f"Remove dangling track segment on net {f.refs.get('net') or 'n/a'}",
                "description": f"Delete the track segment block at line {f.source_line} in {pcb_rel}. One end is not connected to a pad, via or other track.",
                "file": pcb_rel, "params": {"track_index": trk, "line": f.source_line},
                "auto_applicable": True, "risk": "medium", "finding_ids": [f.id], "status": "proposed",
            })
        elif action.startswith("fix_mask_margin:"):
            labels = [x for x in action.split(":", 1)[1].split(",") if x]
            if len(labels) == 2 and pcb_rel and f.source_line:
                key = ("fix_mask_margin", tuple(sorted(labels)))
                if key in seen_auto:
                    continue
                seen_auto.add(key)
                plan.append({
                    "id": new_id("R-"), "tier": "B", "kind": "fix_mask_margin",
                    "title": f"Set per-pad solder_mask_margin to 0 on {labels[0]} and {labels[1]}",
                    "description": f"Add (solder_mask_margin 0) to pads {labels[0]} and {labels[1]} in {pcb_rel}, so the mask openings shrink back to the pad edges and a mask dam is restored.",
                    "file": pcb_rel, "params": {"labels": labels, "lines": f.refs.get("pad_lines") or {}, "line": f.source_line},
                    "auto_applicable": True, "risk": "medium", "finding_ids": [f.id], "status": "proposed",
                })
        elif action.startswith("assign_pad_net:"):
            parts = action.split(":")
            if len(parts) >= 4 and pcb_rel and f.source_line:
                ref2, pin2, net2 = parts[1], parts[2], parts[3]
                key = ("assign_pad_net", ref2, pin2, net2)
                if key in seen_auto:
                    continue
                seen_auto.add(key)
                plan.append({
                    "id": new_id("R-"), "tier": "C", "kind": "assign_pad_net",
                    "title": f"Assign pad {ref2}.{pin2} to schematic net {net2}",
                    "description": f"Rewrite the (net ...) token of pad {ref2}.{pin2} at line {f.source_line} in {pcb_rel} to net {net2}, matching the schematic netlist. High risk: copper connectivity changes, so revalidation is mandatory.",
                    "file": pcb_rel, "params": {"ref": ref2, "pin": pin2, "net": net2, "line": f.source_line},
                    "auto_applicable": True, "risk": "high", "finding_ids": [f.id], "status": "proposed",
                })
        elif f.repair_tier in ("B", "C") and f.suggested_fix and len(plan) < 200:
            plan.append({
                "id": new_id("R-"), "tier": f.repair_tier, "kind": "manual",
                "title": f.suggested_fix, "description": f.explanation or f.title,
                "file": f.source_file or "", "params": {}, "auto_applicable": False,
                "risk": "medium" if f.repair_tier == "B" else "high", "finding_ids": [f.id],
                "status": "proposed",
            })
    return plan


def _make_writable(root: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(root):
        os.chmod(dirpath, 0o755)
        for fn in filenames:
            try:
                os.chmod(os.path.join(dirpath, fn), 0o644)
            except OSError:
                pass


def _apply_fix_track_width(path: Path, params: dict) -> str:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    ln = int(params["line"])
    new_w = float(params["new_width"])
    idx = ln - 1
    if idx < 0 or idx >= len(lines):
        raise ValueError(f"Line {ln} is outside {path.name}")
    line = lines[idx]
    if "(width " not in line:
        # search nearby lines for the width token inside the same block
        found = False
        for k in range(max(0, idx - 2), min(len(lines), idx + 3)):
            if "(width " in lines[k]:
                idx = k
                line = lines[k]
                found = True
                break
        if not found:
            raise ValueError(f"No width token near line {ln} in {path.name}")
    m = re.search(r"\(width\s+([0-9.]+)\)", line)
    if not m:
        raise ValueError(f"Width token not found on line {idx + 1}")
    old = float(m.group(1))
    wstr = f"{new_w:.4f}".rstrip("0").rstrip(".")
    lines[idx] = line[:m.start(1)] + wstr + line[m.end(1):]
    path.write_text("".join(lines), encoding="utf-8")
    return f"width {old} -> {wstr}"


def _apply_remove_orphan_track(path: Path, params: dict) -> str:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    ln = int(params["line"])
    start = ln - 1
    if start < 0 or start >= len(lines):
        raise ValueError(f"Line {ln} is outside {path.name}")
    # locate the start of the block
    if not lines[start].lstrip().startswith("("):
        for k in range(max(0, start - 2), min(len(lines), start + 3)):
            if lines[k].lstrip().startswith("(segment") or lines[k].lstrip().startswith("(arc"):
                start = k
                break
    head = lines[start].lstrip()
    if not (head.startswith("(segment") or head.startswith("(arc")):
        raise ValueError(f"Line {start + 1} is not a segment or arc block")
    depth = 0
    end = None
    for k in range(start, len(lines)):
        depth += lines[k].count("(") - lines[k].count(")")
        if depth <= 0:
            end = k
            break
    if end is None:
        raise ValueError("Unbalanced parentheses in track block")
    del lines[start:end + 1]
    path.write_text("".join(lines), encoding="utf-8")
    return f"removed {end - start + 1} line(s) of orphan track"


def _apply_fix_bom_qty(path: Path, params: dict) -> str:
    text = path.read_text(encoding="utf-8-sig")
    delim = ","
    try:
        delim = csv.Sniffer().sniff(text[:2048], delimiters=",;\t").delimiter
    except Exception:
        pass
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    ln = int(params["line"])
    ridx = ln - 2  # line 2 is the first data row
    if ridx < 0 or ridx >= len(rows):
        raise ValueError(f"BOM line {ln} not found")
    hdr = [h.strip().lower() for h in rows[0]]
    ci = next((i for i, h in enumerate(hdr) if h in ("qty", "quantity", "count")), None)
    if ci is None:
        raise ValueError("Quantity column not found")
    old = rows[ridx][ci]
    rows[ridx][ci] = str(int(params["qty"])) if float(params["qty"]).is_integer() else str(params["qty"])
    out = io.StringIO()
    w = csv.writer(out, delimiter=delim, lineterminator="\n")
    w.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")
    return f"quantity {old} -> {rows[ridx][ci]}"


def _apply_kicad_export(work_root: Path, pcb_rel: str, toolchain: dict) -> tuple[str, list[str]]:
    tool = toolchain.get("kicad-cli") or {}
    if not tool.get("available"):
        raise ValueError("kicad-cli is not available")
    from ..tools import staged_kicad
    import subprocess
    logs = []
    # Work on an absolute copy under the system temp dir: kicad-cli-9 (chroot wrapper)
    # cannot see /workspace and rejects relative input/output paths.
    with staged_kicad(work_root, prefix="pcbs_export_") as (work, out_dir):
        pcb_path = (work / pcb_rel).resolve()
        target = str(out_dir.resolve()) + "/"
        for args in (["pcb", "export", "gerbers", "-o", target, str(pcb_path)],
                     ["pcb", "export", "drill", "-o", target, str(pcb_path)]):
            p = subprocess.run([tool["path"]] + args, capture_output=True, text=True, timeout=180)
            logs.append((p.stdout or "") + (p.stderr or ""))
            if p.returncode != 0:
                raise ValueError(f"kicad-cli {' '.join(args[:3])} failed: {logs[-1][:300]}")
        made = sorted(f for f in out_dir.iterdir() if f.is_file())
        if not made:
            raise ValueError("kicad-cli produced no Gerber or drill files")
        dest = work_root / "gerbers"
        dest.mkdir(exist_ok=True)
        for f in made:
            shutil.copy2(f, dest / f.name)
    generated = sorted(f"gerbers/{f.name}" for f in made)
    return "regenerated Gerber and drill outputs", generated


def _block_at(lines: list[str], ln: int) -> tuple[int, int]:
    """Return inclusive (start, end) line indices of the balanced s-expression block that contains 1-based line ln."""
    target = int(ln) - 1
    if target < 0 or target >= len(lines):
        raise ValueError(f"Line {ln} is outside the file")
    for start in range(target, -1, -1):
        if not lines[start].lstrip().startswith("("):
            continue
        depth = 0
        for k in range(start, len(lines)):
            depth += lines[k].count("(") - lines[k].count(")")
            if depth <= 0:
                if start <= target <= k:
                    return start, k
                break
    raise ValueError(f"No s-expression block contains line {ln}")


def _fmt_num(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".")


def _apply_fix_silk_width(path: Path, params: dict) -> str:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    start, end = _block_at(lines, params["line"])
    token = "thickness" if params.get("ckind") == "text" else "width"
    new_w = _fmt_num(float(params["new_width"]))
    pat = re.compile(r"\(" + token + r"\s+([0-9.]+)\)")
    for k in range(start, end + 1):
        m = pat.search(lines[k])
        if m:
            old = float(m.group(1))
            lines[k] = lines[k][:m.start(1)] + new_w + lines[k][m.end(1):]
            path.write_text("".join(lines), encoding="utf-8")
            return f"silkscreen {token} {old} -> {new_w}"
    raise ValueError(f"No ({token} ...) token found near line {params['line']}")


def _apply_fix_via_size(path: Path, params: dict) -> str:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    start, end = _block_at(lines, params["line"])
    new_s = _fmt_num(float(params["new_size"]))
    pat = re.compile(r"\(size\s+([0-9.]+)\)")
    for k in range(start, end + 1):
        m = pat.search(lines[k])
        if m:
            old = float(m.group(1))
            lines[k] = lines[k][:m.start(1)] + new_s + lines[k][m.end(1):]
            path.write_text("".join(lines), encoding="utf-8")
            return f"via size {old} -> {new_s}"
    raise ValueError(f"No (size ...) token found near line {params['line']}")


def _apply_fix_mask_margin(path: Path, params: dict) -> str:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    notes = []
    for label in params.get("labels", []):
        ln = (params.get("lines") or {}).get(label) or params.get("line")
        if not ln:
            raise ValueError(f"No source line recorded for pad {label}")
        start, end = _block_at(lines, int(ln))
        done = False
        for k in range(start, end + 1):
            m = re.search(r"\(solder_mask_margin\s+[0-9.]+(?:\s+-?[0-9.]+)?\)", lines[k])
            if m:
                lines[k] = lines[k][:m.start()] + "(solder_mask_margin 0)" + lines[k][m.end():]
                done = True
                break
        if not done:
            if start == end:
                nl = "\n" if lines[end].endswith("\n") else ""
                raw = lines[end].rstrip("\n").rstrip()
                if not raw.endswith(")"):
                    raise ValueError(f"Pad block at line {end + 1} is not closed")
                lines[end] = raw[:-1].rstrip() + " (solder_mask_margin 0))" + nl
            else:
                raw = lines[end]
                indent = " " * (len(raw) - len(raw.lstrip()))
                lines.insert(end, f"{indent}  (solder_mask_margin 0)\n")
        notes.append(f"{label}: solder_mask_margin -> 0")
    path.write_text("".join(lines), encoding="utf-8")
    return "; ".join(notes)


def _apply_assign_pad_net(path: Path, params: dict) -> str:
    text = path.read_text(encoding="utf-8")
    name = params["net"]
    mnet = re.search(r'^\s*\(net\s+(\d+)\s+"' + re.escape(name) + r'"\)\s*$', text, re.M)
    if not mnet:
        raise ValueError(f"Net {name} is not defined in the PCB net table")
    nid = int(mnet.group(1))
    lines = text.splitlines(keepends=True)
    start, end = _block_at(lines, params["line"])
    token = f'(net {nid} "{name}")'
    done = False
    for k in range(start, end + 1):
        m = re.search(r'\(net\s+\d+(?:\s+"[^"]*")?\)', lines[k])
        if m:
            lines[k] = lines[k][:m.start()] + token + lines[k][m.end():]
            done = True
            break
    if not done:
        if start == end:
            nl = "\n" if lines[end].endswith("\n") else ""
            raw = lines[end].rstrip("\n").rstrip()
            if not raw.endswith(")"):
                raise ValueError(f"Pad block at line {end + 1} is not closed")
            lines[end] = raw[:-1].rstrip() + " " + token + ")" + nl
        else:
            raw = lines[end]
            indent = " " * (len(raw) - len(raw.lstrip()))
            lines.insert(end, f"{indent}  {token}\n")
    path.write_text("".join(lines), encoding="utf-8")
    return f"pad {params['ref']}.{params['pin']} net -> {name} (net {nid})"


def _finding_key(f: dict) -> tuple:
    return (f.get("check_id", ""), f.get("title", ""))


def _check_from_dict(d: dict) -> CheckResult:
    findings = [Finding(**{k: v for k, v in f.items() if k in Finding.__dataclass_fields__}) for f in d.get("findings", [])]
    return CheckResult(
        check_id=d.get("check_id", ""), name=d.get("name", ""), state=d.get("state", "NOT_RUN"),
        category=d.get("category", "general"), message=d.get("message", ""), findings=findings,
        metrics=d.get("metrics", {}), planned_units=d.get("planned_units", 1),
        completed_units=d.get("completed_units", 1), duration_ms=d.get("duration_ms", 0.0),
        artifacts=d.get("artifacts", []), evidence_type=d.get("evidence_type", "static_geometry"),
    )


def apply_repairs(project_dir: Path, source_dir: Path, manifest: list[dict], candidate: dict,
                  job, action_ids: list[str], approve: bool, toolchain: dict,
                  options: dict | None = None, previous_working_dir: str = "") -> dict:
    """Apply approved Tier-A repairs in a working copy, revalidate and accept or reject."""
    if not approve:
        raise ValueError("Explicit approval is required before applying repairs")
    options = dict(options or {})
    actions = [a for a in job.repair_plan if a["id"] in set(action_ids)]
    if not actions:
        raise ValueError("No matching repair actions in the plan")
    blocked = [a for a in actions if not a.get("auto_applicable")]
    if blocked:
        raise ValueError("These actions need manual work and cannot be auto-applicable: " +
                         "; ".join(f"{a['title']} (Tier {a['tier']})" for a in blocked))
    # Apply edits bottom-up (highest source line first) so deletions do not shift
    # the line numbers of edits that come after them in the same file. Edits that
    # share a file are grouped and ordered by descending source line; files are
    # handled independently.
    def _action_line(a: dict) -> int:
        p = a.get("params") or {}
        ln = p.get("line")
        if ln is None and isinstance(p.get("lines"), dict) and p["lines"]:
            try:
                ln = next(iter(p["lines"].values()))
            except Exception:
                ln = 0
        try:
            return int(ln)
        except (TypeError, ValueError):
            return 0
    actions.sort(key=lambda a: (a.get("file", "") or "", -_action_line(a)))

    txn_id = new_id("T-")
    work_root = project_dir / "work" / txn_id
    if work_root.exists():
        shutil.rmtree(work_root)
    shutil.copytree(source_dir, work_root)
    _make_writable(work_root)

    before_checks = [c.to_dict() for c in job.checks]
    before_gate = job.gate
    original_hashes = {m["path"]: m["sha256"] for m in manifest}
    changed_files: list[str] = []
    generated_files: list[str] = []
    notes: list[str] = []
    errors: list[str] = []

    for a in actions:
        rel = a.get("file", "")
        target = work_root / rel if rel else None
        try:
            if a["kind"] == "fix_track_width":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_fix_track_width(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "remove_orphan_track":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_remove_orphan_track(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "fix_bom_qty":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_fix_bom_qty(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "fix_silk_width":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_fix_silk_width(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "fix_via_size":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_fix_via_size(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "remove_dangling_track":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_remove_orphan_track(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "fix_mask_margin":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_fix_mask_margin(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "assign_pad_net":
                if not target or not target.exists():
                    raise ValueError(f"File not found: {rel}")
                notes.append(f"{rel}: " + _apply_assign_pad_net(target, a["params"]))
                changed_files.append(rel)
            elif a["kind"] == "kicad_export":
                msg, gen = _apply_kicad_export(work_root, rel, toolchain)
                notes.append(msg)
                generated_files.extend(gen)
            else:
                raise ValueError(f"Unsupported action kind {a['kind']}")
        except Exception as e:
            errors.append(f"{a['title']}: {e}")

    # compute diff for changed text files
    diff_parts = []
    for rel in sorted(set(changed_files)):
        orig = (source_dir / rel).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        new = (work_root / rel).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        diff_parts.extend(difflib.unified_diff(orig, new, fromfile=f"a/{rel}", tofile=f"b/{rel}"))
    diff_text = "".join(diff_parts)

    txn = {
        "id": txn_id, "timestamp": now_iso(), "status": "rejected", "actions": [
            {"id": a["id"], "title": a["title"], "kind": a["kind"], "tier": a["tier"], "file": a.get("file", "")}
            for a in actions],
        "notes": notes, "errors": errors, "diff": diff_text, "changed_files": sorted(set(changed_files)),
        "generated_files": generated_files, "work_dir": f"work/{txn_id}",
        "previous_working_dir": previous_working_dir, "before_gate": before_gate,
        "before_checks": before_checks, "after_checks": [], "after_gate": "",
        "regression": {"new_findings": [], "resolved_findings": [], "new_errors": [], "rejected_reason": ""},
        "original_hashes": original_hashes, "after_hashes": {},
    }

    if errors:
        txn["regression"]["rejected_reason"] = "Patch could not be applied: " + "; ".join(errors)
        return txn

    # revalidate in the working copy
    new_manifest = build_manifest(work_root)
    new_ctx = load_project(work_root, new_manifest, candidate, project_id=job.project_id)
    manufacturer = dict(MANUFACTURER_PROFILES.get(options.get("manufacturer", DEFAULT_MANUFACTURER)) or MANUFACTURER_PROFILES[DEFAULT_MANUFACTURER])
    selected = select_checks(job.profile, options)
    after_results, cache = execute_checks(new_ctx, job.profile, options, toolchain, manufacturer, check_ids=selected)
    after_checks = [c.to_dict() for c in after_results]
    after_gate, after_reason = compute_gate(after_results)
    txn["after_checks"] = after_checks
    txn["after_gate"] = after_gate
    txn["after_hashes"] = {m["path"]: m["sha256"] for m in new_manifest}
    txn["coverage_after"] = compute_coverage(after_results, selected)

    before_findings = [f for c in before_checks for f in c.get("findings", [])]
    after_findings = [f for c in after_checks for f in c.get("findings", [])]
    from collections import Counter
    bcount = Counter(_finding_key(f) for f in before_findings)
    acount = Counter(_finding_key(f) for f in after_findings)
    new_keys = acount - bcount
    resolved_keys = bcount - acount
    new_findings = [f for f in after_findings if _finding_key(f) in new_keys]
    resolved_findings = [f for f in before_findings if _finding_key(f) in resolved_keys]
    new_errors = [f for f in new_findings if f.get("state") == "FAIL" and f.get("severity") in ("CRITICAL", "ERROR")]
    # also reject if a previously passing check now fails
    before_state = {c["check_id"]: c["state"] for c in before_checks}
    for c in after_checks:
        if c["state"] == "FAIL" and before_state.get(c["check_id"]) == "PASS":
            new_errors.append({"check_id": c["check_id"], "title": f"Check {c['check_id']} changed from PASS to FAIL"})
    txn["regression"] = {
        "new_findings": [{"check_id": f.get("check_id"), "title": f.get("title"), "state": f.get("state"), "severity": f.get("severity")} for f in new_findings],
        "resolved_findings": [{"check_id": f.get("check_id"), "title": f.get("title"), "state": f.get("state"), "severity": f.get("severity")} for f in resolved_findings],
        "new_errors": [{"check_id": f.get("check_id"), "title": f.get("title")} for f in new_errors],
        "rejected_reason": "",
    }
    if new_errors:
        txn["regression"]["rejected_reason"] = "Repair rejected: it introduces new errors: " + "; ".join(e.get("title", "") for e in new_errors[:5])
        txn["status"] = "rejected"
        return txn

    # accept: mark revalidation on after findings
    for c in after_results:
        for f in c.findings:
            if _finding_key(f.to_dict()) in bcount:
                f.revalidation = "still present after repair (revalidated)"
            elif _finding_key(f.to_dict()) in new_keys:
                f.revalidation = "new after repair"
            else:
                f.revalidation = "revalidated after repair"
    txn["after_checks"] = [c.to_dict() for c in after_results]
    txn["status"] = "applied"
    txn["after_gate_reason"] = after_reason
    return txn


def undo_repair(job, txn_id: str) -> dict:
    txns = [t for t in job.repair_txns if t["id"] == txn_id]
    if not txns:
        raise ValueError("Repair transaction not found")
    txn = txns[0]
    if txn["status"] != "applied":
        raise ValueError(f"Transaction {txn_id} is not applied (status: {txn['status']})")
    txn["status"] = "undone"
    txn["undone_at"] = now_iso()
    job.checks = [_check_from_dict(d) for d in txn.get("before_checks", [])]
    job.gate = txn.get("before_gate", job.gate)
    job.gate_reason = "Restored to the state before repair " + txn_id
    job.repair_plan = [dict(a, status="proposed") if a.get("status") == "applied" else a for a in job.repair_plan]
    return txn
