"""Turn a real `pcb-sentinel verify` report into site/data.js for the public showcase.

Usage: python scripts/build_showcase_data.py out/demo/report/report.json out/demo/source/DemoBoard/DemoBoard.kicad_pcb
"""
import json
import sys
from pathlib import Path

from pcb_sentinel.parsers.kicad_pcb import parse_pcb


def main(report_path: str, pcb_path: str) -> None:
    rep = json.loads(Path(report_path).read_text())
    board = parse_pcb(Path(pcb_path))
    r = lambda v: round(v, 3)
    pts = [p for e in board.edges for p in getattr(e, "pts", [])]
    if not pts:
        pts = [(x, y) for e in board.edges for x, y in ((e.x1, e.y1), (e.x2, e.y2))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    checks = [{"id": c["check_id"], "name": c["name"], "state": c["state"], "cat": c["category"], "msg": c["message"]}
              for c in rep["checks"]]
    findings = []
    for f in rep["findings"]:
        if f["state"] not in ("FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE"):
            continue
        ev = f.get("refs") if isinstance(f.get("refs"), dict) else {}
        item = {"check": f["check_id"], "state": f["state"], "title": f["title"], "why": f.get("why_it_matters", "")}
        # Only board-file coordinates can be drawn on the board (schematic and Gerber frames differ).
        if f["check_id"] not in ("native_erc", "schematic_static", "gerber_vs_pcb") and "x" in ev and "y" in ev:
            item["x"], item["y"] = r(ev["x"]), r(ev["y"])
        findings.append(item)
    data = {
        "version": rep["version"], "generated": rep["generated_at"], "gate": rep["gate"],
        "profile": rep["profile"], "counts": rep["check_counts"], "kicad": rep["toolchain"]["kicad-cli"]["version"],
        "checks": checks, "findings": findings,
        "board": {
            "box": [r(min(xs)), r(min(ys)), r(max(xs)), r(max(ys))],
            "tracks": [{"p": [[r(x), r(y)] for x, y in t.pts], "w": t.width, "l": t.layer, "n": t.net_name}
                       for t in board.tracks],
            "vias": [[r(v.x), r(v.y), v.size, v.drill] for v in board.vias],
            "parts": [{"ref": fp.ref, "x": r(fp.x), "y": r(fp.y),
                       "pads": [[r(p.x), r(p.y), p.w, p.h, p.ptype == "thru_hole", p.drill] for p in fp.pads]}
                      for fp in board.footprints],
        },
    }
    out = Path(__file__).resolve().parents[1] / "site" / "data.js"
    out.write_text("window.RUN = " + json.dumps(data, separators=(",", ":")) + ";\n")
    print(out, out.stat().st_size, "bytes,", len(findings), "findings")


if __name__ == "__main__":
    main(*sys.argv[1:3])
