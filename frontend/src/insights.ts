/* Insights & documentation views (F16/F26/F27/F29/F49/F50) plus the local
   manufacturer profile manager. Read-only except explicit profile save/delete. */
import "./p2.css";
import { apiGet, apiPost, apiDelete, esc, num, toast } from "./api";

export interface InsCtx { S: any; render: () => void; }
let C: InsCtx;

const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];

const TABS: [string, string][] = [
  ["search", "Search"],
  ["review", "Design review"],
  ["docs", "Documentation"],
  ["benchmark", "Benchmark"],
  ["passport", "Passport"],
  ["profiles", "Fab profiles"],
];

export function initInsights(ctx: InsCtx) {
  C = ctx;
  C.S.ins = C.S.ins || { tab: "review", cache: {}, loading: {}, errors: {}, query: "" };
}

function key(tab: string) { return `${C.S.jobId}:${tab}`; }
function cache(tab: string) { return C.S.ins.cache[key(tab)]; }
function loading(tab: string) { return !!C.S.ins.loading[key(tab)]; }
function error(tab: string) { return C.S.ins.errors[key(tab)] || ""; }

function pretty(v: any): string {
  return `<pre class="tk-json">${esc(JSON.stringify(v, null, 2))}</pre>`;
}

function bulletList(items: any[]): string {
  return `<ul class="small" style="margin:6px 0 0 16px">${(items || []).map((x: any) => `<li>${esc(typeof x === "string" ? x : JSON.stringify(x))}</li>`).join("")}</ul>`;
}

function factsAndList(d: any): string {
  if (!d) return "";
  const suggestions = d.suggestions || [];
  const missing = d.missing_evidence || [];
  const limits = d.limits || [];
  return `
    <div class="card"><h2>Facts</h2>${bulletList(d.facts || [])}</div>
    <div class="card"><h2>Inferences <span class="muted small">(advisory)</span></h2>${(d.inferences || []).length ? bulletList(d.inferences) : `<p class="muted small">No inferences.</p>`}</div>
    <div class="card"><h2>Suggested fixes</h2>${suggestions.length ? `<div class="p2-tablewrap"><table><tr><th>Finding</th><th>Title</th><th>Suggested fix</th><th>Tier</th></tr>${suggestions.map((s: any) => `<tr><td class="mono">${esc(s.finding_id)}</td><td>${esc(s.title)}</td><td>${esc(s.suggested_fix)}</td><td>${esc(s.repair_tier)}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No suggested fixes recorded.</p>`}</div>
    <div class="card"><h2>Missing evidence</h2>${missing.length ? bulletList(missing) : `<p class="muted small">No gaps recorded.</p>`}</div>
    <div class="card"><h2>Limits</h2>${bulletList(limits)}</div>`;
}

function benchmarkHtml(b: any): string {
  const m = b.metrics || {};
  const rows = Object.entries(m).map(([k, v]: any) => `<tr><td class="mono">${esc(k)}</td><td class="mono">${esc(typeof v === "object" ? JSON.stringify(v) : num(v, 4) || String(v ?? ""))}</td></tr>`).join("");
  const formulas = b.formulas || {};
  return `<div class="card"><h2>Metrics</h2><div class="p2-tablewrap"><table><tr><th>Metric</th><th>Value</th></tr>${rows}</table></div>
    <p class="small muted" style="margin-top:8px">${esc(b.note || "")}</p></div>
    <div class="card"><h2>Formulas</h2>${Object.keys(formulas).length ? `<div class="p2-tablewrap"><table><tr><th>Metric</th><th>Formula</th></tr>${Object.entries(formulas).map(([k, v]: any) => `<tr><td class="mono">${esc(k)}</td><td>${esc(v)}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No formulas supplied.</p>`}</div>`;
}

function passportHtml(p: any): string {
  return `<div class="card"><div class="p2-ad-head"><h2>Digital engineering passport</h2><span class="badge b-${p.results?.gate === "HOLD" ? "FAIL" : "WARNING"}">${esc(p.results?.gate || "PENDING")}</span></div>
    <p class="small muted">Revision-oriented evidence record. It records checks and approvals; it is not a fabrication guarantee.</p>${pretty(p)}</div>`;
}

function profilesHtml(): string {
  const st = C.S.ins.profiles;
  if (!st) return `<div class="card p2-skeleton"><div></div><div></div><div></div></div>`;
  if (st.error) return `<div class="card"><p class="p2-err">${esc(st.error)}</p></div>`;
  const builtIn: string[] = st.built_in || [];
  const mfr: Record<string, any> = st.manufacturers || {};
  const rows = Object.keys(mfr).sort().map((name) => `<tr>
    <td><b>${esc(name)}</b>${builtIn.includes(name) ? ` <span class="badge b-PASS">built-in</span>` : ` <span class="badge b-WARNING">custom</span>`}</td>
    <td>${esc(mfr[name].name || "")}</td><td class="mono">${esc(mfr[name].version || "")}</td>
    <td class="mono small">${esc(num(mfr[name].min_track))} / ${esc(num(mfr[name].min_clearance))} / ${esc(num(mfr[name].min_drill))}</td>
    <td class="small">${esc(String(mfr[name].source || mfr[name].source_url || "user-supplied"))}<div class="muted">${esc(String(mfr[name].source_date || mfr[name].revision || ""))}</div></td>
    <td>${builtIn.includes(name) ? `<span class="muted small">protected</span>` : `<button class="ghost small" data-delprofile="${esc(name)}">Delete</button>`}</td></tr>`).join("");
  return `
    <div class="card"><h2>Manufacturer profiles</h2>
      <p class="small muted" style="margin-top:-4px">F16 local profile manager. Built-in limits carry a source and date per profile (also field_sources in the JSON), and cannot be overwritten or deleted. Conservative or inherited values are marked in source_notes and field_sources. Custom profiles store source/revision with their limits.</p>
      <div class="p2-tablewrap"><table><tr><th>Key</th><th>Name</th><th>Version</th><th>track / clearance / drill (mm)</th><th>Source / date</th><th></th></tr>${rows}</table></div>
      <details class="small muted" style="margin-top:8px"><summary style="cursor:pointer">Built-in profile source notes</summary><ul style="margin:6px 0 0 16px">${Object.keys(mfr).filter((n) => builtIn.includes(n)).map((n) => `<li><b>${esc(n)}</b>: ${esc(mfr[n].source_notes || mfr[n].source || "no source note")}</li>`).join("")}</ul></details>
    </div>
    <div class="card"><h2>Add or update a custom profile</h2>
      <form id="prof-form" class="tk-form">
        <label class="field">Profile key<input id="prof-name" placeholder="my-fab-2layer" required /></label>
        <label class="field">Limits (JSON)<textarea id="prof-json" rows="9">${esc(JSON.stringify({ name: "My fab 2-layer", version: "2026.1", max_layers: 2, min_track: 0.15, min_clearance: 0.15, min_drill: 0.3, min_annular: 0.13, min_hole_to_hole: 0.25, edge_clearance: 0.3, min_silk_width: 0.15, min_mask_sliver: 0.1, source: "local/custom", revision: "v1" }, null, 2))}</textarea></label>
        <button class="primary small" type="submit">Save profile</button>
      </form>
      <p class="small muted">Custom limits must include a source/revision reference. Missing limits stay missing; they are not guessed.</p>
    </div>`;
}

function bodyHtml(tab: string): string {
  if (tab === "profiles") return profilesHtml();
  const err = error(tab);
  if (err) return `<div class="card"><p class="p2-err">${esc(err)}</p></div>`;
  if (loading(tab) || !cache(tab)) return `<div class="card p2-skeleton"><div></div><div></div><div></div></div>`;
  const d = cache(tab);
  if (tab === "search") {
    const res = d.results || [];
    return `<div class="card"><h2>Search the open run</h2>
      <p class="small muted" style="margin-top:-4px">Deterministic local search over findings, nets, footprints, tracks, vias and symbols. No model or network call is used.</p>
      <form id="ins-search" class="tk-form row-narrow"><input id="ins-q" placeholder="e.g. GND, R1, clearance, U1" value="${esc(C.S.ins.query)}" /><button class="primary small" type="submit">Search</button></form></div>
      <div class="card"><h2>Results <span class="muted small">${res.length}</span></h2>
      ${res.length ? `<div class="p2-tablewrap"><table><tr><th>Type</th><th>Title</th><th>State</th><th>Refs</th></tr>${res.map((r: any) => `<tr><td>${esc(r.type)}</td><td>${esc(r.title)}</td><td>${esc(r.state || "")}</td><td class="mono small">${esc(Object.entries(r.refs || {}).map(([k, v]: any) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(", "))}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No matches. Enter a query above.</p>`}</div>`;
  }
  if (tab === "review") return factsAndList(d.review || d);
  if (tab === "docs") return `<div class="card"><div class="p2-ad-head"><h2>Generated documentation</h2><span class="badge b-WARNING">Markdown</span></div>
      <p class="small muted">Design notes, net/component tables, BOM summary, coverage, repairs, test plan and limitations generated from the open run.</p>
      <pre class="tk-json">${esc(d.markdown || "")}</pre></div>`;
  if (tab === "benchmark") return benchmarkHtml(d.benchmark || d);
  if (tab === "passport") return passportHtml(d.passport || d);
  return pretty(d);
}

export function insightsView(): string {
  const ins = C.S.ins;
  const tabs = TABS.map(([id, label]) => `<button class="ins-tab ${ins.tab === id ? "active" : ""}" data-instab="${id}">${esc(label)}</button>`).join("");
  return `<h1>Insights &amp; documentation</h1>
    <p class="sub">Local search, structured design review, generated documentation, transparent benchmark metrics and the revision passport. All deterministic and offline.</p>
    <div class="ins-tabs" role="tablist">${tabs}</div>
    ${bodyHtml(ins.tab)}`;
}

async function loadTab(tab: string, force = false) {
  const ins = C.S.ins;
  if (tab === "profiles") {
    if ((ins.profiles && !force) || ins.profilesLoading) return;
    ins.profilesLoading = true;
    try {
      const d = await apiGet("/api/manufacturer-profiles");
      ins.profiles = { manufacturers: d.manufacturers || {}, built_in: d.built_in || [] };
    } catch (e: any) { ins.profiles = { manufacturers: {}, built_in: [], error: e.message }; }
    ins.profilesLoading = false;
    C.render();
    return;
  }
  const k = key(tab);
  if (!force && (cache(tab) || loading(tab))) return;
  ins.loading[k] = true; ins.errors[k] = "";
  C.render();
  const jid = C.S.jobId;
  try {
    if (tab === "search") {
      const q = encodeURIComponent(ins.query || "");
      ins.cache[k] = q ? await apiGet(`/api/jobs/${jid}/search?q=${q}`) : { query: "", results: [] };
    } else if (tab === "review") ins.cache[k] = await apiGet(`/api/jobs/${jid}/review`);
    else if (tab === "docs") ins.cache[k] = await apiGet(`/api/jobs/${jid}/documentation?format=json`);
    else if (tab === "benchmark") ins.cache[k] = await apiGet(`/api/jobs/${jid}/benchmark`);
    else if (tab === "passport") ins.cache[k] = await apiGet(`/api/jobs/${jid}/passport`);
  } catch (e: any) { ins.errors[k] = e.message; }
  ins.loading[k] = false;
  C.render();
}

export function bindInsights() {
  const ins = C.S.ins;
  $$("[data-instab]").forEach((b) => b.addEventListener("click", () => {
    ins.tab = (b as HTMLElement).dataset.instab!;
    C.render();
  }));
  loadTab(ins.tab);
  $("#ins-search")?.addEventListener("submit", (e) => {
    e.preventDefault();
    ins.query = ($("#ins-q") as HTMLInputElement)?.value || "";
    loadTab("search", true);
  });
  $("#prof-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = ($("#prof-name") as HTMLInputElement)?.value.trim() || "";
    let profile: any;
    try { profile = JSON.parse(($("#prof-json") as HTMLTextAreaElement)?.value || "{}"); }
    catch { toast("Profile limits must be valid JSON.", true); return; }
    if (!name) { toast("Profile key is required.", true); return; }
    if (!String(profile.source || "").trim()) { toast("source/revision evidence is required for custom profiles.", true); return; }
    try {
      await apiPost("/api/manufacturer-profiles", { name, profile });
      toast("Manufacturer profile saved");
      ins.profiles = null;
      await loadTab("profiles", true);
      try { C.S.profiles = await apiGet("/api/profiles"); } catch { /* keep old UI metadata */ }
      C.render();
    } catch (err: any) { toast(err.message, true); }
  });
  $$("[data-delprofile]").forEach((b) => b.addEventListener("click", async () => {
    const name = (b as HTMLElement).dataset.delprofile!;
    try {
      await apiDelete(`/api/manufacturer-profiles/${encodeURIComponent(name)}`);
      toast("Custom profile deleted");
      ins.profiles = null;
      await loadTab("profiles", true);
      try { C.S.profiles = await apiGet("/api/profiles"); } catch { /* keep old UI metadata */ }
      C.render();
    } catch (err: any) { toast(err.message, true); }
  }));
}
