/* F07 Routing congestion heatmap: read-only grid of routed track density.
   A geometry estimate derived from parsed track/pad/via positions, not an electrical simulation.
   Nothing here edits board files. */
import "./p2.css";
import { apiGet, esc, num, toast } from "./api";

export interface HeatmapCtx { S: any; render: () => void; }
let C: HeatmapCtx;

const DEFAULT_CELL = 2;

export function initHeatmap(ctx: HeatmapCtx) {
  C = ctx;
  C.S.heat = C.S.heat || { cell_mm: DEFAULT_CELL, data: null, key: "", loading: false, error: "" };
}

const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;

function color(v: number, max: number): string {
  if (v <= 0) return "rgba(148,163,184,.06)";
  const t = Math.min(1, v / (max || 1));
  const lo = [14, 165, 233], mid = [251, 191, 36], hi = [239, 68, 68];
  const a = t < 0.5 ? lo : mid, b = t < 0.5 ? mid : hi, f = t < 0.5 ? t * 2 : (t - 0.5) * 2;
  const c = a.map((x, i) => Math.round(x + (b[i] - x) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

function heatSvg(d: any): string {
  const g = d.grid, cm = g.cell_mm, pad = Math.max(1, Math.max(g.width_mm, g.height_mm) * 0.03);
  const max = d.max_density_mm_per_mm2 || 1;
  const cells: string[] = [];
  for (let r = 0; r < g.rows; r++) {
    for (let c = 0; c < g.cols; c++) {
      const v = g.values[r][c];
      if (!v) continue;
      const x = c * cm, y = (g.rows - 1 - r) * cm;
      cells.push(`<rect x="${x}" y="${y}" width="${cm}" height="${cm}" fill="${color(v, max)}" fill-opacity="${(0.35 + 0.65 * Math.min(1, v / max)).toFixed(2)}"><title>cell (${c}, ${r}) · ${esc(num(v, 2))} mm/mm²</title></rect>`);
    }
  }
  const dots = d.hotspots.slice(0, 5).map((h: any, i: number) => {
    const x = h.x_mm - g.origin[0], y = g.height_mm - (h.y_mm - g.origin[1]);
    return `<g><circle cx="${x}" cy="${y}" r="${Math.max(cm * 0.16, 0.4)}" fill="#fff" stroke="#0b1220" stroke-width="${Math.max(cm * 0.05, 0.1)}"/><text x="${x + cm * 0.25}" y="${y - cm * 0.2}" font-size="${Math.max(cm * 0.5, 1.4)}" fill="#e2e8f0" font-family="monospace" paint-order="stroke" stroke="#0b1220" stroke-width="${Math.max(cm * 0.12, 0.3)}">#${i + 1}</text></g>`;
  }).join("");
  return `<svg viewBox="${-pad} ${-pad} ${g.width_mm + 2 * pad} ${g.height_mm + 2 * pad}" class="p2-heat-svg" role="img" aria-label="Routing congestion heatmap, ${g.cols} by ${g.rows} cells of ${esc(num(cm))} millimetres, peak density ${esc(num(max, 2))} millimetres per square millimetre">
    <rect x="0" y="0" width="${g.width_mm}" height="${g.height_mm}" rx="${Math.min(g.width_mm, g.height_mm) * 0.02}" fill="rgba(8,14,26,.72)" stroke="#475569" stroke-width="${Math.max(g.width_mm, g.height_mm) * 0.004}" />
    ${cells.join("")}${dots}
  </svg>`;
}

function resultHtml(c: any, key: string): string {
  if (c.error) return `<div class="card"><p class="p2-err">${esc(c.error)}</p></div>`;
  if (c.key !== key || !c.data) return `<div class="card p2-skeleton"><div></div><div></div><div></div></div>`;
  const d = c.data;
  if (d.state === "BLOCKED") {
    return `<div class="card"><div class="p2-ad-head"><h2>Congestion heatmap</h2><span class="badge b-BLOCKED">BLOCKED</span></div><p class="muted">${esc(d.message)}</p></div>`;
  }
  const g = d.grid;
  const warn = d.warnings.length
    ? `<div class="p2-callout"><b>Warnings</b><ul class="small" style="margin:6px 0 0 16px">${d.warnings.map((w: string) => `<li>${esc(w)}</li>`).join("")}</ul></div>` : "";
  const meta = `<div class="grid p2-stats">
    <div class="stat"><div class="label">Peak density</div><div class="value">${esc(num(d.max_density_mm_per_mm2, 2))}</div><div class="meta">mm track per mm² cell</div></div>
    <div class="stat"><div class="label">Mean density</div><div class="value">${esc(num(d.mean_density_mm_per_mm2, 2))}</div><div class="meta">over the whole board grid</div></div>
    <div class="stat"><div class="label">Grid</div><div class="value">${g.cols} × ${g.rows}</div><div class="meta">cell size ${esc(num(g.cell_mm))} mm</div></div>
    <div class="stat"><div class="label">Board</div><div class="value">${esc(num(g.width_mm, 1))} × ${esc(num(g.height_mm, 1))}</div><div class="meta">mm, copper layers: ${d.layers.length ? d.layers.map((l: string) => esc(l)).join(", ") : "n/a"}</div></div>
  </div>`;
  const rows = d.hotspots.map((h: any, i: number) => `<tr><td>#${i + 1}</td><td class="mono">${esc(num(h.x_mm, 2))}</td><td class="mono">${esc(num(h.y_mm, 2))}</td><td class="mono">${esc(num(h.density_mm_per_mm2, 2))}</td><td>${h.vias}</td><td>${h.pads}</td></tr>`).join("");
  const table = `<div class="card"><h2>Top hotspots</h2><p class="small muted" style="margin-top:-6px">Cells with the most routed track length. Use them to find dense routing areas before editing.</p>
    <div class="p2-tablewrap"><table><tr><th>#</th><th>X (mm)</th><th>Y (mm)</th><th>Density (mm/mm²)</th><th>Vias</th><th>Pads</th></tr>${rows || `<tr><td colspan="6" class="muted">No hotspots.</td></tr>`}</table></div></div>`;
  const notes = `<div class="card"><h2>Assumptions</h2><ul class="small muted" style="margin:0 0 0 16px">${d.assumptions.map((a: string) => `<li>${esc(a)}</li>`).join("")}</ul></div>`;
  const legend = `<div class="p2-heat-legend"><span>low</span><i style="background:rgb(14,165,233)"></i><i style="background:rgb(251,191,36)"></i><i style="background:rgb(239,68,68)"></i><span>high</span></div>`;
  return `${meta}${warn}<div class="card"><div class="p2-ad-head"><h2>Congestion heatmap</h2><span class="badge b-WARNING">${esc(d.state)}</span></div>
    ${legend}${heatSvg(d)}<p class="small muted" style="margin:8px 0 0">${esc(d.message)}</p></div>${table}${notes}`;
}

export function heatmapView(): string {
  const c = C.S.heat;
  const key = String(c.cell_mm);
  return `<h1>Congestion heatmap</h1><p class="sub">Routing density shown as a grid over the board outline. It counts routed track length per cell - a geometry estimate, not a thermal or signal-integrity simulation.</p>
    <div class="card"><div class="p2-form">
      <label>Cell size (mm)<input id="hm-cell" type="number" min="0.5" max="10" step="0.5" value="${esc(String(c.cell_mm))}" aria-label="Cell size in millimetres"></label>
      <button class="primary" id="hm-apply">Update heatmap</button>
      <span class="small muted" style="align-self:center">Read-only preview. No board file is changed.</span>
    </div></div>${resultHtml(c, key)}`;
}

export function bindHeatmap() {
  const c = C.S.heat;
  const key = String(c.cell_mm);
  const apply = () => {
    const el = $("#hm-cell") as HTMLInputElement | null;
    const v = Number(el ? el.value : c.cell_mm);
    c.cell_mm = isFinite(v) && v > 0 ? v : DEFAULT_CELL;
    c.key = "";
    C.render();
  };
  $("#hm-apply")?.addEventListener("click", apply);
  $("#hm-cell")?.addEventListener("keydown", (e) => { if ((e as KeyboardEvent).key === "Enter") apply(); });
  if (c.loading || c.key === key) return;
  c.loading = true;
  c.error = "";
  apiGet(`/api/jobs/${C.S.jobId}/congestion?cell_mm=${encodeURIComponent(String(c.cell_mm))}`)
    .then((r) => { c.data = r.congestion; c.key = key; })
    .catch((e: any) => { c.error = e.message; c.data = null; c.key = key; toast(e.message, true); })
    .finally(() => { c.loading = false; if (C.S.view === "heatmap") C.render(); });
}
