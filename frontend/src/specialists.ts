/* Specialist local analyses UI (F01-F05/F08/F11-F15/F24/F25/F28/F33/F34/F44/F47).
   Every result is labelled with its state; missing inputs show BLOCKED/NOT_TESTED. */
import "./p2.css";
import { apiGet, apiPost, esc, toast } from "./api";

export interface SpCtx { S: any; render: () => void; }
let C: SpCtx;
const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];
const k = (name: string) => `${C.S.jobId}:${name}`;

export function initSpecialists(ctx: SpCtx) {
  C = ctx;
  C.S.sp = C.S.sp || { cache: {}, loading: {}, errors: {} };
}

function pretty(v: any): string {
  return `<pre class="tk-json">${esc(JSON.stringify(v, null, 2))}</pre>`;
}

function badgeClass(state: string): string {
  if (["PASS", "OK", "NO_REGRESSION", "NO_FINDINGS", "ANALYTICALLY_ESTIMATED", "SIMULATED", "MATCHED_SUPPLIED_FIELDS"].includes(state)) return "PASS";
  if (["BLOCKED", "NOT_TESTED", "NOT_APPLICABLE", "LIMITED"].includes(state)) return "BLOCKED";
  return "WARNING";
}

const PALETTE = ["#22d3ee", "#818cf8", "#34d399", "#fbbf24", "#f472b6", "#fb923c"];

/** Render inline SVG time-series charts for any simulated/estimated waveforms in a specialist result. */
function chartHtml(title: string, xs: number[], series: { name: string; values: number[] }[], source: string): string {
  const valid = series.filter((s) => s.values.length && s.values.every((v) => Number.isFinite(v)));
  if (!valid.length || xs.length < 2) return "";
  const allY = valid.flatMap((s) => s.values);
  let minY = Math.min(...allY), maxY = Math.max(...allY);
  if (maxY === minY) { maxY += 1; minY -= 1; }
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const sx = (v: number) => 46 + ((v - minX) / (maxX - minX || 1)) * 420;
  const sy = (v: number) => 118 - ((v - minY) / (maxY - minY || 1)) * 96;
  const paths = valid.map((s, i) => {
    const n = Math.min(xs.length, s.values.length);
    const pts = Array.from({ length: n }, (_, j) => `${sx(xs[j]).toFixed(1)},${sy(s.values[j]).toFixed(1)}`).join(" ");
    return `<polyline points="${pts}" fill="none" stroke="${PALETTE[i % PALETTE.length]}" stroke-width="2" stroke-linejoin="round"/>`;
  }).join("");
  const legend = valid.map((s, i) => `<span><i style="display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;background:${PALETTE[i % PALETTE.length]}"></i>${esc(s.name)}</span>`).join("");
  return `<div class="sp-chart" style="margin-top:10px">
    <div class="p2-ad-head"><b class="small">${esc(title)}</b><span class="p2-tag">${esc(source)}</span></div>
    <svg viewBox="0 0 480 140" role="img" aria-label="${esc(title)} waveform chart" style="width:100%;height:auto;display:block;margin-top:4px;background:rgba(6,10,18,.55);border:1px solid var(--border);border-radius:10px">
      <line x1="46" y1="118" x2="466" y2="118" stroke="rgba(148,163,184,.25)" stroke-width="1"/>
      <line x1="46" y1="22" x2="46" y2="118" stroke="rgba(148,163,184,.25)" stroke-width="1"/>
      <text x="4" y="26" fill="#9aa8c2" font-size="9" font-family="monospace">${esc(maxY.toPrecision(4))}</text>
      <text x="4" y="118" fill="#9aa8c2" font-size="9" font-family="monospace">${esc(minY.toPrecision(4))}</text>
      <text x="46" y="134" fill="#9aa8c2" font-size="9" font-family="monospace">${esc(minX.toPrecision(4))}</text>
      <text x="430" y="134" fill="#9aa8c2" font-size="9" font-family="monospace">${esc(maxX.toPrecision(4))}</text>
      ${paths}</svg>
    <div class="p2-legend">${legend}</div></div>`;
}

function vizHtml(d: any): string {
  if (!d || typeof d !== "object") return "";
  const out: string[] = [];
  const pwf = d.simulation?.waveforms;
  if (pwf && Array.isArray(pwf.time_ms) && Array.isArray(pwf.rails)) {
    out.push(chartHtml("Power-on rail transient", pwf.time_ms, pwf.rails.map((r: any) => ({ name: `${r.rail} (${r.voltage_v} V)`, values: r.voltage_v_series || [] })), d.simulation.source === "ngspice" ? "ngspice simulated" : "analytical estimate"));
  }
  for (const n of d.nets || []) {
    const w = n.simulation?.waveforms;
    if (w && Array.isArray(w.time_ms)) out.push(chartHtml(`Reset RC transient: ${n.net}`, w.time_ms, [{ name: "v(reset) V", values: w.v_reset || [] }], n.simulation.source === "ngspice" ? "ngspice simulated" : "analytical estimate"));
  }
  for (const s of d.buses?.I2C?.simulation || []) {
    const w = s.waveforms;
    if (w && Array.isArray(w.time_us)) out.push(chartHtml(`I2C rise time: ${s.net} (${s.rise_time_ns ?? "?"} ns)`, w.time_us, [{ name: "v(bus) V", values: w.v_bus || [] }], s.source === "ngspice" ? "ngspice simulated" : "analytical RC estimate"));
  }
  for (const c of d.components || []) {
    const t = c.transient;
    if (t && Array.isArray(t.time_s)) out.push(chartHtml(`Thermal transient: ${c.ref} (peak ${t.peak_c} °C)`, t.time_s, [{ name: "junction °C", values: t.junction_c || [] }], "lumped RC simulation"));
  }
  return out.join("");
}

function resultHtml(name: string, title: string, note = ""): string {
  const key = k(name);
  const sp = C.S.sp;
  if (sp.errors[key]) return `<div class="card"><h2>${esc(title)}</h2><p class="p2-err">${esc(sp.errors[key])}</p></div>`;
  if (sp.loading[key] || !sp.cache[key]) return `<div class="card"><h2>${esc(title)}</h2><div class="p2-skeleton"><div></div><div></div><div></div></div></div>`;
  const d = sp.cache[key];
  return `<div class="card tk-result"><div class="p2-ad-head"><h2>${esc(title)}</h2><span class="badge b-${badgeClass(d.state || "OK")}">${esc(d.state || "OK")}</span></div>
    ${note ? `<p class="small muted" style="margin-top:-4px">${esc(note)}</p>` : ""}
    ${d.message ? `<p class="small" style="margin-top:6px">${esc(d.message)}</p>` : ""}
    ${d.evidence_type ? `<p class="small muted">Evidence type: ${esc(d.evidence_type)}${d.tested === false ? " · NOT_TESTED" : ""}</p>` : ""}
    ${vizHtml(d)}
    <details style="margin-top:8px"><summary class="muted small" style="cursor:pointer">Show raw data</summary>${pretty(d)}</details></div>`;
}

function autoCard(name: string, title: string, url: string, note = ""): string {
  return `<div data-sp-auto data-sp-key="${esc(name)}" data-sp-url="${esc(url)}" data-sp-title="${esc(title)}" data-sp-note="${esc(note)}">${resultHtml(name, title, note)}</div>`;
}

function formCard(name: string, title: string, url: string, defaultJson: any, note: string, button = "Run"): string {
  return `<div class="card"><div class="p2-ad-head"><h2>${esc(title)}</h2></div>
    <p class="small muted" style="margin-top:-4px">${esc(note)}</p>
    <form class="tk-form sp-form" data-sp-form="${esc(name)}" data-sp-url="${esc(url)}">
      <textarea class="sp-json" rows="5" aria-label="${esc(title)} input JSON">${esc(JSON.stringify(defaultJson, null, 2))}</textarea>
      <button class="primary small" type="submit">${esc(button)}</button>
    </form>
    <div data-sp-out="${esc(name)}"></div></div>`;
}

export function specialistsView(): string {
  const jid = esc(C.S.jobId);
  const runs = (C.S.history || []).filter((j: any) => j.status === "completed");
  const opts = runs.map((j: any) => `<option value="${esc(j.id)}">${esc(j.id)} · ${esc(j.profile)} · ${esc(j.gate || "")}</option>`).join("");
  return `<h1>Specialist analyses</h1>
    <p class="sub">Local analyses with generated testbenches and transient simulation: net intelligence, copper/via/return-path checks, passive testbenches, Monte Carlo, worst-case corners, power-on rail simulation, reset RC transient, I2C rise time, thermal RC transient, datasheet/derating checks, root-cause suggestions, power distribution heatmap and regression verification. ngspice is used when installed; otherwise results are labelled analytical estimates and missing inputs stay BLOCKED/NOT_TESTED.</p>
    <h2>Net &amp; routing intelligence</h2>
    <div class="tk-grid">
      ${autoCard("net-classification", "Net classification (F01)", `/api/jobs/${jid}/net-classification`, "Names, pin types and declared options; low-confidence labels are hints.")}
      ${autoCard("net-criticality", "Net criticality index (F02)", `/api/jobs/${jid}/net-criticality`, "Transparent configurable weights; not a failure probability.")}
      ${formCard("copper-resistance", "Copper path resistance (F03)", `/api/jobs/${jid}/copper-resistance`, { copper_thickness_mm: 0.035, temperature_c: 25, net_currents: {} }, "Requires declared copper thickness; voltage drop also needs declared net currents.")}
      ${autoCard("via-reliability", "Via reliability geometry (F04)", `/api/jobs/${jid}/via-reliability`, "Geometry only; plating quality and lifetime are not inferred.")}
      ${autoCard("return-path", "Return path analyzer (F05)", `/api/jobs/${jid}/return-path`, "Layer changes, via count and zone presence; heuristics only.")}
      ${autoCard("differential-pairs", "Differential pair auditor (F08)", `/api/jobs/${jid}/differential-pairs`, "Needs options.diff_pairs; checks skew, vias and average width.")}
      ${autoCard("power-heatmap", "Power distribution heatmap (F44)", `/api/jobs/${jid}/power-heatmap`, "Qualitative unless net_currents are declared; not a thermal/IR solver.")}
    </div>
    <h2>Simulation &amp; stress</h2>
    <div class="tk-grid">
      ${autoCard("testbench-generator", "Testbench generator (F11)", `/api/jobs/${jid}/testbench-generator`, "Safe passive templates; no uploaded netlist or .control blocks.")}
      ${formCard("monte-carlo", "Monte Carlo (F12)", `/api/jobs/${jid}/monte-carlo`, { samples: 200, seed: 42, distributions: { R: { nominal: 10000, tolerance: 500, distribution: "uniform" }, C: { nominal: 1e-7, tolerance: 1e-8, distribution: "uniform" } } }, "Only declared distributions are sampled; seed and failures are recorded.")}
      ${formCard("worst-case", "Worst-case corners (F13)", `/api/jobs/${jid}/worst-case`, { supply: { min: 4.75, max: 5.25 }, components: { R_tolerance: 0.01, C_tolerance: 0.1 } }, "Analytical corners from declared supply and component tolerances.")}
      ${formCard("power-on-sequence", "Power-on sequence simulation (F14)", `/api/jobs/${jid}/power-on-sequence`, { sequence: [{ rail: "+5V", voltage_v: 5, delay_ms: 0, ramp_ms: 2 }, { rail: "+3V3", voltage_v: 3.3, delay_ms: 3, ramp_ms: 2 }] }, "Declared rail sequence is simulated with generated PWL sources in ngspice when installed (analytical ramp timing fallback).")}
      ${formCard("thermal-stress", "Thermal stress + transient simulation (F15)", `/api/jobs/${jid}/thermal-stress`, { thermal_capacitance_j_per_k: 0.05, transient_time_s: 30, components: [{ ref: "U1", power_w: 0.5, theta_ja_c_per_w: 50, ambient_c: 25, max_junction_c: 125 }] }, "Supplied power/theta/ambient give steady state; added thermal capacitance gives a lumped RC transient curve. Estimate only, not certification.")}
    </div>
    <h2>Component &amp; protocol review</h2>
    <div class="tk-grid">
      ${formCard("footprint-datasheet", "Footprint-to-datasheet (F24)", `/api/jobs/${jid}/footprint-datasheet`, { R2: { pin_count: 2, pitch_mm: 1.0 } }, "Compares supplied datasheet fields with parsed footprint pads.")}
      ${formCard("derating", "Component derating (F25)", `/api/jobs/${jid}/derating`, { components: [{ ref: "C1", parameter: "voltage", stress: 4.5, rated: 6.3, absolute_max: 10, unit: "V", datasheet_revision: "rev A", page: 2 }] }, "Compares declared stress with supplied ratings and keeps revision/page evidence.")}
      ${autoCard("root-cause", "Root-cause suggestions (F28)", `/api/jobs/${jid}/root-cause`, "Clusters findings and suggests possible causes with supporting evidence; never confirmed.")}
      ${formCard("protocol-audit", "I2C/SPI/UART audit + rise-time simulation (F33)", `/api/jobs/${jid}/protocol-audit`, { bus_capacitance_pf: 100, i2c_speed_hz: 100000, i2c_vdd_v: 3.3 }, "Topology checks plus generated I2C RC rise-time simulation (ngspice when installed, analytical fallback). SPI/UART runtime stays NOT_TESTED.")}
      ${formCard("boot-reset", "Boot &amp; reset analyzer + RC transient (F34)", `/api/jobs/${jid}/boot-reset`, {}, "Inspects reset/boot nets and simulates RC reset release from schematic R/C values (ngspice when installed, analytical fallback).")}
      <div class="card"><h2>Regression verification (F47)</h2>
        <p class="small muted" style="margin-top:-4px">Compare the open run with a baseline; fixtures are read-only expectations and are never edited.</p>
        <form id="sp-reg" class="tk-form">
          <label class="field">Baseline run<select id="sp-reg-base">${opts || `<option value="">no completed runs</option>`}</select></label>
          <label class="field">Fixtures (JSON array, optional)<textarea id="sp-reg-fx" aria-label="Regression fixtures JSON" rows="4">${esc(JSON.stringify([], null, 2))}</textarea></label>
          <button class="primary small" type="submit">Run regression check</button>
        </form>
        <div id="sp-reg-out"></div></div>
    </div>`;
}

function inlineResult(name: string, d: any, err?: string) {
  const el = document.querySelector(`[data-sp-out="${name}"]`) as HTMLElement | null;
  if (!el) return;
  if (err) { el.innerHTML = `<p class="p2-err small">${esc(err)}</p>`; return; }
  el.innerHTML = `<div class="small tk-inline"><span class="badge b-${badgeClass(d.state || "OK")}">${esc(d.state || "OK")}</span> ${esc(d.message || "")}</div>${vizHtml(d)}${pretty(d)}`;
}

export function bindSpecialists() {
  const jid = C.S.jobId;
  const load = async (name: string, url: string) => {
    const key = k(name);
    const sp = C.S.sp;
    sp.loading[key] = true; sp.errors[key] = "";
    C.render();
    try { sp.cache[key] = await apiGet(url); }
    catch (e: any) { sp.errors[key] = e.message; }
    sp.loading[key] = false;
    C.render();
  };
  $$("[data-sp-auto]").forEach((el) => {
    const name = (el as HTMLElement).dataset.spKey!;
    const url = (el as HTMLElement).dataset.spUrl!;
    const key = k(name);
    if (!C.S.sp.cache[key] && !C.S.sp.loading[key]) load(name, url);
    else if (el instanceof HTMLElement) el.innerHTML = resultHtml(name, el.dataset.spTitle || "", el.dataset.spNote || "");
  });
  $$("[data-sp-form]").forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = (f as HTMLElement).dataset.spForm!;
    const url = (f as HTMLElement).dataset.spUrl!;
    const txt = (f.querySelector(".sp-json") as HTMLTextAreaElement)?.value || "{}";
    let body: any;
    try { body = JSON.parse(txt); } catch { inlineResult(name, null, "Input must be valid JSON."); return; }
    try {
      const r = await apiPost(url, body);
      const data = r[Object.keys(r)[0]] || r;
      inlineResult(name, data);
    } catch (err: any) { inlineResult(name, null, err.message); }
  }));
  $("#sp-reg")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = $("#sp-reg-out");
    try {
      const baseline_job_id = ($("#sp-reg-base") as HTMLSelectElement)?.value || "";
      let fixtures: any = [];
      try { fixtures = JSON.parse(($("#sp-reg-fx") as HTMLTextAreaElement)?.value || "[]"); }
      catch { if (out) out.innerHTML = `<p class="p2-err small">Fixtures must be valid JSON.</p>`; return; }
      const r = await apiPost(`/api/jobs/${jid}/regression-verification`, { baseline_job_id, fixtures });
      const d = r.regression_verification;
      if (out) out.innerHTML = `<div class="small tk-inline"><span class="badge b-${badgeClass(d.state || "OK")}">${esc(d.state || "")}</span> ${esc(d.message || "")}</div>${pretty(d)}`;
    } catch (err: any) { if (out) out.innerHTML = `<p class="p2-err small">${esc(err.message)}</p>`; }
  });
}
