// Lightweight 3D board preview using the parsed board box and 3D model bounding boxes.
// It is an approximation, not a full STEP/WRL mesh viewer.

export interface View3DState { yaw: number; pitch: number; zoom: number; }

export function drawBoard3D(canvas: HTMLCanvasElement, ir: any, st: View3DState) {
  const board = ir?.board;
  if (!board) return;
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 720;
  const H = Math.max(380, Math.min(640, W * 0.62));
  canvas.width = W * dpr; canvas.height = H * dpr; canvas.style.height = H + "px";
  const ctx = canvas.getContext("2d")!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const bg = ctx.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, "#07101e"); bg.addColorStop(1, "#04080f");
  ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);

  const bb = board.outline_bbox || [0, 0, 40, 30];
  const cx = (bb[0] + bb[2]) / 2, cy = (bb[1] + bb[3]) / 2;
  const thickness = Number(board.thickness || 1.6);
  const boxes: any[] = [];
  boxes.push({ ref: "PCB", color: "#2a5f8f", fill: "rgba(42,95,143,.55)", box: [bb[0], bb[1], 0, bb[2], bb[3], thickness] });
  for (const fp of board.footprints || []) {
    for (const m of fp.models || []) {
      if (m.bbox && m.bbox.length === 6) {
        const b = m.bbox;
        // keep boxes near the board only; skip wildly offset model references
        if (b[3] >= bb[0] - 20 && b[0] <= bb[2] + 20 && b[4] >= bb[1] - 20 && b[1] <= bb[3] + 20) {
          boxes.push({ ref: fp.ref, color: fp.side === "B" ? "#7c5cff" : "#3fb8af", fill: fp.side === "B" ? "rgba(124,92,255,.35)" : "rgba(63,184,175,.35)", box: b });
        }
      }
    }
  }

  const cyw = Math.cos(st.yaw), syw = Math.sin(st.yaw);
  const cp = Math.cos(st.pitch), sp = Math.sin(st.pitch);
  const spanX = Math.max(Math.abs(bb[2] - bb[0]), 1), spanY = Math.max(Math.abs(bb[3] - bb[1]), 1);
  const scale = Math.min((W - 80) / (spanX * 1.35), (H - 80) / (spanY * 1.35)) * st.zoom;
  const project = (x: number, y: number, z: number): [number, number, number] => {
    const dx = x - cx, dy = y - cy;
    const rx = dx * cyw - dy * syw;
    const ry = dx * syw + dy * cyw;
    const rz = z - thickness / 2;
    const py = ry * cp - rz * sp;
    const pz = ry * sp + rz * cp;
    return [W / 2 + rx * scale, H / 2 + py * scale, pz];
  };

  // simple depth sort by box center depth (far to near)
  const projected = boxes.map((o) => {
    const b = o.box;
    const pts = [
      [b[0], b[1], b[2]], [b[3], b[1], b[2]], [b[3], b[4], b[2]], [b[0], b[4], b[2]],
      [b[0], b[1], b[5]], [b[3], b[1], b[5]], [b[3], b[4], b[5]], [b[0], b[4], b[5]],
    ].map((p) => project(p[0], p[1], p[2]));
    const depth = pts.reduce((a, p) => a + p[2], 0) / 8;
    return { ...o, pts, depth };
  }).sort((a, b) => a.depth - b.depth);

  const edges = [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
  for (const o of projected) {
    const pts = o.pts;
    // top face, then front/side faces
    for (const face of [[4,5,6,7], [0,1,5,4], [1,2,6,5], [2,3,7,6], [3,0,4,7]]) {
      ctx.beginPath();
      face.forEach((i, n) => { const p = pts[i]; if (n === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]); });
      ctx.closePath();
      ctx.fillStyle = o.fill;
      ctx.fill();
    }
    ctx.strokeStyle = o.color; ctx.lineWidth = 1;
    for (const [a, b] of edges) { ctx.beginPath(); ctx.moveTo(pts[a][0], pts[a][1]); ctx.lineTo(pts[b][0], pts[b][1]); ctx.stroke(); }
    if (o.ref !== "PCB") {
      const c = pts.reduce((acc, p) => [acc[0] + p[0] / 8, acc[1] + p[1] / 8], [0, 0]);
      ctx.fillStyle = "#c7d2e0"; ctx.font = "10px ui-monospace, monospace";
      ctx.fillText(String(o.ref), c[0] + 4, c[1] - 2);
    }
  }
  ctx.fillStyle = "#8b98ad"; ctx.font = "11px ui-monospace, monospace";
  ctx.fillText("Approximate 3D view: board box + model bounding boxes (not exact STEP/WRL geometry)", 10, 16);
  ctx.fillText(`yaw ${(st.yaw * 180 / Math.PI).toFixed(0)} deg  pitch ${(st.pitch * 180 / Math.PI).toFixed(0)} deg  zoom ${st.zoom.toFixed(2)}x`, 10, 32);
}

export function bindBoard3D(canvas: HTMLCanvasElement, ir: any, st: View3DState) {
  let dragging = false, lx = 0, ly = 0;
  const redraw = () => drawBoard3D(canvas, ir, st);
  const down = (e: MouseEvent) => { dragging = true; lx = e.clientX; ly = e.clientY; };
  const move = (e: MouseEvent) => {
    if (!dragging) return;
    st.yaw += (e.clientX - lx) * 0.008;
    st.pitch = Math.max(-1.2, Math.min(1.2, st.pitch + (e.clientY - ly) * 0.008));
    lx = e.clientX; ly = e.clientY; redraw();
  };
  const up = () => { dragging = false; };
  const wheel = (e: WheelEvent) => { e.preventDefault(); st.zoom = Math.max(0.3, Math.min(6, st.zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12))); redraw(); };
  canvas.addEventListener("mousedown", down);
  window.addEventListener("mousemove", move);
  window.addEventListener("mouseup", up);
  canvas.addEventListener("wheel", wheel, { passive: false });
  redraw();
  return () => {
    canvas.removeEventListener("mousedown", down);
    window.removeEventListener("mousemove", move);
    window.removeEventListener("mouseup", up);
    canvas.removeEventListener("wheel", wheel);
  };
}
