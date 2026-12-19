// Waveform chart and drill map rendering helpers.

export function drawWaveform(canvas: HTMLCanvasElement, wf: any) {
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 640;
  const H = 260;
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  canvas.style.height = H + "px";
  const ctx = canvas.getContext("2d")!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const bg = ctx.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, "#081120");
  bg.addColorStop(1, "#050a13");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);
  const time: number[] = wf.time || [];
  const signals: Record<string, number[]> = wf.signals || {};
  const names = Object.keys(signals);
  if (!time.length || !names.length) {
    ctx.fillStyle = "#8b949e";
    ctx.font = "13px system-ui";
    ctx.fillText("No waveform data", 20, 30);
    return;
  }
  let ymin = Infinity, ymax = -Infinity;
  for (const n of names) for (const v of signals[n]) { if (v < ymin) ymin = v; if (v > ymax) ymax = v; }
  if (ymin === ymax) { ymin -= 1; ymax += 1; }
  const padL = 54, padR = 16, padT = 18, padB = 34;
  const tmin = time[0], tmax = time[time.length - 1] || 1;
  const sx = (t: number) => padL + ((t - tmin) / (tmax - tmin || 1)) * (W - padL - padR);
  const sy = (v: number) => padT + (1 - (v - ymin) / (ymax - ymin)) * (H - padT - padB);
  // grid
  ctx.strokeStyle = "#1c2530";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#8b949e";
  ctx.font = "11px ui-monospace, monospace";
  for (let i = 0; i <= 4; i++) {
    const y = padT + (i / 4) * (H - padT - padB);
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    const val = ymax - (i / 4) * (ymax - ymin);
    ctx.fillText(val.toPrecision(3), 6, y + 4);
  }
  for (let i = 0; i <= 5; i++) {
    const x = padL + (i / 5) * (W - padL - padR);
    ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, H - padB); ctx.stroke();
    const t = tmin + (i / 5) * (tmax - tmin);
    ctx.fillText(t.toPrecision(3), x - 16, H - 12);
  }
  ctx.fillText("time (s)", W / 2 - 24, H - 6);
  const colors = ["#58a6ff", "#3fb950", "#f2cc60", "#bc8cff", "#ff7b72"];
  names.forEach((n, idx) => {
    const col = colors[idx % colors.length];
    const arr = signals[n];
    ctx.strokeStyle = col;
    ctx.lineWidth = 2.2;
    ctx.shadowColor = col;
    ctx.shadowBlur = idx === 0 ? 9 : 3;
    ctx.beginPath();
    for (let i = 0; i < time.length; i++) {
      const x = sx(time[i]);
      const y = sy(arr[i]);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.shadowBlur = 0;
    if (idx === 0) {
      const grad = ctx.createLinearGradient(0, padT, 0, H - padB);
      grad.addColorStop(0, col + "44");
      grad.addColorStop(1, col + "00");
      ctx.beginPath();
      for (let i = 0; i < time.length; i++) {
        const x = sx(time[i]);
        const y = sy(arr[i]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.lineTo(sx(time[time.length - 1]), H - padB);
      ctx.lineTo(sx(time[0]), H - padB);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();
    }
    ctx.fillStyle = colors[idx % colors.length];
    ctx.fillRect(padL + 8 + idx * 90, 6, 10, 4);
    ctx.fillStyle = "#c9d4df";
    ctx.font = "11px ui-monospace, monospace";
    ctx.fillText(n, padL + 22 + idx * 90, 12);
  });
}

export function drawDrillMap(canvas: HTMLCanvasElement, ir: any) {
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 640;
  const H = 300;
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  canvas.style.height = H + "px";
  const ctx = canvas.getContext("2d")!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#070e1a";
  ctx.fillRect(0, 0, W, H);
  const b = ir.board;
  const bb = b?.outline_bbox || [0, 0, 40, 30];
  const pad = 30;
  const scale = Math.min((W - pad * 2) / (bb[2] - bb[0] || 1), (H - pad * 2) / (bb[3] - bb[1] || 1));
  const ox = pad + ((W - pad * 2) - (bb[2] - bb[0]) * scale) / 2;
  const oy = pad + ((H - pad * 2) - (bb[3] - bb[1]) * scale) / 2;
  const X = (x: number) => ox + (x - bb[0]) * scale;
  const Y = (y: number) => oy + (y - bb[1]) * scale;
  ctx.strokeStyle = "#3d4652";
  ctx.lineWidth = 1.5;
  ctx.strokeRect(X(bb[0]), Y(bb[1]), (bb[2] - bb[0]) * scale, (bb[3] - bb[1]) * scale);
  const drills: any[] = ir.drills || [];
  for (const d of drills) {
    for (const h of d.hits || []) {
      const r = Math.max(2.5, (h.d / 2) * scale);
      ctx.beginPath();
      ctx.arc(X(h.x), Y(h.y), r, 0, Math.PI * 2);
      ctx.fillStyle = d.plating === "NPTH" ? "#f2cc60" : (d.plating === "PTH" ? "#58a6ff" : "#bc8cff");
      ctx.globalAlpha = 0.85;
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.strokeStyle = "#0a0e13";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }
  ctx.fillStyle = "#8b949e";
  ctx.font = "11px ui-monospace, monospace";
  ctx.fillText("Drill map: blue = PTH, yellow = NPTH, purple = ambiguous plating", 10, 16);
  ctx.fillText("(measured in mm, board outline shown)", 10, H - 8);
}
