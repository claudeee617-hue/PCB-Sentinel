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
  if (["PASS", "OK", "NO_REGRESSION", "NO_FINDINGS", "ANALYTICALLY_ESTIMATED", "MATCHED_SUPPLIED_FIELDS"].includes(state)) return "PASS";
  if (["BLOCKED", "NOT_TESTED", "NOT_APPLICABLE", "LIMITED"].includes(state)) return "BLOCKED";
  return "WARNING";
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
    <details style="margin-top:8px" open><summary class="muted small" style="cursor:pointer">Data</summary>${pretty(d)}</details></div>`;
}

function autoCard(name: string, title: string, url: string, note = ""): string {
  return `<div data-sp-auto data-sp-key="${esc(name)}" data-sp-url="${esc(url)}">${resultHtml(name, title, note)}</div>`;
}

function formCard(name: string, title: string, url: string, defaultJson: any, note: string, button = "Run"): string {
  return `<div class="card"><div class="p2-ad-head"><h2>${esc(title)}</h2></div>
    <p class="small muted" style="margin-top:-4px">${esc(note)}</p>
    <form class="tk-form sp-form" data-sp-form="${esc(name)}" data-sp-url="${esc(url)}">
      <textarea class="sp-json" rows="5">${esc(JSON.stringify(defaultJson, null, 2))}</textarea>
      <button class="primary small" type="submit">${esc(button)}</button>
    </form>
    <div data-sp-out="${esc(name)}"></div></div>`;
}

export function specialistsView(): string {
  const jid = esc(C.S.jobId);
  const runs = (C.S.history || []).filter((j: any) => j.status === "completed");
  const opts = runs.map((j: any) => `<option value="${esc(j.id)}">${esc(j.id)} · ${esc(j.profile)} · ${esc(j.gate || "")}</option>`).join("");
  return `<h1>Specialist analyses</h1>
    <p class="sub">Local deterministic helpers for net intelligence, copper/via/return-path checks, passive testbenches, tolerance corners, thermal stress, datasheet/derating comparison, root-cause suggestions, protocol/boot inspection, power distribution heatmap and regression verification. Estimates are labelled; missing inputs are BLOCKED/NOT_TESTED.</p>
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
      ${formCard("power-on-sequence", "Power-on sequence (F14)", `/api/jobs/${jid}/power-on-sequence`, { sequence: [{ rail: "+5V", voltage_v: 5, delay_ms: 0, ramp_ms: 2 }, { rail: "+3V3", voltage_v: 3.3, delay_ms: 3, ramp_ms: 2 }] }, "Requires declared rail sequence; linear ramp timing only.")}
      ${formCard("thermal-stress", "Thermal stress explorer (F15)", `/api/jobs/${jid}/thermal-stress`, { components: [{ ref: "U1", power_w: 0.5, theta_ja_c_per_w: 50, ambient_c: 25, max_junction_c: 125 }] }, "Requires power, theta_ja and ambient; estimates only, not certification.")}
    </div>
    <h2>Component &amp; protocol review</h2>
    <div class="tk-grid">
      ${formCard("footprint-datasheet", "Footprint-to-datasheet (F24)", `/api/jobs/${jid}/footprint-datasheet`, { R2: { pin_count: 2, pitch_mm: 1.0 } }, "Compares supplied datasheet fields with parsed footprint pads.")}
      ${formCard("derating", "Component derating (F25)", `/api/jobs/${jid}/derating`, { components: [{ ref: "C1", parameter: "voltage", stress: 4.5, rated: 6.3, absolute_max: 10, unit: "V", datasheet_revision: "rev A", page: 2 }] }, "Compares declared stress with supplied ratings and keeps revision/page evidence.")}
      ${autoCard("root-cause", "Root-cause suggestions (F28)", `/api/jobs/${jid}/root-cause`, "Clusters findings and suggests possible causes with supporting evidence; never confirmed.")}
      ${formCard("protocol-audit", "I2C/SPI/UART audit (F33)", `/api/jobs/${jid}/protocol-audit`, {}, "Static topology checks only; runtime is NOT_TESTED.")}
      ${formCard("boot-reset", "Boot &amp; reset analyzer (F34)", `/api/jobs/${jid}/boot-reset`, {}, "Inspects reset/boot nets; MCU requirements checked only when supplied.")}
      <div class="card"><h2>Regression verification (F47)</h2>
        <p class="small muted" style="margin-top:-4px">Compare the open run with a baseline; fixtures are read-only expectations and are never edited.</p>
        <form id="sp-reg" class="tk-form">
          <label class="field">Baseline run<select id="sp-reg-base">${opts || `<option value="">no completed runs</option>`}</select></label>
          <label class="field">Fixtures (JSON array, optional)<textarea id="sp-reg-fx" rows="4">${esc(JSON.stringify([], null, 2))}</textarea></label>
          <button class="primary small" type="submit">Run regression check</button>
        </form>
        <div id="sp-reg-out"></div></div>
    </div>`;
}

function inlineResult(name: string, d: any, err?: string) {
  const el = document.querySelector(`[data-sp-out="${name}"]`) as HTMLElement | null;
  if (!el) return;
  if (err) { el.innerHTML = `<p class="p2-err small">${esc(err)}</p>`; return; }
  el.innerHTML = `<div class="small tk-inline"><span class="badge b-${badgeClass(d.state || "OK")}">${esc(d.state || "OK")}</span> ${esc(d.message || "")}</div>${pretty(d)}`;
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
    else if (el instanceof HTMLElement) el.innerHTML = resultHtml(name, "");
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
