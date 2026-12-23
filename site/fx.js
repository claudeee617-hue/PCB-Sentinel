"use strict";
// Extra motion layer. Everything here stops when "Motion off" is set. Scrolling is never hijacked.
(() => {
const B = window.RUN.board, root = document.documentElement, $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const still = () => root.classList.contains("still");
const fine = matchMedia("(pointer: fine)").matches;
const NS = "http://www.w3.org/2000/svg", [x0, y0, x1, y1] = B.box;
const canvas = (parent, cls) => { const c = document.createElement("canvas"); c.className = cls; c.setAttribute("aria-hidden", "true"); parent.append(c); return c; };
const size = c => {
  const d = Math.min(devicePixelRatio, 1.5), w = c.clientWidth, h = c.clientHeight;
  if (c.width !== Math.round(w * d) || c.height !== Math.round(h * d)) { c.width = Math.round(w * d); c.height = Math.round(h * d); }
  const g = c.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0); return [g, w, h];
};
const onScreen = node => { const s = { on: false }; new IntersectionObserver(([e]) => s.on = e.isIntersecting).observe(node); return s; };

/* headline: words rise out of a clip */
const h1 = $("h1");
h1.setAttribute("aria-label", h1.textContent);
h1.replaceChildren(...h1.textContent.split(" ").flatMap((w, i) => {
  const o = document.createElement("span"), s = document.createElement("span");
  o.className = "word"; o.setAttribute("aria-hidden", "true"); s.textContent = w; s.style.animationDelay = `${i * 90}ms`; o.append(s); return [o, " "];
}));
// A fully clipped element never counts as visible, so watch its parent instead.
$$("h2").forEach(h => {
  h.classList.add("wipe");
  new IntersectionObserver(([e], o) => { if (e.isIntersecting) { h.classList.add("in"); o.disconnect(); } }, { rootMargin: "0px 0px -12% 0px" }).observe(h.parentElement);
});

/* electrons running along the real tracks of the hero board */
const hero = $("#hero-board");
const flow = document.createElementNS(NS, "g"); flow.setAttribute("class", "flow"); hero.append(flow);
for (const t of B.tracks) {
  const l = document.createElementNS(NS, "polyline");
  l.setAttribute("points", t.p.join(" "));
  l.setAttribute("stroke", t.l === "F.Cu" ? "#7df3ff" : "#a5adff");
  l.style.animationDuration = `${1.1 + (t.w < .2 ? .2 : .9)}s`;
  flow.append(l);
}

/* particles fly in and build the board, then break apart as you scroll past */
const stage = $(".stage"), dust = canvas(stage, "dust"), stageSeen = onScreen(stage);
const goals = [];
for (const t of B.tracks) for (let i = 1; i < t.p.length; i++) {
  const [a, b] = [t.p[i - 1], t.p[i]], n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) * 2);
  for (let k = 0; k <= n; k++) goals.push([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n, "#22d3ee"]);
}
for (const p of B.parts) for (const [x, y, w, h] of p.pads) for (let k = 0; k < 9; k++) goals.push([x + (k % 3 - 1) * w / 3, y + (Math.floor(k / 3) - 1) * h / 3, "#fbbf24"]);
for (let x = x0; x <= x1; x += .7) goals.push([x, y0, "#34d399"], [x, y1, "#34d399"]);
for (let y = y0; y <= y1; y += .7) goals.push([x0, y, "#34d399"], [x1, y, "#34d399"]);
const bits = goals.map((g, i) => ({ g, sx: Math.random() * 2 - .5, sy: Math.random() * 2 - .5, d: (i % 97) / 97 * .5, vx: Math.random() - .5, vy: -Math.random() - .2 }));
let born = null, mouse = [-1e4, -1e4];
stage.addEventListener("pointermove", e => { const r = dust.getBoundingClientRect(); mouse = [e.clientX - r.left, e.clientY - r.top]; });
stage.addEventListener("pointerleave", () => mouse = [-1e4, -1e4]);
function drawDust(t) {
  const [g, w, h] = size(dust);
  g.clearRect(0, 0, w, h);
  if (still()) { hero.style.opacity = 1; return; }
  born ??= t;
  const age = (t - born) / 2400, gone = Math.min(1, Math.max(0, scrollY / (innerHeight * .75)));
  hero.style.opacity = Math.min(1, Math.max(0, (age - .75) * 2.5)) * (1 - gone * .85);
  if (age > 1.5 && gone < .02) return;
  const s = hero.getBoundingClientRect(), d = dust.getBoundingClientRect(), m = hero.getScreenCTM();
  if (!m) return;
  for (const b of bits) {
    const p = Math.min(1, Math.max(0, (age - b.d) / .7)), e = 1 - (1 - p) ** 3;
    const tx = m.a * b.g[0] + m.e - d.left, ty = m.d * b.g[1] + m.f - d.top;
    let x = b.sx * s.width + (tx - b.sx * s.width) * e + b.vx * gone * gone * 700;
    let y = b.sy * s.height + (ty - b.sy * s.height) * e + b.vy * gone * gone * 500;
    const dx = x - mouse[0], dy = y - mouse[1], q = Math.hypot(dx, dy);
    if (q < 70 && q > 0) { x += dx / q * (70 - q) * .6; y += dy / q * (70 - q) * .6; }
    g.globalAlpha = gone > 0 ? Math.max(0, 1 - gone * 1.1) : Math.max(0, 1 - Math.max(0, age - 1) * 2);
    g.fillStyle = b.g[2]; g.fillRect(x, y, 2.4, 2.4);
  }
}

/* warp tunnel at the end of the page */
const warp = $("#warp"), sky = canvas(warp, "sky"), warpSeen = onScreen(warp);
const stars = Array.from({ length: 420 }, (_, i) => ({ a: Math.random() * Math.PI * 2, r: .12 + Math.random() * .9, z: Math.random(), c: ["#22d3ee", "#818cf8", "#34d399", "#fbbf24"][i % 7 % 4] }));
let speed = .12, boost = false;
const go = $("#boost"), hold = on => () => boost = on;
go.addEventListener("pointerdown", hold(true)); ["pointerup", "pointerleave", "pointercancel"].forEach(n => go.addEventListener(n, hold(false)));
go.addEventListener("keydown", e => (e.key === " " || e.key === "Enter") && (boost = true)); go.addEventListener("keyup", hold(false));
function drawWarp(dt) {
  const [g, w, h] = size(sky);
  g.fillStyle = still() ? "#060911" : "rgba(6,9,17,.35)"; g.fillRect(0, 0, w, h);
  speed += ((boost && !still() ? 1.3 : .12) - speed) * .05;
  const R = Math.hypot(w, h) * .09;
  for (const s of stars) {
    const before = s.z;
    if (!still()) s.z -= speed * dt;
    if (s.z <= .03) { s.z = 1; continue; }
    const at = z => [w / 2 + Math.cos(s.a) * s.r * R / z, h / 2 + Math.sin(s.a) * s.r * R / z];
    const [a, b] = [at(Math.min(1, before + speed * .06)), at(s.z)];
    g.strokeStyle = s.c; g.globalAlpha = 1 - s.z * .8; g.lineWidth = (1 - s.z) * 3 + .4;
    g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke();
  }
  g.globalAlpha = 1;
}

/* tilt with glare on cards, magnetic buttons, cursor glow, sparks on click */
if (fine) {
  $$(".card").forEach(c => {
    c.addEventListener("pointermove", e => {
      if (still()) return;
      const r = c.getBoundingClientRect(), px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
      c.style.transform = `perspective(700px) rotateX(${(.5 - py) * 16}deg) rotateY(${(px - .5) * 16}deg) translateY(-6px)`;
      c.style.setProperty("--gx", `${px * 100}%`); c.style.setProperty("--gy", `${py * 100}%`);
    });
    c.addEventListener("pointerleave", () => c.style.transform = "");
  });
  $$(".btn.main").forEach(b => {
    b.addEventListener("pointermove", e => {
      if (still()) return;
      const r = b.getBoundingClientRect();
      b.style.translate = `${(e.clientX - r.left - r.width / 2) * .22}px ${(e.clientY - r.top - r.height / 2) * .35}px`;
    });
    b.addEventListener("pointerleave", () => b.style.translate = "");
  });
  addEventListener("pointermove", e => { root.style.setProperty("--mx", `${e.clientX}px`); root.style.setProperty("--my", `${e.clientY}px`); }, { passive: true });
}
const zap = canvas(document.body, "zap"); let sparks = [];
addEventListener("pointerdown", e => {
  if (still()) return;
  for (let i = 0; i < 18; i++) { const a = Math.random() * 7, v = 60 + Math.random() * 220; sparks.push({ x: e.clientX, y: e.clientY, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: 1 }); }
});
function drawZap(dt) {
  const [g, w, h] = size(zap);
  g.clearRect(0, 0, w, h);
  sparks = sparks.filter(s => (s.life -= dt * 2) > 0);
  g.lineWidth = 2; g.strokeStyle = "#7df3ff";
  for (const s of sparks) {
    const px = s.x, py = s.y; s.x += s.vx * dt; s.y += s.vy * dt; s.vy += 260 * dt;
    g.globalAlpha = s.life; g.beginPath(); g.moveTo(px, py); g.lineTo(s.x, s.y); g.stroke();
  }
}

/* page progress drawn as a live trace */
const bar = $("#progress");
const progress = () => bar.style.setProperty("--p", scrollY / Math.max(1, root.scrollHeight - innerHeight));
addEventListener("scroll", progress, { passive: true }); progress();

let last = 0;
requestAnimationFrame(function frame(t) {
  const dt = Math.min(.05, (t - last) / 1000 || .016); last = t;
  if (stageSeen.on || born === null) drawDust(t);
  if (warpSeen.on) drawWarp(dt);
  if (sparks.length || zap.dataset.dirty) { drawZap(dt); zap.dataset.dirty = sparks.length ? "1" : ""; }
  requestAnimationFrame(frame);
});
})();
