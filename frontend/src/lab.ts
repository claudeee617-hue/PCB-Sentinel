/* Dashboard lab views: net explorer (P1.4), BOM/datasheet assistant (P1.6)
   and interactive 3D board viewer (P1.7). All local, no external libraries. */
import "./p2.css";
import { apiGet, apiPost, esc, num, toast } from "./api";

export interface LabCtx { S: any; render: () => void; }
let C: LabCtx;
const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];

export function initLab(ctx: LabCtx) {
  C = ctx;
  C.S.lab = C.S.lab || { net: "", netCache: {}, netLoading: false, bom: null, bomLoading: false, metaText: JSON.stringify({
    R1: { pin_count: 2, footprint: "R_0603", datasheet_revision: "rev A", page: 1 },
  }, null, 2), v3d: null, v3dLoading: false, v3dError: "", yaw: -0.65, pitch: 0.55, zoom: 1.0, explode: 0, labels: true };
}

function svgPolyline(xs: number[], ys: number[], color: string, w = 2): string {
  if (!xs.length) return "";
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const sx = (v: number) => 8 + ((v - minX) / (maxX - minX || 1)) * 464;
  const sy = (v: number) => 132 - ((v - minY) / (maxY - minY || 1)) * 118;
  const pts = xs.map((x, i) => `${sx(x).toFixed(2)},${sy(ys[i]).toFixed(2)}`).join(" ");
  return `<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/>`;
}

// ------------------------------------------------------------------ Net explorer
export function netExplorerView(): string {
  const lab = C.S.lab;
  const jid = esc(C.S.jobId);
  const boardNets: string[] = ((C.S.ir || {}).board?.nets || []).map(String);
  const cached = lab.netCache[`${C.S.jobId}:${lab.net}`] || lab.netCache[`${C.S.jobId}:`];
  const nets: string[] = (cached?.available_nets || boardNets).slice(0, 400);
  const netOpts = nets.map((n) => `<option value="${esc(n)}" ${n === lab.net ? "selected" : ""}>${esc(n)}</option>`).join("");
  const d = lab.netCache[`${C.S.jobId}:${lab.net}`];
  let body = `<div class="card"><div class="p2-skeleton"><div></div><div></div><div></div></div></div>`;
  if (d && d.state === "NEEDS_NET") body = `<div class="card"><p class="muted">Pick a net above and select "Explore net".</p></div>`;
  else if (d && d.state === "NOT_FOUND") body = `<div class="card"><p class="p2-err">${esc(d.message || "Net not found")}</p></div>`;
  else if (d && d.net) body = netExplorerResult(d);
  return `<h1>Net explorer</h1>
    <p class="sub">Pick one net to see its pads, tracks, vias, zones and schematic pin connections together, highlighted on the board (P1.4).</p>
    <div class="card">
      <form id="ne-form" class="tk-form row-narrow">
        <label class="field">Net name<select id="ne-net" aria-label="Select net to explore"><option value="">choose a net</option>${netOpts}</select></label>
        <label class="field">or type an exact net<input id="ne-net-text" placeholder="${esc(lab.net || "e.g. GND")}" aria-label="Net name" /></label>
        <button class="primary small" type="submit">Explore net</button>
      </form>
      <p class="small muted" style="margin-top:6px">${nets.length} net(s) in this design. Geometry comes from the parsed board IR; schematic connections are ref.pin tags.</p>
      <div id="ne-error" class="p2-err small"></div>
    </div>
    ${body}`;
}

function netExplorerResult(d: any): string {
  const sum = d.summary || {};
  const bbox = d.highlight_bbox || d.board_outline_bbox || [0, 0, 10, 10];
  const [x0, y0, x1, y1] = bbox.map(Number);
  const w = Math.max(x1 - x0, 0.001), h = Math.max(y1 - y0, 0.001);
  const X = (x: number) => (Number(x) - x0).toFixed(3);
  const Y = (y: number) => (y1 - Number(y)).toFixed(3);
  const outlines = d.board_outline_bbox ? `<rect x="${X(d.board_outline_bbox[0])}" y="${Y(d.board_outline_bbox[3])}" width="${(d.board_outline_bbox[2] - d.board_outline_bbox[0]).toFixed(3)}" height="${(d.board_outline_bbox[3] - d.board_outline_bbox[1]).toFixed(3)}" fill="rgba(15,23,42,.45)" stroke="rgba(148,163,184,.5)" stroke-width="${Math.max(w, h) / 220}"/>` : "";
  const zones = (d.zones || []).map((z: any) => {
    const zb = z.bbox || z.outline_bbox || null;
    if (!zb || zb.length < 4) return "";
    return `<rect x="${X(zb[0])}" y="${Y(zb[3])}" width="${(zb[2] - zb[0]).toFixed(3)}" height="${(zb[3] - zb[1]).toFixed(3)}" fill="rgba(52,211,153,.12)" stroke="rgba(52,211,153,.5)" stroke-width="${Math.max(w, h) / 260}" stroke-dasharray="${Math.max(w, h) / 60} ${Math.max(w, h) / 90}"/>`;
  }).join("");
  const tracks = (d.tracks || []).map((t: any) => {
    const pts = (t.pts || []).map((p: any) => `${X(p[0])},${Y(p[1])}`).join(" ");
    const width = Math.max(Number(t.width) || 0.25, Math.max(w, h) / 300);
    return `<polyline points="${pts}" fill="none" stroke="#22d3ee" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="round" opacity=".9"/>`;
  }).join("");
  const pads = (d.pads || []).map((p: any) => `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="${Math.max(w, h) / 90}" fill="#fbbf24" stroke="#06121e" stroke-width="${Math.max(w, h) / 500}"><title>${esc(String(p.ref || ""))}.${esc(String(p.number || ""))}</title></circle>`).join("");
  const vias = (d.vias || []).map((v: any) => `<circle cx="${X(v.x)}" cy="${Y(v.y)}" r="${Math.max(w, h) / 150}" fill="none" stroke="#f472b6" stroke-width="${Math.max(w, h) / 180}"/>`).join("");
  const svg = `<svg viewBox="0 0 ${w} ${h}" class="p2-panel-svg" role="img" aria-label="Board geometry for net ${esc(d.net)}: ${sum.pads} pads, ${sum.tracks} tracks, ${sum.vias} vias, ${sum.zones} zones">
    ${outlines}${zones}${tracks}${pads}${vias}</svg>`;
  const layerRows = Object.entries(sum.layers || {}).map(([k, v]: any) => `<span class="p2-tag">${esc(k)}: ${v}</span>`).join(" ");
  const padRows = (d.pads || []).map((p: any) => `<tr><td><b>${esc(String(p.ref || ""))}</b>.${esc(String(p.number || ""))}</td><td class="mono">${num(p.x, 2)}, ${num(p.y, 2)}</td><td class="small">${esc((p.layers || []).join(", "))}</td></tr>`).join("");
  return `<div class="kpis" style="margin-bottom:12px">
      <div class="stat info"><div class="label">Pads</div><div class="value">${sum.pads}</div></div>
      <div class="stat info"><div class="label">Track length</div><div class="value" style="font-size:20px">${num(sum.track_length_mm, 2)}<span style="font-size:12px"> mm</span></div></div>
      <div class="stat info"><div class="label">Vias</div><div class="value">${sum.vias}</div></div>
      <div class="stat info"><div class="label">Zones</div><div class="value">${sum.zones}</div></div>
      <div class="stat info"><div class="label">Schematic pins</div><div class="value">${sum.schematic_pins}</div></div>
    </div>
    <div class="card"><h2>Net ${esc(d.net)} on board</h2>
      <p class="small muted" style="margin-top:-4px">Highlighted geometry for this net only. ${layerRows}</p>
      ${svg}
      <p class="small muted">Cyan = tracks, amber = pads, pink = vias, dashed green = zones. Schematic connections: ${(d.schematic_connections || []).length ? esc(d.schematic_connections.join(", ")) : "none in parsed schematic"}.</p>
    </div>
    <div class="tk-grid">
      <div class="card"><h2>Pads (${(d.pads || []).length})</h2><div class="p2-tablewrap"><table><tr><th>Pin</th><th>Position (mm)</th><th>Layers</th></tr>${padRows || `<tr><td colspan="3" class="muted">No pads for this net.</td></tr>`}</table></div></div>
      <div class="card"><h2>Details</h2><pre class="tk-json">${esc(JSON.stringify({ net: d.net, summary: d.summary, vias: (d.vias || []).slice(0, 30), zones: d.zones, assumptions: d.assumptions }, null, 2))}</pre></div>
    </div>`;
}

export function loadNetExplorer(net?: string) {
  const lab = C.S.lab;
  if (net !== undefined) lab.net = net;
  const key = `${C.S.jobId}:${lab.net}`;
  const url = `/api/jobs/${C.S.jobId}/net-explorer?net=${encodeURIComponent(lab.net || "")}`;
  lab.netLoading = true;
  apiGet(url).then((r) => { lab.netCache[key] = r.net_explorer; }).catch((e) => {
    const err = $("#ne-error"); if (err) err.textContent = e.message;
  }).finally(() => { lab.netLoading = false; if (C.S.view === "netexplorer") C.render(); });
}

export function bindNetExplorer() {
  const lab = C.S.lab;
  const key = `${C.S.jobId}:${lab.net}`;
  if (lab.net && !lab.netCache[key] && !lab.netLoading) loadNetExplorer();
  else if (!lab.net && !lab.netLoading && !Object.keys(lab.netCache).some((k) => k.startsWith(`${C.S.jobId}:`))) loadNetExplorer("");
  $("#ne-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const typed = ($("#ne-net-text") as HTMLInputElement)?.value.trim();
    const picked = ($("#ne-net") as HTMLSelectElement)?.value;
    loadNetExplorer(typed || picked || "");
  });
}

// ------------------------------------------------------------------ BOM assistant
export function bomAssistView(): string {
  const lab = C.S.lab;
  const d = lab.bom;
  let body = `<div class="card"><div class="p2-skeleton"><div></div><div></div><div></div></div></div>`;
  if (d) {
    const issues = d.issues || [];
    const rows = (d.lines || []).map((l: any) => {
      const md = (l.checks || []).flatMap((c: any) => c.fields || []).map((f: any) => `${f.field}: ${f.state === "OK" ? "OK" : "review"}`).join("; ");
      return `<tr><td class="mono">${l.line}</td><td>${esc((l.refs || []).join(", "))}</td><td>${esc(l.qty)}</td><td>${esc(l.value)}</td><td class="small">${esc(l.footprint)}</td><td class="mono small">${esc(l.mpn || "—")}</td><td class="small">${esc(md || "—")}</td><td><span class="badge b-${l.state === "OK" ? "PASS" : "WARNING"}">${esc(l.state)}</span></td></tr>`;
    }).join("");
    body = `<div class="card"><div class="p2-ad-head"><h2>BOM lines (${(d.lines || []).length})</h2><span class="badge b-${d.state === "OK" ? "PASS" : "WARNING"}">${esc(d.state)}</span></div>
      <p class="small" style="margin-top:-4px">${esc(d.message || "")}</p>
      <div class="p2-tablewrap"><table><tr><th>#</th><th>Refs</th><th>Qty</th><th>Value</th><th>Footprint</th><th>MPN</th><th>Metadata check</th><th>State</th></tr>${rows}</table></div></div>
      <div class="card"><h2>Local checks (${issues.length})</h2>
      ${issues.length ? `<ul class="small" style="margin:6px 0 0 16px">${issues.map((x: any) => `<li><span class="badge b-${x.severity === "ERROR" ? "FAIL" : "WARNING"}">${esc(x.severity)}</span> <b>${esc(x.ref || x.refs || "")}</b> ${esc(x.kind)}: ${esc(x.detail)}</li>`).join("")}</ul>` : `<p class="muted small">No BOM/schematic/PCB consistency issues found in the parsed data.</p>`}</div>`;
  }
  return `<h1>BOM &amp; datasheet assistant</h1>
    <p class="sub">Local BOM enrichment from the parsed schematic and PCB, plus comparison with metadata you supply (P1.6). No supplier lookup, no PDF download, no network call.</p>
    ${body}
    <div class="card"><h2>Compare supplied datasheet metadata</h2>
      <p class="small muted" style="margin-top:-4px">JSON keyed by reference or MPN. Supported fields: pin_count, package, footprint, datasheet_revision, page, notes.</p>
      <form id="bom-meta-form" class="tk-form">
        <textarea id="bom-meta-json" rows="9" aria-label="Supplied datasheet metadata JSON">${esc(C.S.lab.metaText || "{}")}</textarea>
        <button class="primary small" type="submit">Run metadata comparison</button>
      </form>
      <div id="bom-meta-err" class="p2-err small"></div>
    </div>`;
}

export function bindBomAssist() {
  const lab = C.S.lab;
  if (!lab.bom && !lab.bomLoading) {
    lab.bomLoading = true;
    apiGet(`/api/jobs/${C.S.jobId}/bom-assistant`).then((r) => { lab.bom = r.bom_assistant; }).catch((e) => {
      const el = $("#bom-meta-err"); if (el) el.textContent = e.message;
    }).finally(() => { lab.bomLoading = false; if (C.S.view === "bom") C.render(); });
  }
  $("#bom-meta-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("#bom-meta-err");
    const txt = ($("#bom-meta-json") as HTMLTextAreaElement)?.value || "{}";
    lab.metaText = txt;
    let metadata: any;
    try { metadata = JSON.parse(txt); } catch { if (err) err.textContent = "Metadata must be valid JSON."; return; }
    try {
      if (err) err.textContent = "";
      const r = await apiPost(`/api/jobs/${C.S.jobId}/bom-assistant`, { metadata });
      lab.bom = r.bom_assistant;
      toast("Datasheet metadata compared");
      C.render();
    } catch (ex: any) { if (err) err.textContent = ex.message; }
  });
}

// ------------------------------------------------------------------ 3D viewer
export function viewer3dView(): string {
  const lab = C.S.lab;
  let body = `<div class="card p2-skeleton"><div></div><div></div><div></div></div>`;
  if (lab.v3dError) body = `<div class="card"><p class="p2-err">${esc(lab.v3dError)}</p></div>`;
  else if (lab.v3d) {
    const d = lab.v3d;
    const comps = d.components || [];
    body = `<div class="card"><div class="p2-ad-head"><h2>Interactive board preview</h2><span class="badge b-${d.state === "ANALYTICALLY_ESTIMATED" ? "PASS" : "WARNING"}">${esc(d.state)}</span></div>
      <p class="small muted" style="margin-top:-4px">${esc(d.message || "")} Drag to rotate, wheel to zoom, arrow keys rotate when the canvas is focused.</p>
      <div class="v3d-controls">
        <button class="ghost small" id="v3d-reset" type="button">Reset view</button>
        <label class="small muted">Explode <input id="v3d-explode" type="range" min="0" max="10" step="0.5" value="${lab.explode}" aria-label="Explode distance" /></label>
        <label class="small muted"><input id="v3d-labels" type="checkbox" ${lab.labels ? "checked" : ""} aria-label="Show reference labels" /> Show labels</label>
      </div>
      <canvas id="v3dcanvas" class="p2-panel-svg" tabindex="0" role="img" aria-label="Interactive 3D board preview with ${comps.length} components. Use mouse drag or arrow keys to rotate."></canvas>
      <div class="p2-legend"><span><i style="background:#0ea5e9"></i>PCB substrate</span><span><i style="background:#22d3ee"></i>Components</span><span><i style="background:#fbbf24"></i>IC / many pins</span><span><i style="background:#f472b6"></i>Bottom side</span></div>
      <p class="small muted">Bounding-box preview built from parsed positions, pad extents and footprint sides. Heights are display estimates; exact STEP/WRL meshes are not rendered.</p>
    </div>
    <div class="card"><h2>Components (${comps.length})</h2>
      <div class="p2-tablewrap"><table><tr><th>Ref</th><th>Value</th><th>Side</th><th>Position (mm)</th><th>Rotation</th><th>Pins</th><th>3D model</th></tr>
      ${comps.map((c: any) => `<tr><td><b>${esc(c.ref)}</b></td><td>${esc(c.value || "")}</td><td>${esc(c.side || "—")}</td><td class="mono small">${num(c.x, 2)}, ${num(c.y, 2)}</td><td>${num(c.rot, 1)}°</td><td>${c.pin_count ?? "—"}</td><td class="small">${(c.models || []).map((m: any) => esc(m.path)).join(", ") || "none"}</td></tr>`).join("")}</table></div>
    </div>`;
  }
  return `<h1>3D viewer</h1>
    <p class="sub">Rotate, zoom and explode the board using parsed component positions and pad extents (P1.7). This is a software visualization, not a mechanical fit or thermal simulation.</p>
    ${body}`;
}

function mount3d() {
  const lab = C.S.lab;
  const canvas = $("#v3dcanvas") as HTMLCanvasElement | null;
  if (!canvas || !lab.v3d) return;
  const d = lab.v3d;
  const comps = d.components || [];
  const bb = d.board?.outline_bbox || [0, 0, 50, 50];
  const [bx0, by0, bx1, by1] = bb.map(Number);
  const boardW = Math.max(bx1 - bx0, 1), boardH = Math.max(by1 - by0, 1), boardT = Number(d.board?.thickness_mm || 1.6);
  const cx0 = (bx0 + bx1) / 2, cy0 = (by0 + by1) / 2;
  const reduce = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function draw() {
    if (!canvas.isConnected) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = Math.max(canvas.clientWidth, 320), H = Math.max(canvas.clientHeight || 420, 320);
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const yaw = lab.yaw, pitch = lab.pitch;
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const maxDim = Math.max(boardW, boardH) * (1 + lab.explode * 0.05);
    const scale = (Math.min(W, H) * 0.72 / maxDim) * lab.zoom;
    type Face = { pts: number[][]; depth: number; fill: string; stroke: string };
    const faces: Face[] = [];
    const labels: { x: number; y: number; z: number; text: string }[] = [];
    const project = (x: number, y: number, z: number): [number, number, number] => {
      const px = (x - cx0), py = (y - cy0);
      const x1 = px * cy - py * sy, y1 = px * sy + py * cy;
      const z2 = z;
      const y2 = y1 * cp - z2 * sp, zr = y1 * sp + z2 * cp;
      return [W / 2 + x1 * scale, H / 2 - zr * scale, y2];
    };
    const addBox = (cx: number, cyb: number, z0: number, z1: number, w: number, h: number, fill: string, stroke: string, label?: string) => {
      const hw = w / 2, hh = h / 2;
      const corners: [number, number, number][] = [
        [cx - hw, cyb - hh, z0], [cx + hw, cyb - hh, z0], [cx + hw, cyb + hh, z0], [cx - hw, cyb + hh, z0],
        [cx - hw, cyb - hh, z1], [cx + hw, cyb - hh, z1], [cx + hw, cyb + hh, z1], [cx - hw, cyb + hh, z1],
      ];
      const pr = corners.map((c) => project(c[0], c[1], c[2]));
      const quads = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]];
      for (const q of quads) {
        const pts = q.map((i) => [pr[i][0], pr[i][1]]);
        const depth = q.reduce((s, i) => s + pr[i][2], 0) / 4;
        faces.push({ pts, depth, fill, stroke });
      }
      if (label) {
        const [lx, ly, lz] = project(cx, cyb, z1 + 0.4);
        labels.push({ x: lx, y: ly, z: lz, text: label });
      }
    };
    addBox(cx0, cy0, -boardT / 2, boardT / 2, boardW, boardH, "rgba(14,116,144,.55)", "rgba(34,211,238,.55)");
    for (const c of comps) {
      if (typeof c.x !== "number" || typeof c.y !== "number") continue;
      const box = c.bbox_mm || [c.x - 1, c.y - 1, 2, 2];
      const w = Number(box[2]) || 2, h = Number(box[3]) || 2;
      const bottom = String(c.side || "").toLowerCase().includes("bot") || String(c.side || "").toLowerCase() === "b.cu";
      const height = Number(c.height_mm) || 0.6;
      const gap = (boardT / 2) + (lab.explode * (bottom ? -0.9 : 0.9)) + (bottom ? -height : 0);
      const z0 = bottom ? gap - height : gap;
      const z1 = bottom ? gap : gap + height;
      const isIc = (c.pin_count || 0) >= 5 || /^U\d/i.test(String(c.ref || ""));
      const fill = bottom ? "rgba(244,114,182,.65)" : (isIc ? "rgba(251,191,36,.75)" : "rgba(34,211,238,.7)");
      const stroke = bottom ? "rgba(253,164,175,.9)" : (isIc ? "rgba(253,224,71,.95)" : "rgba(165,243,252,.95)");
      addBox(c.x, c.y, z0, z1, w, h, fill, stroke, lab.labels ? String(c.ref || "") : undefined);
    }
    faces.sort((a, b) => b.depth - a.depth);
    for (const f of faces) {
      ctx.beginPath();
      f.pts.forEach((p, i) => { if (i === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]); });
      ctx.closePath();
      ctx.fillStyle = f.fill; ctx.fill();
      ctx.strokeStyle = f.stroke; ctx.lineWidth = 1; ctx.stroke();
    }
    if (lab.labels) {
      ctx.font = "600 11px ui-monospace, monospace";
      ctx.textAlign = "center";
      for (const l of labels) {
        ctx.fillStyle = "rgba(6,18,30,.8)";
        ctx.fillText(l.text, l.x + 1, l.y + 1);
        ctx.fillStyle = "#e8eefc";
        ctx.fillText(l.text, l.x, l.y);
      }
    }
    ctx.fillStyle = "rgba(154,168,194,.8)";
    ctx.font = "11px sans-serif"; ctx.textAlign = "left";
    ctx.fillText(`yaw ${Math.round(yaw * 180 / Math.PI)}° · pitch ${Math.round(pitch * 180 / Math.PI)}° · zoom ${lab.zoom.toFixed(2)}×`, 12, H - 12);
  }
  let drag: { x: number; y: number; yaw: number; pitch: number } | null = null;
  const onDown = (e: PointerEvent) => {
    drag = { x: e.clientX, y: e.clientY, yaw: lab.yaw, pitch: lab.pitch };
    canvas.setPointerCapture(e.pointerId);
  };
  const onMove = (e: PointerEvent) => {
    if (!drag) return;
    lab.yaw = drag.yaw + (e.clientX - drag.x) * 0.01;
    lab.pitch = Math.max(-1.45, Math.min(1.45, drag.pitch + (e.clientY - drag.y) * 0.01));
    draw();
  };
  const onUp = () => { drag = null; };
  const onWheel = (e: WheelEvent) => { e.preventDefault(); lab.zoom = Math.max(0.3, Math.min(5, lab.zoom * (e.deltaY > 0 ? 0.92 : 1.08))); draw(); };
  const onKey = (e: KeyboardEvent) => {
    let handled = true;
    if (e.key === "ArrowLeft") lab.yaw -= 0.12;
    else if (e.key === "ArrowRight") lab.yaw += 0.12;
    else if (e.key === "ArrowUp") lab.pitch = Math.max(-1.45, lab.pitch - 0.1);
    else if (e.key === "ArrowDown") lab.pitch = Math.min(1.45, lab.pitch + 0.1);
    else if (e.key === "+" || e.key === "=") lab.zoom = Math.min(5, lab.zoom * 1.1);
    else if (e.key === "-") lab.zoom = Math.max(0.3, lab.zoom / 1.1);
    else if (e.key === "Home") { lab.yaw = -0.65; lab.pitch = 0.55; lab.zoom = 1; }
    else handled = false;
    if (handled) { e.preventDefault(); draw(); }
  };
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onUp);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  canvas.addEventListener("keydown", onKey);
  $("#v3d-explode")?.addEventListener("input", (e) => { lab.explode = Number((e.target as HTMLInputElement).value) || 0; draw(); });
  $("#v3d-labels")?.addEventListener("change", (e) => { lab.labels = (e.target as HTMLInputElement).checked; draw(); });
  $("#v3d-reset")?.addEventListener("click", () => { lab.yaw = -0.65; lab.pitch = 0.55; lab.zoom = 1; draw(); });
  cleanup3d = () => {
    canvas.removeEventListener("pointerdown", onDown); canvas.removeEventListener("pointermove", onMove);
    canvas.removeEventListener("pointerup", onUp); canvas.removeEventListener("pointercancel", onUp);
    canvas.removeEventListener("wheel", onWheel); canvas.removeEventListener("keydown", onKey);
  };
  const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => draw()) : null;
  ro?.observe(canvas);
  const prevCleanup = cleanup3d;
  cleanup3d = () => { prevCleanup?.(); ro?.disconnect(); };
  draw();
  if (!reduce) requestAnimationFrame(draw);
}

let cleanup3d: (() => void) | null = null;
export function cleanupLab() { cleanup3d?.(); cleanup3d = null; }
export function resizeLab() { if (C?.S?.view === "viewer3d") mount3d(); }

export function bindViewer3d() {
  const lab = C.S.lab;
  if (!lab.v3d && !lab.v3dLoading) {
    lab.v3dLoading = true;
    apiGet(`/api/jobs/${C.S.jobId}/models3d`).then((r) => { lab.v3d = r.models3d; }).catch((e: any) => { lab.v3dError = e.message; })
      .finally(() => { lab.v3dLoading = false; if (C.S.view === "viewer3d") C.render(); });
    return;
  }
  if (lab.v3d) mount3d();
}
