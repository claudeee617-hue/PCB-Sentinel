"use strict";
(() => {
const R = window.RUN, B = R.board, $ = s => document.querySelector(s), NS = "http://www.w3.org/2000/svg";
const el = (tag, attrs = {}, kids = []) => {
  const svg = /^(svg|g|rect|circle|polyline|text|mask|defs|filter|feGaussianBlur|feColorMatrix)$/.test(tag);
  const n = svg ? document.createElementNS(NS, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...[].concat(kids));
  return n;
};
const BAD = ["FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE"];

/* motion preference */
const reduce = matchMedia("(prefers-reduced-motion: reduce)");
let still = reduce.matches;
const setMotion = () => {
  document.documentElement.classList.toggle("still", still);
  $("#motion").textContent = still ? "Motion off" : "Motion on";
  $("#motion").setAttribute("aria-pressed", String(!still));
};
$("#motion").onclick = () => { still = !still; setMotion(); };
setMotion();

$("#provenance").textContent = `Recorded ${R.profile} run of the sample board, version ${R.version}, KiCad ${R.kicad}. Verdict: ${R.gate}.`;

/* board drawing, in board-file millimetres */
const [x0, y0, x1, y1] = B.box, W = x1 - x0, H = y1 - y0;
const VIEW = `${x0 - 2} ${y0 - 2} ${W + 4} ${H + 4}`;
const base = fill => el("rect", { x: x0, y: y0, width: W, height: H, rx: 1.2, fill });
const tracks = (layer, color) => B.tracks.filter(t => t.l === layer).map(t =>
  el("polyline", { points: t.p.join(" "), fill: "none", stroke: color, "stroke-width": t.w, "stroke-linecap": "round", "stroke-linejoin": "round" }));
const pads = (color, holes = "#060911") => B.parts.flatMap(p => p.pads.flatMap(([x, y, w, h, th, d]) => th
  ? [el("circle", { cx: x, cy: y, r: w / 2, fill: color }), el("circle", { cx: x, cy: y, r: d / 2, fill: holes })]
  : [el("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: .2, fill: color })]));
const vias = color => B.vias.flatMap(([x, y, s, d]) => [el("circle", { cx: x, cy: y, r: s / 2, fill: color }), el("circle", { cx: x, cy: y, r: d / 2.4, fill: "#060911" })]);
const labels = () => B.parts.map(p => {
  const t = el("text", { x: p.x, y: p.y - 2, "text-anchor": "middle", fill: "#eef4ff", "font-size": 1.7, "font-family": "Inter,sans-serif" });
  t.textContent = p.ref; return t;
});
const marker = (f, pulse) => [
  el("circle", { class: "mk", cx: f.x, cy: f.y, r: 1.3, stroke: `var(--${f.state})` }),
  ...(pulse ? [el("circle", { class: "mk pulse", cx: f.x, cy: f.y, r: 1.3, stroke: `var(--${f.state})` })] : [])];
const placed = R.findings.filter(f => "x" in f && f.x >= x0 - 1 && f.x <= x1 + 1 && f.y >= y0 - 1 && f.y <= y1 + 1);
const spots = [...new Map(placed.map(f => [`${Math.round(f.x)},${Math.round(f.y)}`, f])).values()];
const soldermask = () => [base("#1d4a38"), ...tracks("F.Cu", "#2f6148"), ...pads("#c9ced8"), ...vias("#b99a45"), ...labels()];
const xrayView = () => [base("#06121f"), ...tracks("B.Cu", "#818cf8"), ...tracks("F.Cu", "#22d3ee"), ...pads("#7ddff0"), ...vias("#fbbf24"), ...labels()];

/* 1. liquid lens */
const hero = $("#hero-board");
hero.setAttribute("viewBox", VIEW);
const blobs = Array.from({ length: 6 }, (_, i) => el("circle", { r: 7.5 - i * .9, fill: "#fff" }));
const goo = el("filter", { id: "goo", x: "-50%", y: "-50%", width: "200%", height: "200%" }, [
  el("feGaussianBlur", { stdDeviation: "1.4" }),
  el("feColorMatrix", { values: "1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 22 -9" })]);
const full = el("rect", { x: x0 - 2, y: y0 - 2, width: W + 4, height: H + 4, fill: "#fff", display: "none" });
const mask = el("mask", { id: "lens", maskUnits: "userSpaceOnUse", x: x0 - 2, y: y0 - 2, width: W + 4, height: H + 4 }, [el("g", { filter: "url(#goo)" }, blobs), full]);
hero.append(el("defs", {}, [goo, mask]), el("g", {}, soldermask()),
  el("g", { mask: "url(#lens)" }, [...xrayView(), ...spots.flatMap(f => marker(f, true))]));
let target = [x0 + W * .3, y0 + H * .32], pts = blobs.map(() => [...target]), usedAt = -1e9;
const aim = e => {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(hero.getScreenCTM().inverse());
  target = [p.x, p.y]; usedAt = performance.now();
};
hero.addEventListener("pointermove", aim);
hero.addEventListener("pointerdown", aim);
// Mouse gone: the circle carries on by itself at once. After a touch or a resting mouse it waits a moment.
hero.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") usedAt = -1e9; });
$("#xray").onclick = e => {
  const on = full.getAttribute("display") === "none";
  full.setAttribute("display", on ? "inline" : "none");
  e.currentTarget.setAttribute("aria-pressed", String(on));
  e.currentTarget.textContent = on ? "Hide copper" : "Show all copper";
};

/* 2. replay */
const log = $("#log");
let timers = [];
const row = c => el("li", { style: `--c:var(--${c.state})` }, [el("b", {}, c.state), el("span", {}, [c.name, el("small", {}, c.msg)])]);
const finish = () => { $("#stamp").textContent = R.gate; $("#stamp").className = "done"; };
function play() {
  timers.forEach(clearTimeout); timers = []; log.replaceChildren();
  $("#stamp").textContent = "Running"; $("#stamp").className = "";
  const add = c => { log.append(row(c)); log.scrollTop = log.scrollHeight; };
  if (still) { R.checks.forEach(add); finish(); return; }
  R.checks.forEach((c, i) => timers.push(setTimeout(() => add(c), i * 110)));
  timers.push(setTimeout(finish, R.checks.length * 110 + 200));
}
for (const [s, n] of Object.entries(R.counts)) if (n) $("#tally").append(el("dt", { style: `--c:var(--${s})` }, s), el("dd", {}, String(n)));
$("#replay").onclick = play;
new IntersectionObserver(([e], o) => { if (e.isIntersecting) { play(); o.disconnect(); } }, { threshold: .3 }).observe(log);

/* 3. findings */
const fb = $("#find-board");
fb.setAttribute("viewBox", VIEW);
const hi = el("g");
fb.append(el("g", {}, xrayView()), hi);
const pick = (f, btn) => {
  document.querySelectorAll("#list button").forEach(b => b.removeAttribute("aria-current"));
  btn.setAttribute("aria-current", "true");
  const shown = spots.length && "x" in f && placed.includes(f);
  hi.replaceChildren(...(shown ? marker(f, true) : []));
  $("#why").textContent = (f.why || f.title) + (shown ? "" : " This finding has no single point on the board.");
};
const show = state => {
  const items = R.findings.filter(f => !state || f.state === state);
  $("#list").replaceChildren(...items.map(f => {
    const b = el("button", { type: "button", style: `--c:var(--${f.state})` }, `${f.state}: ${f.title}`);
    b.onclick = () => pick(f, b);
    return el("li", {}, b);
  }));
  const first = items.findIndex(f => placed.includes(f));
  if (items.length) pick(items[Math.max(first, 0)], $("#list").children[Math.max(first, 0)].firstChild);
};
["", ...BAD].forEach(s => {
  const n = R.findings.filter(f => !s || f.state === s).length;
  if (!n) return;
  const b = el("button", { type: "button", class: "btn", "aria-pressed": String(!s) }, `${s || "All"} (${n})`);
  b.onclick = () => { document.querySelectorAll(".filters button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); show(s); };
  $(".filters").append(b);
});
show("");

/* 4. flip cards */
const cats = new Map();
R.checks.forEach(c => cats.set(c.cat, [...(cats.get(c.cat) || []), c]));
for (const [cat, list] of cats) {
  const name = cat.replace(/_/g, " ").replace(/^./, m => m.toUpperCase()).replace("Pcb", "PCB").replace(/^Cross$/, "Cross-checks");
  const worst = [...BAD, "PASS"].find(s => list.some(c => c.state === s)) || list[0].state;
  const clean = list.filter(c => c.state === "PASS").length;
  const back = el("span", { class: "face back" }, list.map(c => el("span", {}, [el("em", { style: `color:var(--${c.state})` }, c.state), ` ${c.name}`])));
  const card = el("button", { type: "button", class: "card", "aria-pressed": "false", style: `--c:var(--${worst})` }, el("span", {}, [
    el("span", { class: "face" }, [el("h3", {}, name), el("span", {}, `${clean} of ${list.length} passed`), el("em", {}, worst)]), back]));
  back.setAttribute("aria-hidden", "true");
  card.onclick = () => { const on = card.getAttribute("aria-pressed") !== "true"; card.setAttribute("aria-pressed", String(on)); back.setAttribute("aria-hidden", String(!on)); };
  $("#cards").append(card);
}

/* drag with momentum, shared by the stack and the carousel */
function drag(node, move, end) {
  let last = null, v = 0, total = 0;
  node.addEventListener("pointerdown", e => { last = [e.clientX, e.clientY]; v = 0; total = 0; });
  addEventListener("pointermove", e => {
    if (!last) return;
    const dx = e.clientX - last[0], dy = e.clientY - last[1];
    last = [e.clientX, e.clientY]; v = dx; total += Math.abs(dx);
    move(dx, dy);
  });
  const stop = () => { if (last) { last = null; end(v); } };
  addEventListener("pointerup", stop); addEventListener("pointercancel", stop);
  return () => total;
}

/* 5. layer stack */
const layer = (name, kids) => {
  const t = el("text", { x: x0, y: y1 + 2.6 }); t.textContent = name;
  return el("svg", { viewBox: VIEW }, [...kids, t]);
};
const sheet = (stroke, fill) => el("rect", { x: x0, y: y0, width: W, height: H, rx: 1.2, fill, stroke, "stroke-width": .25 });
const layers = [
  layer("Bottom copper", [sheet("#818cf8", "rgba(129,140,248,.10)"), ...tracks("B.Cu", "#818cf8"), ...vias("#818cf8")]),
  layer("Core", [sheet("#3f6b57", "rgba(30,74,56,.85)")]),
  layer("Top copper", [sheet("#22d3ee", "rgba(34,211,238,.08)"), ...tracks("F.Cu", "#22d3ee"), ...pads("#22d3ee"), ...vias("#fbbf24")]),
  layer("Silkscreen", [sheet("rgba(232,238,252,.4)", "none"), ...labels()])];
$("#stack").append(...layers);
let rz = -38, spin = 0;
const pose = () => {
  $("#stack").style.transform = `rotateX(58deg) rotateZ(${rz}deg)`;
  layers.forEach((s, i) => s.style.transform = `translateZ(${(i - 1.5) * $("#gap").value}px)`);
};
$("#gap").oninput = pose;
let stackHeld = false;
$("#orbit").addEventListener("pointerdown", () => { stackHeld = true; });
["pointerup", "pointercancel"].forEach(n => addEventListener(n, () => { stackHeld = false; }));
drag($("#orbit"), dx => { rz += dx * .4; spin = 0; pose(); }, v => { spin = still ? 0 : v * .4; });
$("#orbit").addEventListener("keydown", e => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); rz += e.key === "ArrowLeft" ? -12 : 12; pose(); }
});
pose();

/* 6. carousel */
const shots = [["results", "Results and check map"], ["board", "PCB viewer"], ["viewer3d", "3D viewer"], ["live", "Live run"], ["manufacturing", "Gerber and drill"], ["fabtools", "Fab tools"], ["insights", "Insights and docs"], ["collab", "Reviews and release"], ["reports", "Reports"]];
const N = shots.length, step = 360 / N, ring = $("#ring"), zoom = $("#zoom");
let idx = 0, turn = 0, dragged = () => 0;
const radius = () => ring.offsetWidth / 2 / Math.tan(Math.PI / N) + 24;
const spinTo = () => {
  const r = radius();
  ring.style.transform = `translateZ(${-r}px) rotateY(${turn}deg)`;
  idx = ((Math.round(-turn / step) % N) + N) % N;
  [...ring.children].forEach((b, i) => { b.style.transform = `rotateY(${i * step}deg) translateZ(${r}px)`; b.tabIndex = i === idx ? 0 : -1; });
  $("#caption").textContent = `${shots[idx][1]} (${idx + 1} of ${N})`;
};
shots.forEach(([id, name], i) => {
  const b = el("button", { type: "button", "aria-label": `Enlarge: ${name}` }, el("img", { src: `img/app-${id}.webp`, alt: "", loading: "lazy" }));
  b.onclick = () => {
    if (dragged() > 8) return;
    if (i !== idx) { turn = -i * step; spinTo(); return; }
    zoom.querySelector("img").src = `img/app-${id}.webp`; zoom.querySelector("img").alt = name; zoom.showModal();
  };
  ring.append(b);
});
dragged = drag($("#ring-wrap"), dx => { ring.style.transition = "none"; turn += dx * .25; spinTo(); },
  v => { ring.style.transition = ""; turn = Math.round((turn + (still ? 0 : v * 3)) / step) * step; spinTo(); });
$("#prev").onclick = () => { turn += step; spinTo(); };
$("#next").onclick = () => { turn -= step; spinTo(); };
addEventListener("resize", spinTo);
spinTo();

/* the carousel turns by itself every 5 seconds while it is on screen */
let ringSeen = false, waited = 0, holding = false;
new IntersectionObserver(([e]) => { ringSeen = e.isIntersecting; }, { threshold: .3 }).observe($("#ring-wrap"));
["#ring-wrap", "#prev", "#next"].forEach(sel => $(sel).addEventListener("pointerdown", () => { holding = sel === "#ring-wrap"; waited = 0; }));
["pointerup", "pointercancel"].forEach(n => addEventListener(n, () => { holding = false; }));

/* one animation loop: lens trail, slow turning of the layers, carousel timer, spin decay */
let before = 0;
(function frame(t) {
  const dt = Math.min(100, t - before); before = t;
  if (!still && t - usedAt > 2500) {
    const auto = [x0 + W * (.5 + .3 * Math.sin(t / 2600)), y0 + H * (.5 + .24 * Math.sin(t / 1700))];
    target = target.map((v, i) => v + (auto[i] - v) * .05);
  }
  if (!still && !stackHeld && Math.abs(spin) <= .03) { rz += dt * .006; pose(); }
  if (!still && ringSeen && !holding && !zoom.open) {
    waited += dt;
    if (waited >= 5000) { waited = 0; turn -= step; spinTo(); }
  } else waited = 0;
  pts.forEach((p, i) => {
    const lead = i ? pts[i - 1] : target, k = still ? 1 : .24;
    p[0] += (lead[0] - p[0]) * k; p[1] += (lead[1] - p[1]) * k;
    blobs[i].setAttribute("cx", p[0]); blobs[i].setAttribute("cy", p[1]);
  });
  if (Math.abs(spin) > .03) { rz += spin; spin *= .94; pose(); }
  requestAnimationFrame(frame);
})(0);
})();
