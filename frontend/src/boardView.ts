// Interactive 2D PCB viewer with issue overlays, layer toggles and pan/zoom.

export interface BoardState {
  zoom: number;
  panX: number;
  panY: number;
  layers: Record<string, boolean>;
  selectedFindingId: string;
  selectedNet?: string;
}

const LAYER_COLORS: Record<string, string> = {
  "F.Cu": "#e0603a",
  "B.Cu": "#3a8ee0",
  "In1.Cu": "#c9a227",
  "In2.Cu": "#6fbf73",
  "In3.Cu": "#b07fe6",
  "In4.Cu": "#e06fb3",
};

export function findingXY(f: any): { x: number; y: number } | null {
  const r = f.refs || {};
  if (typeof r.x === "number" && typeof r.y === "number") return { x: r.x, y: r.y };
  if (r.items && r.items.length) {
    for (const it of r.items) {
      if (it && typeof it.x === "number" && typeof it.y === "number") return { x: it.x, y: it.y };
    }
  }
  return null;
}

export function mountBoard(
  canvas: HTMLCanvasElement,
  ir: any,
  findings: any[],
  state: BoardState,
  onPick: (finding: any | null) => void
) {
  const board = ir.board;
  if (!board) return () => {};
  const bbox = board.outline_bbox || [0, 0, 40, 30];
  const bw = bbox[2] - bbox[0] || 1;
  const bh = bbox[3] - bbox[1] || 1;
  let W = 0, H = 0, dpr = window.devicePixelRatio || 1;
  let baseScale = 1;

  const markers = findings
    .map((f) => ({ f, p: findingXY(f) }))
    .filter((m) => m.p !== null) as { f: any; p: { x: number; y: number } }[];

  function resize() {
    W = canvas.clientWidth || 720;
    H = Math.max(420, Math.min(720, W * 0.72));
    dpr = window.devicePixelRatio || 1;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    canvas.style.height = H + "px";
  }

  function toScreen(x: number, y: number): [number, number] {
    const cx = (bbox[0] + bbox[2]) / 2, cy = (bbox[1] + bbox[3]) / 2;
    const s = baseScale * state.zoom;
    return [W / 2 + (x - cx) * s + state.panX, H / 2 + (y - cy) * s + state.panY];
  }

  function toWorld(sx: number, sy: number): [number, number] {
    const cx = (bbox[0] + bbox[2]) / 2, cy = (bbox[1] + bbox[3]) / 2;
    const s = baseScale * state.zoom;
    return [cx + (sx - W / 2 - state.panX) / s, cy + (sy - H / 2 - state.panY) / s];
  }

  function draw() {
    resize();
    const ctx = canvas.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#081120");
    bg.addColorStop(1, "#050a13");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);
    // blueprint grid that follows pan
    ctx.strokeStyle = "rgba(148,163,184,0.065)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    const step = 26;
    for (let gx = ((W / 2 + state.panX) % step + step) % step; gx < W; gx += step) { ctx.moveTo(gx, 0); ctx.lineTo(gx, H); }
    for (let gy = ((H / 2 + state.panY) % step + step) % step; gy < H; gy += step) { ctx.moveTo(0, gy); ctx.lineTo(W, gy); }
    ctx.stroke();
    baseScale = Math.min((W - 60) / bw, (H - 60) / bh);
    const s = baseScale * state.zoom;
    const selF = findings.find((f) => f.id === state.selectedFindingId);
    const hiNets = new Set<string>();
    if (state.selectedNet) hiNets.add(state.selectedNet);
    if (selF && selF.refs) {
      for (const k of ["net", "net_a", "net_b"]) if (selF.refs[k] && !String(selF.refs[k]).startsWith("__nonet")) hiNets.add(selF.refs[k]);
      if (Array.isArray(selF.refs.nets)) selF.refs.nets.forEach((n: string) => hiNets.add(n));
    }
    // zones (filled fills) on B.Cu etc.
    for (const z of board.zones || []) {
      if (z.keepout) continue;
      for (const layer of Object.keys(z.filled || {})) {
        if (state.layers[layer] === false) continue;
        for (const poly of z.filled[layer] || []) {
          if (!poly || poly.length < 3) continue;
          ctx.beginPath();
          poly.forEach((p: number[], i: number) => {
            const [x, y] = toScreen(p[0], p[1]);
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          });
          ctx.closePath();
          ctx.fillStyle = (LAYER_COLORS[layer] || "#888") + "22";
          ctx.fill();
        }
      }
    }
    // outline
    ctx.strokeStyle = "#e6edf3";
    ctx.lineWidth = 2;
    for (const e of board.outline || []) {
      const pts = e.pts || [];
      if (pts.length < 2) continue;
      ctx.beginPath();
      pts.forEach((p: number[], i: number) => {
        const [x, y] = toScreen(p[0], p[1]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
    }
    // tracks
    for (const t of board.tracks || []) {
      if (state.layers[t.layer] === false) continue;
      const color = LAYER_COLORS[t.layer] || "#aaaaaa";
      const pts = t.pts || [];
      const hi = hiNets.has(t.net);
      ctx.strokeStyle = color;
      ctx.globalAlpha = nearlyAllHidden(state, t.layer) ? 0.25 : (hi ? 1 : 0.85);
      ctx.shadowColor = hi ? color : "transparent";
      ctx.shadowBlur = hi ? 10 : 0;
      ctx.lineWidth = Math.max(1.2, t.width * s * (hi ? 1.5 : 1));
      ctx.lineCap = "round";
      ctx.beginPath();
      pts.forEach((p: number[], i: number) => {
        const [x, y] = toScreen(p[0], p[1]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.globalAlpha = 1;
    }
    // pads
    for (const p of board.pads || []) {
      const layer = (p.layers || []).find((l: string) => l.endsWith(".Cu")) || "F.Cu";
      const vis = p.layers && (p.layers.includes("*.Cu") || p.layers.includes("F.Cu") && state.layers["F.Cu"] !== false || p.layers.includes("B.Cu") && state.layers["B.Cu"] !== false);
      if (!vis) continue;
      const color = p.layers.includes("*.Cu") ? "#d9d9d9" : (LAYER_COLORS[layer] || "#d9d9d9");
      const [x, y] = toScreen(p.x, p.y);
      const w = Math.max(1.5, p.w * s), h = Math.max(1.5, p.h * s);
      ctx.fillStyle = color;
      ctx.globalAlpha = hiNets.has(p.net) ? 1 : 0.9;
      ctx.beginPath();
      if (p.shape === "circle") ctx.arc(x, y, Math.max(w, h) / 2, 0, Math.PI * 2);
      else if (p.shape === "oval" && Math.abs(p.w - p.h) < 1e-6) ctx.arc(x, y, w / 2, 0, Math.PI * 2);
      else ctx.rect(x - w / 2, y - h / 2, w, h);
      ctx.fill();
      ctx.strokeStyle = "#0a0e13";
      ctx.lineWidth = 0.8;
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
    // vias
    for (const v of board.vias || []) {
      const [x, y] = toScreen(v.x, v.y);
      const r = Math.max(2, (v.size / 2) * s);
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = "#cfcfcf";
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x, y, Math.max(1, (v.drill / 2) * s), 0, Math.PI * 2);
      ctx.fillStyle = "#0a0e13";
      ctx.fill();
    }
    // footprint labels
    ctx.font = "11px ui-monospace, monospace";
    for (const fp of board.footprints || []) {
      const [x, y] = toScreen(fp.x, fp.y);
      ctx.fillStyle = "#8b949e";
      ctx.fillText(fp.ref, x + 5, y - 5);
    }
    // issue markers
    const sevColor: Record<string, string> = { CRITICAL: "#f85149", ERROR: "#ff7b72", WARNING: "#d29922", INFO: "#58a6ff" };
    for (const m of markers) {
      const [x, y] = toScreen(m.p.x, m.p.y);
      if (x < -20 || y < -20 || x > W + 20 || y > H + 20) continue;
      const col = sevColor[m.f.severity] || "#58a6ff";
      const sel = m.f.id === state.selectedFindingId;
      ctx.beginPath();
      ctx.arc(x, y, sel ? 9 : 6, 0, Math.PI * 2);
      ctx.fillStyle = col + "55";
      ctx.fill();
      ctx.strokeStyle = col;
      ctx.lineWidth = sel ? 2.5 : 1.5;
      ctx.stroke();
      if (sel) {
        // pulsing sonar ring on the selected issue
        const phase = (performance.now() % 1100) / 1100;
        ctx.beginPath();
        ctx.arc(x, y, 11 + phase * 16, 0, Math.PI * 2);
        ctx.strokeStyle = col;
        ctx.globalAlpha = (1 - phase) * 0.85;
        ctx.lineWidth = 1.6;
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.beginPath();
        ctx.arc(x, y, 14, 0, Math.PI * 2);
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
    }
    if (hiNets.size) {
      ctx.fillStyle = "#e6edf3";
      ctx.font = "11px ui-monospace, monospace";
      ctx.fillText("Highlighted net(s): " + Array.from(hiNets).join(", "), 10, 16);
    }
  }

  function nearlyAllHidden(st: BoardState, layer: string) {
    return st.layers[layer] === false;
  }

  function hit(sx: number, sy: number) {
    let best: any = null;
    let bestD = 12;
    for (const m of markers) {
      const [x, y] = toScreen(m.p.x, m.p.y);
      const d = Math.hypot(x - sx, y - sy);
      if (d < bestD) { bestD = d; best = m.f; }
    }
    return best;
  }

  let dragging = false;
  let moved = false;
  let lastX = 0, lastY = 0;

  const onWheel = (ev: WheelEvent) => {
    ev.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left, my = ev.clientY - rect.top;
    const [wx, wy] = toWorld(mx, my);
    const factor = ev.deltaY < 0 ? 1.15 : 1 / 1.15;
    state.zoom = Math.max(0.3, Math.min(24, state.zoom * factor));
    const [nx, ny] = toScreen(wx, wy);
    state.panX += mx - nx;
    state.panY += my - ny;
    draw();
  };
  const onDown = (ev: MouseEvent) => {
    dragging = true; moved = false; lastX = ev.clientX; lastY = ev.clientY;
  };
  const onMove = (ev: MouseEvent) => {
    if (!dragging) return;
    const dx = ev.clientX - lastX, dy = ev.clientY - lastY;
    if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
    state.panX += dx; state.panY += dy;
    lastX = ev.clientX; lastY = ev.clientY;
    draw();
  };
  const onUp = (ev: MouseEvent) => {
    if (!dragging) return;
    dragging = false;
    if (!moved) {
      const rect = canvas.getBoundingClientRect();
      const f = hit(ev.clientX - rect.left, ev.clientY - rect.top);
      if (f) onPick(f);
    }
  };
  canvas.addEventListener("wheel", onWheel, { passive: false });
  canvas.addEventListener("mousedown", onDown);
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
  draw();
  let alive = true;
  let raf = 0;
  const tick = () => {
    if (!alive) return;
    const sel = markers.some((m) => m.f.id === state.selectedFindingId);
    if (sel) { draw(); raf = requestAnimationFrame(tick); }
  };
  raf = requestAnimationFrame(tick);
  return () => {
    alive = false;
    cancelAnimationFrame(raf);
    canvas.removeEventListener("wheel", onWheel);
    canvas.removeEventListener("mousedown", onDown);
    window.removeEventListener("mousemove", onMove);
    window.removeEventListener("mouseup", onUp);
  };
}
