/* F19 Panelization planner: read-only preview of boards in a panel with rails,
   spacing, fiducials and tooling holes. Nothing here edits board files. */
import "./p2.css";
import { apiGet, esc, num, toast } from "./api";

export interface PanelCtx { S: any; render: () => void; }
let C: PanelCtx;

const DEFAULTS = { count_x: 2, count_y: 2, rail_mm: 5, gap_mm: 2, max_panel_mm: "", fiducials: true, tooling_holes: true };

export function initPanel(ctx: PanelCtx) {
  C = ctx;
  C.S.panel = C.S.panel || { ...DEFAULTS, data: null, key: "", loading: false, error: "" };
}

const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];

function query(p: any): string {
  const q = new URLSearchParams();
  q.set("count_x", String(p.count_x));
  q.set("count_y", String(p.count_y));
  q.set("rail_mm", String(p.rail_mm));
  q.set("gap_mm", String(p.gap_mm));
  if (p.max_panel_mm !== "" && p.max_panel_mm !== null && p.max_panel_mm !== undefined) q.set("max_panel_mm", String(p.max_panel_mm));
  q.set("fiducials", p.fiducials ? "true" : "false");
  q.set("tooling_holes", p.tooling_holes ? "true" : "false");
  return q.toString();
}

function panelSvg(d: any): string {
  const pw = d.panel.width_mm, ph = d.panel.height_mm;
  const pad = Math.max(2, Math.max(pw, ph) * 0.04);
  const boards = d.placements.map((pl: any) =>
    `<rect x="${pl.x}" y="${pl.y}" width="${pl.width_mm}" height="${pl.height_mm}" rx="${Math.min(pl.width_mm, pl.height_mm) * 0.02}" fill="rgba(34,211,238,.10)" stroke="#22d3ee" stroke-width="${Math.max(pw, ph) * 0.004}" />`).join("");
  const fids = d.fiducials.map((f: any) =>
    `<circle cx="${f.x}" cy="${f.y}" r="${f.diameter_mm / 2}" fill="#fbbf24" stroke="#78350f" stroke-width="${Math.max(pw, ph) * 0.002}"><title>${esc(f.location)} fiducial ${esc(num(f.diameter_mm))} mm</title></circle>`).join("");
  const tools = d.tooling_holes.map((t: any) =>
    `<circle cx="${t.x}" cy="${t.y}" r="${t.diameter_mm / 2}" fill="#0b1220" stroke="#94a3b8" stroke-width="${Math.max(pw, ph) * 0.004}"><title>${esc(t.location)} tooling hole ${esc(num(t.diameter_mm))} mm</title></circle>`).join("");
  const labels = d.placements.map((pl: any) =>
    `<text x="${pl.x + pl.width_mm / 2}" y="${pl.y + pl.height_mm / 2}" text-anchor="middle" dominant-baseline="middle" font-size="${Math.min(pl.width_mm, pl.height_mm) * 0.18}" fill="#a5f3fc" font-family="monospace">${esc(pl.index + 1)}</text>`).join("");
  return `<svg viewBox="${-pad} ${-pad} ${pw + 2 * pad} ${ph + 2 * pad}" class="p2-panel-svg" role="img" aria-label="Panel preview, ${esc(num(pw))} by ${esc(num(ph))} millimetres, ${d.panel.boards} boards">
    <rect x="0" y="0" width="${pw}" height="${ph}" rx="${Math.min(pw, ph) * 0.02}" fill="rgba(8,14,26,.7)" stroke="#475569" stroke-width="${Math.max(pw, ph) * 0.004}" />
    ${boards}${labels}${tools}${fids}
  </svg>`;
}

function resultHtml(c: any, key: string): string {
  if (c.error) return `<div class="card"><p class="p2-err">${esc(c.error)}</p></div>`;
  if (c.key !== key || !c.data) return `<div class="card p2-skeleton"><div></div><div></div><div></div></div>`;
  const d = c.data;
  if (d.state === "BLOCKED") {
    return `<div class="card"><div class="p2-ad-head"><h2>Panel preview</h2><span class="badge b-BLOCKED">BLOCKED</span></div><p class="muted">${esc(d.message)}</p></div>`;
  }
  const within = d.within_max_panel === null
    ? `<span class="muted">not set</span>`
    : d.within_max_panel ? `<span class="badge b-PASS">within limit</span>` : `<span class="badge b-FAIL">over limit</span>`;
  const warn = d.warnings.length
    ? `<div class="p2-callout"><b>Warnings</b><ul class="small" style="margin:6px 0 0 16px">${d.warnings.map((w: string) => `<li>${esc(w)}</li>`).join("")}</ul></div>` : "";
  const meta = `<div class="grid p2-stats">
    <div class="stat"><div class="label">Panel size</div><div class="value">${esc(num(d.panel.width_mm, 1))} × ${esc(num(d.panel.height_mm, 1))}</div><div class="meta">mm (rails ${esc(num(d.panel.rail_mm))} mm, gap ${esc(num(d.panel.gap_mm))} mm)</div></div>
    <div class="stat"><div class="label">Boards</div><div class="value">${d.panel.boards}</div><div class="meta">${d.panel.count_x} × ${d.panel.count_y} of ${esc(num(d.board.width_mm, 1))} × ${esc(num(d.board.height_mm, 1))} mm</div></div>
    <div class="stat"><div class="label">Utilization</div><div class="value">${esc(num((d.utilization || 0) * 100, 1))}%</div><div class="meta">board area / panel area</div></div>
    <div class="stat"><div class="label">Max panel</div><div class="value" style="font-size:15px">${within}</div><div class="meta">${d.max_fit ? `fits up to ${d.max_fit.count_x} × ${d.max_fit.count_y}` : "no declared maximum"}</div></div>
  </div>`;
  const placements = `<div class="card"><h2>Placements</h2><div class="p2-tablewrap"><table><tr><th>#</th><th>Row</th><th>Col</th><th>Panel X</th><th>Panel Y</th><th>Offset X</th><th>Offset Y</th></tr>
    ${d.placements.map((pl: any) => `<tr><td>${pl.index + 1}</td><td>${pl.row}</td><td>${pl.col}</td><td class="mono">${esc(num(pl.x, 2))}</td><td class="mono">${esc(num(pl.y, 2))}</td><td class="mono">${esc(num(pl.offset_x, 2))}</td><td class="mono">${esc(num(pl.offset_y, 2))}</td></tr>`).join("")}</table></div>
    <p class="small muted" style="margin-bottom:0">Offsets are translations in the original board coordinates. Original ${d.fiducials.length} fiducial(s) and ${d.tooling_holes.length} tooling hole(s) are shown on the preview.</p></div>`;
  const notes = `<div class="card"><h2>Assumptions</h2><ul class="small muted" style="margin:0 0 0 16px">${d.assumptions.map((a: string) => `<li>${esc(a)}</li>`).join("")}</ul></div>`;
  return `${meta}${warn}<div class="card"><div class="p2-ad-head"><h2>Panel preview</h2><span class="badge b-WARNING">${esc(d.state)}</span></div>${panelSvg(d)}<p class="small muted" style="margin:8px 0 0">${esc(d.message)}</p></div>${placements}${notes}`;
}

export function panelView(): string {
  const S = C.S, c = S.panel;
  const key = query(c);
  return `<h1>Panelization planner</h1><p class="sub">Preview a panel with breakaway rails, board spacing, fiducials and tooling holes. This is a read-only calculation from the parsed board outline; no board, Gerber or drill file is changed.</p>
  <div class="card"><h2>Panel settings</h2>
    <div class="p2-form">
      <label>Columns (X)<input id="pn-cx" type="number" min="1" max="20" value="${esc(c.count_x)}" aria-label="Board columns"></label>
      <label>Rows (Y)<input id="pn-cy" type="number" min="1" max="20" value="${esc(c.count_y)}" aria-label="Board rows"></label>
      <label>Rail width (mm)<input id="pn-rail" type="number" min="0" max="20" step="0.5" value="${esc(c.rail_mm)}" aria-label="Rail width in millimetres"></label>
      <label>Board gap (mm)<input id="pn-gap" type="number" min="0" max="20" step="0.5" value="${esc(c.gap_mm)}" aria-label="Gap between boards in millimetres"></label>
      <label>Max panel (mm, optional)<input id="pn-max" type="number" min="1" max="2000" step="1" placeholder="any" value="${esc(c.max_panel_mm)}" aria-label="Maximum panel dimension in millimetres"></label>
    </div>
    <div class="toolbar">
      <label class="small"><input id="pn-fid" type="checkbox" ${c.fiducials ? "checked" : ""}> Fiducials</label>
      <label class="small"><input id="pn-tool" type="checkbox" ${c.tooling_holes ? "checked" : ""}> Tooling holes</label>
      <button class="primary" id="pn-apply">Update preview</button>
    </div>
  </div>${resultHtml(c, key)}`;
}

function readForm() {
  const c = C.S.panel;
  const val = (id: string, fallback: any) => { const el = $(id) as HTMLInputElement | null; return el ? el.value : fallback; };
  c.count_x = Number(val("#pn-cx", c.count_x));
  c.count_y = Number(val("#pn-cy", c.count_y));
  c.rail_mm = Number(val("#pn-rail", c.rail_mm));
  c.gap_mm = Number(val("#pn-gap", c.gap_mm));
  c.max_panel_mm = val("#pn-max", c.max_panel_mm).trim();
  c.fiducials = !!($("#pn-fid") as HTMLInputElement | null)?.checked;
  c.tooling_holes = !!($("#pn-tool") as HTMLInputElement | null)?.checked;
  c.key = "";
}

export function bindPanel() {
  const c = C.S.panel;
  const key = query(c);
  const apply = () => {
    readForm();
    C.render();
  };
  $("#pn-apply")?.addEventListener("click", apply);
  ["#pn-cx", "#pn-cy", "#pn-rail", "#pn-gap", "#pn-max", "#pn-fid", "#pn-tool"].forEach((id) =>
    $(id)?.addEventListener("change", apply));
  if (c.loading || c.key === key) return;
  c.loading = true;
  c.error = "";
  apiGet(`/api/jobs/${C.S.jobId}/panelization?${key}`)
    .then((r) => { c.data = r.panelization; c.key = key; })
    .catch((e: any) => { c.error = e.message; c.data = null; c.key = key; toast(e.message, true); })
    .finally(() => { c.loading = false; if (C.S.view === "panel") C.render(); });
}
