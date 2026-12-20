/* P2 dashboard: revision Compare, project History and the optional "Ask Sentinel" drawer.
   Everything here is read-only against the engine except the explicit project-management actions
   (rename, retention cleanup, delete, support bundle), each of which asks for confirmation. */
import "./p2.css";
import { apiGet, apiPost, apiDelete, apiPostDownload, saveBlob, esc, toast } from "./api";

export interface P2Ctx {
  S: any;
  render: () => void;
  gateBadge: (g: string) => string;
  badge: (s: string) => string;
  openJob: (jid: string) => Promise<void>;
  openProject: (pid: string) => Promise<void>;
  refreshProjects: () => Promise<void>;
  confirmModal: (msg: string) => Promise<boolean>;
}
let C: P2Ctx;
const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];

const P2_ICONS: Record<string, string> = {
  compare: '<path d="M7 4v13"/><path d="m3 13 4 4 4-4"/><path d="M17 20V7"/><path d="m13 11 4-4 4 4"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v4l3 2"/>',
  spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z"/>',
  send: '<path d="M22 2 11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  arrow: '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
  shield: '<path d="M12 3 5 6v6c0 4 3 6.5 7 9 4-2.5 7-5 7-9V6z"/>',
  download: '<path d="M12 4v11"/><path d="m7 11 5 5 5-5"/><path d="M4 20h16"/>',
};
export const p2Icon = (id: string, size = 16) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P2_ICONS[id] || ""}</svg>`;
export const P2_NAV_ICONS = { compare: P2_ICONS.compare, history: P2_ICONS.history };

export function initP2(ctx: P2Ctx) {
  C = ctx;
  const S = C.S;
  S.cmp = S.cmp || { a: "", b: "", data: null, loading: false, error: "", tab: "new", key: "" };
  S.hist = S.hist || { sel: {}, cleanup: null, keep: 10, age: "", renaming: false };
  S.chat = S.chat || { open: false, status: null, byJob: {}, busy: false, consent: false };
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.chat.open) { S.chat.open = false; mountAssistant(); } });
  mountAssistant();
}

const fmtTime = (t: string) => (t ? t.replace("T", " ").replace("Z", "") : "");
const completedRuns = () => (C.S.history || []).filter((j: any) => j.status === "completed");
const runLabel = (j: any) => `${j.id} · ${j.profile} · ${j.gate || j.status} · ${fmtTime(j.finished_at || j.created_at)}`;
const GATE_ORDER: Record<string, number> = { "": 0, "SOFTWARE CHECKS PASSED": 1, "REVIEW REQUIRED": 2, HOLD: 3 };

// =====================================================================  COMPARE
export function compareView(): string {
  const S = C.S;
  const runs = completedRuns();
  if (runs.length < 2) {
    return `<h1>Compare runs</h1><p class="sub">See exactly what changed between two verification runs of the same project.</p>
    <div class="card p2-empty">
      <div class="p2-empty-ico">${p2Icon("compare", 30)}</div>
      <h3>You need two completed runs</h3>
      <p class="muted">Run verification again after editing the design or applying a repair, then come back here to see new, resolved and worsened findings, coverage changes and the release-gate transition.</p>
      <button class="primary" data-nav="project">Go to Project &amp; run</button>
    </div>`;
  }
  const c = S.cmp;
  if (!c.a || !runs.find((r: any) => r.id === c.a)) c.a = (runs[1] || runs[0]).id;
  if (!c.b || !runs.find((r: any) => r.id === c.b)) c.b = runs[0].id;
  const opt = (sel: string) => runs.map((j: any) => `<option value="${esc(j.id)}" ${sel === j.id ? "selected" : ""}>${esc(runLabel(j))}</option>`).join("");
  const picker = `<div class="card p2-picker">
    <label class="p2-pick"><span class="p2-pick-k">A &middot; baseline</span><select id="cmp-a" aria-label="Baseline run">${opt(c.a)}</select></label>
    <button class="ghost small" id="cmp-swap" title="Swap A and B" aria-label="Swap runs">${p2Icon("compare", 15)}</button>
    <label class="p2-pick"><span class="p2-pick-k">B &middot; candidate</span><select id="cmp-b" aria-label="Candidate run">${opt(c.b)}</select></label>
  </div>`;
  const head = `<h1>Compare runs</h1><p class="sub">Baseline (A) versus candidate (B). Findings are matched by check, title and affected objects - not by random ids - so renumbered findings are not mistaken for new ones.</p>${picker}`;
  if (c.a === c.b) return head + `<div class="card"><p class="muted">Pick two different runs.</p></div>`;
  if (c.error) return head + `<div class="card"><p class="p2-err">${esc(c.error)}</p></div>`;
  const d = c.data;
  if (!d || c.key !== c.a + "|" + c.b) return head + `<div class="card p2-skeleton"><div></div><div></div><div></div></div>`;

  const tr = d.gate_transition, dir = tr.direction, sm0 = d.summary;
  const verdict = dir === "worse" ? ["regress", "Regression", "The release gate got worse."] : dir === "better" ? ["improve", "Improved", "The release gate got better."] : d.regression ? ["regress", "Regression", "Gate unchanged, but new or worsened findings appeared."] : (sm0.resolved || sm0.improved) ? ["improve", "Improving", "Findings were resolved and nothing new or worse appeared. The release gate is unchanged."] : ["same", "No change", "Same release gate and no new, resolved or worsened findings."];
  const sm = d.summary;
  const hero = `<div class="card p2-hero p2-${verdict[0]}">
    <div class="p2-run"><span class="p2-run-k">A &middot; baseline</span>${C.gateBadge(tr.before)}<span class="mono small muted">${esc(d.a.job_id)}</span></div>
    <div class="p2-flow"><span class="p2-flow-line"></span><span class="p2-verdict">${verdict[1]}</span><span class="p2-flow-ico">${p2Icon("arrow", 18)}</span></div>
    <div class="p2-run"><span class="p2-run-k">B &middot; candidate</span>${C.gateBadge(tr.after)}<span class="mono small muted">${esc(d.b.job_id)}</span></div>
    <p class="p2-hero-sub">${esc(verdict[2])}</p>
  </div>`;
  const tile = (cls: string, label: string, n: number, meta: string) => `<div class="stat ${cls}"><div class="label">${label}</div><div class="value" data-count="${n}">${n}</div><div class="meta">${meta}</div></div>`;
  const stats = `<div class="grid p2-stats">${tile("err", "New", sm.new, "appeared in B")}${tile("ok", "Resolved", sm.resolved, "gone in B")}${tile("warn", "Worsened", sm.worsened, "state or margin got worse")}${tile("info", "Improved", sm.improved, "state got better")}${tile("blocked", "Unchanged", sm.unchanged, "still open")}</div>`;

  const miss = d.newly_missing_inputs?.length ? `<div class="p2-callout"><b>Newly missing evidence</b> - these checks produced a result in A but are now BLOCKED / INCONCLUSIVE / NOT_RUN in B (a missing tool is never a pass): ${d.newly_missing_inputs.map((x: string) => `<span class="mono p2-tag">${esc(x)}</span>`).join(" ")}</div>` : "";

  const covRows = Object.entries(d.coverage_change || {}).map(([k, v]: any) => {
    const a = typeof v.before === "number" ? v.before : 0, b = typeof v.after === "number" ? v.after : 0;
    if (a > 1 || b > 1) { // a plain count (e.g. checks ran), not a 0-1 ratio: show numbers, no bar
      return `<div class="p2-cov"><div class="p2-cov-k">${esc(k.replace(/_/g, " "))}</div><div class="small muted">count</div><div class="p2-cov-v mono small">${a} → ${b}${v.delta ? `<span class="p2-delta">${v.delta > 0 ? "+" : ""}${v.delta}</span>` : ""}</div></div>`;
    }
    const delta = v.delta == null ? "" : `<span class="p2-delta ${v.delta > 0 ? "up" : v.delta < 0 ? "down" : ""}">${v.delta > 0 ? "+" : ""}${(v.delta * 100).toFixed(0)} pp</span>`;
    return `<div class="p2-cov"><div class="p2-cov-k">${esc(k.replace(/_/g, " "))}</div><div class="p2-cov-bars"><div class="p2-bar a"><i data-fill="${(a * 100).toFixed(0)}"></i></div><div class="p2-bar b"><i data-fill="${(b * 100).toFixed(0)}"></i></div></div><div class="p2-cov-v mono small">${(a * 100).toFixed(0)}% → ${(b * 100).toFixed(0)}% ${delta}</div></div>`;
  }).join("");
  const cov = covRows ? `<div class="card"><h2>Coverage</h2><p class="small muted" style="margin-top:-6px">Share of eligible items each run could actually check. Higher is better.</p>${covRows}</div>` : "";

  const chg = d.check_state_changes?.length ? `<div class="card"><h2>Check status changes</h2><table><tr><th>Check</th><th>A</th><th></th><th>B</th></tr>${d.check_state_changes.map((x: any) => `<tr><td class="mono">${esc(x.check_id)}</td><td>${C.badge(x.before)}</td><td class="muted">→</td><td>${C.badge(x.after)}</td></tr>`).join("")}</table></div>` : "";

  const lists: Record<string, any[]> = { new: d.new_findings, resolved: d.resolved_findings, worsened: d.worsened_findings, improved: d.improved_findings, unchanged: d.unchanged_findings };
  const tabs = [["new", "New"], ["resolved", "Resolved"], ["worsened", "Worsened"], ["improved", "Improved"], ["unchanged", "Unchanged"]];
  if (!c.tab || !lists[c.tab]?.length) c.tab = (["new", "worsened", "resolved", "improved", "unchanged"].find((k) => lists[k]?.length)) || "new";
  const refs = (f: any) => Object.entries(f.refs || {}).filter(([k, v]) => !["x", "y"].includes(k) && ["string", "number", "boolean"].includes(typeof v)).map(([k, v]) => `${esc(k)}=${esc(String(v))}`).join(" · ");
  const row = (f: any) => `<div class="p2-frow"><span class="p2-sev s-${esc(f.severity)}">${esc(f.severity)}</span><div class="p2-frow-main"><div>${esc(f.title)}</div><div class="small muted">${esc(f.check_name || f.check_id)}${refs(f) ? " · " + refs(f) : ""}</div></div>${C.badge(f.state)}</div>`;
  const wrow = (p: any) => `<div class="p2-frow"><span class="p2-sev s-${esc(p.after.severity)}">${esc(p.after.severity)}</span><div class="p2-frow-main"><div>${esc(p.after.title)}</div><div class="small muted">${esc(p.after.check_name || "")} · ${C.badge(p.before.state)} → ${C.badge(p.after.state)}${p.after.observed != null && p.before.observed != null ? ` · <span class="mono">${esc(p.before.observed)} → ${esc(p.after.observed)} ${esc(p.after.unit || "")}</span> (expected ${esc(p.after.expected)})` : ""}</div></div></div>`;
  const body = (lists[c.tab] || []).map((f) => (f.after ? wrow(f) : row(f))).join("") || `<p class="muted p2-none">Nothing in this category.</p>`;
  const findings = `<div class="card"><div class="p2-tabs" role="tablist">${tabs.map(([id, l]) => `<button role="tab" aria-selected="${c.tab === id}" class="p2-tab ${c.tab === id ? "on" : ""}" data-cmp-tab="${id}">${l}<span>${lists[id]?.length || 0}</span></button>`).join("")}</div>${body}</div>`;
  const foot = `<div class="toolbar"><button class="ghost small" id="cmp-dl">${p2Icon("download", 14)} Download comparison JSON</button><span class="small muted">${esc(d.note)}</span></div>`;
  return head + hero + stats + miss + findings + `<div class="row p2-two">${cov}${chg}</div>` + foot;
}

export async function loadCompare() {
  const c = C.S.cmp;
  if (!c.a || !c.b || c.a === c.b || c.key === c.a + "|" + c.b || c.loading) return;
  c.loading = true; c.error = "";
  const key = c.a + "|" + c.b;
  try {
    c.data = await apiGet(`/api/compare?a=${encodeURIComponent(c.a)}&b=${encodeURIComponent(c.b)}`);
    c.key = key;
    c.tab = ""; // re-pick the most relevant tab for the new pair
  } catch (e: any) { c.error = e.message; c.data = null; }
  c.loading = false;
  if (C.S.view === "compare") C.render();
}

export function bindCompare() {
  const S = C.S, c = S.cmp;
  const sel = (id: string, k: "a" | "b") => $(id)?.addEventListener("change", (e) => { c[k] = (e.target as HTMLSelectElement).value; c.key = ""; C.render(); });
  sel("#cmp-a", "a"); sel("#cmp-b", "b");
  $("#cmp-swap")?.addEventListener("click", () => { [c.a, c.b] = [c.b, c.a]; c.key = ""; C.render(); });
  $$("[data-cmp-tab]").forEach((b) => b.addEventListener("click", () => { c.tab = b.dataset.cmpTab; C.render(); }));
  $("#cmp-dl")?.addEventListener("click", () => saveBlob(new Blob([JSON.stringify(c.data, null, 2)], { type: "application/json" }), `compare-${c.a}-vs-${c.b}.json`));
  loadCompare();
}

// =====================================================================  HISTORY
function trendChart(runs: any[]): string {
  const rs = [...runs].reverse().slice(-24); // oldest -> newest
  if (!rs.length) return "";
  const W = 760, H = 190, pad = { l: 34, r: 10, t: 22, b: 30 };
  const counts = rs.map((j) => j.progress?.finding_counts || {});
  const tot = counts.map((c) => (c.FAIL || 0) + (c.WARNING || 0) + (c.BLOCKED || 0) + (c.INCONCLUSIVE || 0));
  const max = Math.max(4, ...tot);
  const bw = Math.min(46, (W - pad.l - pad.r) / rs.length - 8);
  const step = (W - pad.l - pad.r) / rs.length;
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / max);
  const gateCol: Record<string, string> = { HOLD: "#fb7185", "REVIEW REQUIRED": "#fbbf24", "SOFTWARE CHECKS PASSED": "#34d399" };
  let g = "";
  for (let i = 0; i <= 4; i++) { const v = Math.round((max / 4) * i); g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" class="p2-grid"/><text x="${pad.l - 6}" y="${y(v) + 3}" class="p2-axis" text-anchor="end">${v}</text>`; }
  rs.forEach((j, i) => {
    const c = counts[i], x = pad.l + step * i + (step - bw) / 2;
    let acc = 0;
    const seg = (n: number, col: string) => { if (!n) return ""; const y1 = y(acc + n), y0 = y(acc); acc += n; return `<rect x="${x}" y="${y1}" width="${bw}" height="${Math.max(1, y0 - y1)}" rx="3" fill="${col}" opacity=".9"/>`; };
    const bars = seg(c.FAIL || 0, "#fb7185") + seg(c.WARNING || 0, "#fbbf24") + seg((c.BLOCKED || 0) + (c.INCONCLUSIVE || 0), "#c084fc");
    g += `<g class="p2-bar-g" data-open-job="${esc(j.id)}" tabindex="0" role="button" aria-label="Run ${esc(j.id)}, gate ${esc(j.gate)}, ${tot[i]} open findings"><title>${esc(j.id)} · ${esc(j.gate)} · FAIL ${c.FAIL || 0}, WARNING ${c.WARNING || 0}, BLOCKED/INCONCLUSIVE ${(c.BLOCKED || 0) + (c.INCONCLUSIVE || 0)}</title><rect x="${x - 4}" y="${pad.t - 14}" width="${bw + 8}" height="${H - pad.t - pad.b + 14}" fill="transparent"/>${bars}<circle cx="${x + bw / 2}" cy="${pad.t - 8}" r="4.5" fill="${gateCol[j.gate] || "#8a98b3"}"/><text x="${x + bw / 2}" y="${H - 12}" class="p2-axis" text-anchor="middle">${i + 1}</text></g>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" class="p2-trend" role="img" aria-label="Open findings per run, oldest to newest">${g}</svg>
  <div class="p2-legend"><span><i style="background:#fb7185"></i>FAIL</span><span><i style="background:#fbbf24"></i>WARNING</span><span><i style="background:#c084fc"></i>BLOCKED / INCONCLUSIVE</span><span class="p2-leg-dot"><i style="background:#fb7185"></i>HOLD</span><span class="p2-leg-dot"><i style="background:#fbbf24"></i>REVIEW</span><span class="p2-leg-dot"><i style="background:#34d399"></i>PASSED</span></div>`;
}

export function historyView(): string {
  const S = C.S, h = S.hist, p = S.project;
  if (!p) return `<h1>Project history</h1><p class="sub">Open a project first.</p>`;
  const runs: any[] = S.history || [];
  const sel = Object.keys(h.sel).filter((k) => h.sel[k]);
  const name = h.renaming
    ? `<form id="hist-rename" class="p2-rename"><input id="hist-name" maxlength="120" value="${esc(p.name)}" aria-label="Project name" autofocus/><button class="primary small" type="submit">Save</button><button class="ghost small" type="button" id="hist-rename-cancel">Cancel</button></form>`
    : `<h2 class="p2-pname">${esc(p.name)} <button class="ghost small" id="hist-rename-btn">Rename</button></h2>`;
  const lastGate = runs[0]?.gate || "";
  const trend = runs.some((j) => j.progress?.finding_counts) ? trendChart(runs.filter((j) => j.status === "completed")) : "";
  const rows = runs.map((j: any, i: number) => {
    const c = j.progress?.finding_counts || {};
    const prev = runs.slice(i + 1).find((r: any) => r.status === "completed");
    const active = j.id === S.jobId;
    return `<tr class="${active ? "p2-active" : ""}"><td><input type="checkbox" data-hsel="${esc(j.id)}" ${h.sel[j.id] ? "checked" : ""} aria-label="Select ${esc(j.id)}"></td>
      <td class="mono">${esc(j.id)}${active ? ' <span class="p2-tag">open</span>' : ""}</td><td>${esc(j.profile)}</td><td>${C.gateBadge(j.gate)}</td>
      <td class="mono small"><span class="p2-n e">${c.FAIL || 0}</span><span class="p2-n w">${c.WARNING || 0}</span><span class="p2-n b">${(c.BLOCKED || 0) + (c.INCONCLUSIVE || 0)}</span></td>
      <td class="muted small">${esc(fmtTime(j.finished_at || j.created_at))}</td>
      <td class="p2-actions"><button class="ghost small" data-open-job="${esc(j.id)}">Open</button>${j.status === "completed" && prev ? `<button class="ghost small" data-hcmp="${esc(prev.id)}|${esc(j.id)}">Diff vs previous</button>` : ""}<button class="danger small" data-hdel="${esc(j.id)}" aria-label="Delete ${esc(j.id)}">Delete</button></td></tr>`;
  }).join("") || `<tr><td colspan="7" class="muted">No runs yet.</td></tr>`;
  const cl = h.cleanup;
  const cleanup = `<div class="card"><h2>Retention</h2><p class="small muted" style="margin-top:-6px">Keeps the newest runs per project. Only finished runs are ever removed; reports and bundles of removed runs go with them. Nothing is deleted until you confirm.</p>
    <div class="p2-form"><label>Keep newest<input id="h-keep" type="number" min="0" max="500" value="${h.keep}"></label><label>Older than (days)<input id="h-age" type="number" min="0" placeholder="any" value="${esc(h.age)}"></label><button class="ghost" id="h-preview">Preview</button></div>
    ${cl ? (cl.count ? `<div class="p2-callout">${cl.count} run(s) would be deleted: ${cl.runs.map((r: string) => `<span class="mono p2-tag">${esc(r)}</span>`).join(" ")}<div style="margin-top:10px"><button class="danger" id="h-run-cleanup">Delete these ${cl.count} run(s)</button></div></div>` : `<p class="small muted">Nothing to clean up with these settings.</p>`) : ""}</div>`;
  const exp = `<div class="card"><h2>Export &amp; support</h2><p class="small muted" style="margin-top:-6px">The support bundle contains only the runs you tick (job data and reports). Project source files, environment variables and credentials are never included.</p>
    <div class="toolbar"><a href="/api/projects/${esc(p.id)}/history/export" download="history-${esc(p.id)}.json"><button class="ghost">${p2Icon("download", 14)} Export history JSON</button></a>
    <button class="primary" id="h-support" ${sel.length ? "" : "disabled"}>${p2Icon("shield", 14)} Support bundle (${sel.length} run${sel.length === 1 ? "" : "s"})</button></div></div>`;
  const danger = `<div class="card p2-danger"><h2>Danger zone</h2><p class="small muted" style="margin-top:-6px">Deletes the project, its uploaded ZIP, working copies, every run and all reports. This cannot be undone.</p><button class="danger" id="h-del-project">Delete project</button></div>`;
  return `<h1>Project history</h1><p class="sub">Every verification run for this project, stored locally. Rename, compare, export or clean up - nothing leaves this machine.</p>
  <div class="card p2-proj">${name}<div class="kv small"><div class="k">Project id</div><div class="mono">${esc(p.id)}</div><div class="k">Source ZIP</div><div>${esc(p.zip_name || "")} <span class="mono muted">${esc((p.zip_sha256 || "").slice(0, 16))}…</span></div><div class="k">Latest gate</div><div>${C.gateBadge(lastGate)}</div><div class="k">Runs stored</div><div>${runs.length}</div><div class="k">Last opened</div><div class="muted">${esc(fmtTime(p.last_opened_at || "")) || "-"}</div></div></div>
  ${trend ? `<div class="card"><h2>Trend</h2><p class="small muted" style="margin-top:-6px">Open findings per run, oldest to newest. The dot shows that run's release gate; click a bar to open it.</p>${trend}</div>` : ""}
  <div class="card"><h2>Runs</h2><div class="p2-tablewrap"><table><tr><th></th><th>Run</th><th>Profile</th><th>Gate</th><th title="FAIL / WARNING / BLOCKED+INCONCLUSIVE">F · W · B</th><th>Finished</th><th></th></tr>${rows}</table></div></div>
  <div class="row p2-two">${cleanup}${exp}</div>${danger}`;
}

export function bindHistory() {
  const S = C.S, h = S.hist, p = S.project;
  $("#hist-rename-btn")?.addEventListener("click", () => { h.renaming = true; C.render(); $("#hist-name")?.focus(); });
  $("#hist-rename-cancel")?.addEventListener("click", () => { h.renaming = false; C.render(); });
  $("#hist-rename")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const name = ($("#hist-name") as HTMLInputElement).value;
      const r = await apiPost(`/api/projects/${p.id}/rename`, { name });
      p.name = r.project.name; h.renaming = false; await C.refreshProjects(); C.render(); toast("Project renamed");
    } catch (err: any) { toast(err.message, true); }
  });
  $$("[data-hsel]").forEach((b) => b.addEventListener("change", () => { h.sel[b.dataset.hsel!] = (b as HTMLInputElement).checked; C.render(); }));
  $$("[data-hcmp]").forEach((b) => b.addEventListener("click", () => { const [a, bb] = b.dataset.hcmp!.split("|"); S.cmp.a = a; S.cmp.b = bb; S.cmp.key = ""; S.view = "compare"; C.render(); }));
  $$("[data-hdel]").forEach((b) => b.addEventListener("click", async () => {
    const id = b.dataset.hdel!;
    if (!(await C.confirmModal(`Delete run ${id} and its reports? This cannot be undone.`))) return;
    try { await apiDelete(`/api/jobs/${id}`); toast("Run deleted"); await reloadProject(); } catch (err: any) { toast(err.message, true); }
  }));
  const readCfg = () => { h.keep = Math.max(0, Number(($("#h-keep") as HTMLInputElement).value || 0)); h.age = ($("#h-age") as HTMLInputElement).value; };
  const body = (dry: boolean) => ({ keep_last: h.keep, max_age_days: h.age === "" ? null : Number(h.age), project_id: p.id, dry_run: dry });
  $("#h-preview")?.addEventListener("click", async () => { readCfg(); try { h.cleanup = await apiPost("/api/maintenance/cleanup", body(true)); C.render(); } catch (err: any) { toast(err.message, true); } });
  $("#h-run-cleanup")?.addEventListener("click", async () => {
    if (!(await C.confirmModal(`Permanently delete ${h.cleanup.count} run(s)?`))) return;
    try { const r = await apiPost("/api/maintenance/cleanup", body(false)); h.cleanup = null; toast(`${r.count} run(s) deleted`); await reloadProject(); } catch (err: any) { toast(err.message, true); }
  });
  $("#h-support")?.addEventListener("click", async () => {
    const ids = Object.keys(h.sel).filter((k) => h.sel[k]);
    try { await apiPostDownload(`/api/projects/${p.id}/support-bundle`, { job_ids: ids }, `pcb-sentinel-${p.id}-support.zip`); toast("Support bundle downloaded"); } catch (err: any) { toast(err.message, true); }
  });
  $("#h-del-project")?.addEventListener("click", async () => {
    if (!(await C.confirmModal(`Delete project "${p.name}" with all runs and files? This cannot be undone.`))) return;
    try {
      await apiDelete(`/api/projects/${p.id}`);
      S.project = null; S.projectDetail = null; S.job = null; S.jobId = ""; S.history = []; S.findings = [];
      try { localStorage.removeItem("sentinel_jobId"); } catch { /* ignore */ }
      await C.refreshProjects(); S.view = "import"; C.render(); toast("Project deleted");
    } catch (err: any) { toast(err.message, true); }
  });
}

async function reloadProject() {
  const S = C.S, p = S.project;
  const d = await apiGet(`/api/projects/${p.id}`);
  S.project = d.project; S.history = d.jobs || []; S.hist.sel = {}; S.cmp.key = "";
  if (S.jobId && !S.history.find((j: any) => j.id === S.jobId)) { S.jobId = ""; S.job = null; S.findings = []; }
  C.render();
}

// =====================================================================  ADAPTERS (Simulation view)
export async function mountAdapters() {
  const slot = $("#adapters-slot");
  if (!slot || !C.S.jobId) return;
  try {
    const { adapters } = await apiGet(`/api/jobs/${C.S.jobId}/adapters`);
    const cls = (a: any) => (a.state === "READY" ? "PASS" : a.status === "implemented" ? "BLOCKED" : "NOT_RUN");
    slot.innerHTML = `<div class="card"><h2>Specialist analyses</h2><p class="small muted" style="margin-top:-6px">Opt-in analyses and what each one needs. Planned or unsupported ones are shown as such - nothing is simulated that was not run, and EMC compliance is never inferred from board geometry.</p>
    <div class="p2-adapters">${adapters.map((a: any) => `<div class="p2-adapter"><div class="p2-ad-head"><b>${esc(a.name)}</b><span class="badge b-${cls(a)}">${a.state === "READY" ? "READY" : a.state.startsWith("BLOCKED") ? "BLOCKED" : esc(a.status.replace("_", " ").toUpperCase())}</span></div><div class="small muted">${esc(a.state)}</div><div class="small p2-ad-req">Needs: ${a.requires.map((r: string) => `<span class="mono">${esc(r)}</span>`).join(", ")}</div><div class="small muted">${esc(a.solver_dependency)}</div></div>`).join("")}</div></div>`;
  } catch { /* adapters are informational; ignore */ }
}

// =====================================================================  ASK SENTINEL
const STARTERS = ["Why is this HOLD?", "What are the first three fixes?", "Which nets are disconnected?", "What evidence is missing?", "Summarize this run for my team."];
const chatFor = () => (C.S.chat.byJob[C.S.jobId] = C.S.chat.byJob[C.S.jobId] || []);

function renderAnswer(text: string): string {
  return esc(text).replace(/\n/g, "<br>").replace(/\[?\b(F-[0-9a-f]{6,})\b\]?/gi, `<button class="p2-fid" data-fid="$1" title="Open this finding">$1</button>`);
}

export function mountAssistant() {
  const S = C.S, chat = S.chat;
  let root = $("#p2-root");
  if (!root) { root = document.createElement("div"); root.id = "p2-root"; document.body.appendChild(root); }
  if (!S.jobId) { root.innerHTML = ""; return; }
  const st = chat.status;
  const msgs = chatFor();
  const modeTxt = !st ? "…" : st.enabled ? (st.mode === "cloud" ? "Cloud · your key" : "Local · offline") : "Off";
  const fab = `<button class="p2-fab ${chat.open ? "hide" : ""}" id="p2-fab" aria-label="Open Ask Sentinel assistant">${p2Icon("spark", 18)}<span>Ask Sentinel</span></button>`;
  let inner: string;
  if (st && !st.enabled) {
    inner = `<div class="p2-off"><div class="p2-off-ico">${p2Icon("spark", 26)}</div><h3>Ask Sentinel is off</h3><p class="muted">An optional, read-only explainer for this run's findings. It cannot change statuses, the release gate, apply repairs or approve fabrication. It is off by default.</p>
      <div class="p2-code"><div class="small muted">Offline, on this machine only (no key, nothing leaves it):</div><code>PCB_SENTINEL_ASSISTANT=local pcb-sentinel serve</code>
      <div class="small muted" style="margin-top:8px">Or an external model with your own key - sends finding text only, never project files, and asks consent per question:</div><code>PCB_SENTINEL_ASSISTANT=cloud<br>PCB_SENTINEL_ASSISTANT_API_KEY=…<br>PCB_SENTINEL_ASSISTANT_MODEL=…</code></div></div>`;
  } else {
    const list = msgs.length ? msgs.map((m: any) => m.role === "user"
      ? `<div class="p2-msg u"><div class="p2-bub">${esc(m.text)}</div></div>`
      : `<div class="p2-msg a ${m.err ? "err" : ""}"><div class="p2-bub">${m.err ? esc(m.text) : renderAnswer(m.text)}${m.refs?.length ? `<div class="p2-refs"><span>Evidence</span>${m.refs.map((r: string) => `<button class="p2-fid" data-fid="${esc(r)}">${esc(r)}</button>`).join("")}</div>` : ""}${m.unc ? `<div class="p2-unc">${esc(m.unc)}</div>` : ""}</div></div>`).join("")
      : `<div class="p2-hello"><div class="p2-hello-ico">${p2Icon("spark", 22)}</div><b>Ask about this run</b><span class="muted small">Answers are grounded in the recorded findings and tool states, with the evidence linked.</span></div>`;
    const busy = chat.busy ? `<div class="p2-msg a"><div class="p2-bub p2-typing"><i></i><i></i><i></i></div></div>` : "";
    const chips = `<div class="p2-starters">${STARTERS.map((s) => `<button class="p2-sugg" data-ask="${esc(s)}" ${chat.busy ? "disabled" : ""}>${esc(s)}</button>`).join("")}</div>`;
    const consent = st?.mode === "cloud" ? `<label class="p2-consent"><input type="checkbox" id="p2-consent" ${chat.consent ? "checked" : ""}> I agree to send this run's finding text to the external provider (my key, my cost).</label>` : "";
    inner = `<div class="p2-scroll" id="p2-scroll" aria-live="polite">${list}${busy}</div>${msgs.length ? "" : chips}${consent}
      <form id="p2-form" class="p2-composer"><input id="p2-input" autocomplete="off" placeholder="Ask about a finding, a net, a fix…" aria-label="Your question" ${chat.busy ? "disabled" : ""}><button class="primary" type="submit" aria-label="Send" ${chat.busy ? "disabled" : ""}>${p2Icon("send", 16)}</button></form>`;
  }
  const drawer = `<aside class="p2-drawer ${chat.open ? "open" : ""}" role="dialog" aria-label="Ask Sentinel" aria-hidden="${!chat.open}">
    <header class="p2-dh"><div class="p2-dh-t"><span class="p2-dh-ico">${p2Icon("spark", 17)}</span><div><b>Ask Sentinel</b><small>${esc(modeTxt)} · read-only</small></div></div>${msgs.length ? `<button class="ghost small" id="p2-clear">Clear</button>` : ""}<button class="ghost small p2-x" id="p2-close" aria-label="Close">${p2Icon("x", 16)}</button></header>
    ${inner}<footer class="p2-df">Explanation only. The deterministic engine decides status and release gate; this assistant cannot change them, apply repairs or approve fabrication.</footer></aside>`;
  root.innerHTML = fab + drawer;
  bindAssistant();
  const sc = $("#p2-scroll"); if (sc) sc.scrollTop = sc.scrollHeight;
  if (chat.open) ($("#p2-input") as HTMLInputElement | null)?.focus();
}

async function ensureStatus() {
  if (C.S.chat.status) return;
  try { C.S.chat.status = await apiGet("/api/assistant/status"); } catch { C.S.chat.status = { enabled: false, mode: "off" }; }
}

async function ask(q: string) {
  const S = C.S, chat = S.chat;
  q = q.trim(); if (!q || chat.busy) return;
  const msgs = chatFor();
  msgs.push({ role: "user", text: q });
  chat.busy = true; mountAssistant();
  try {
    const r = await apiPost(`/api/jobs/${S.jobId}/assistant`, { question: q, consent_cloud: !!chat.consent });
    msgs.push({ role: "assistant", text: r.answer, refs: r.references, unc: r.uncertainty });
  } catch (e: any) { msgs.push({ role: "assistant", text: e.message, err: true }); }
  chat.busy = false; mountAssistant();
}

function bindAssistant() {
  const S = C.S, chat = S.chat;
  $("#p2-fab")?.addEventListener("click", async () => { chat.open = true; mountAssistant(); await ensureStatus(); mountAssistant(); });
  $("#p2-close")?.addEventListener("click", () => { chat.open = false; mountAssistant(); });
  $("#p2-clear")?.addEventListener("click", () => { S.chat.byJob[S.jobId] = []; mountAssistant(); });
  $("#p2-consent")?.addEventListener("change", (e) => { chat.consent = (e.target as HTMLInputElement).checked; });
  $("#p2-form")?.addEventListener("submit", (e) => { e.preventDefault(); const i = $("#p2-input") as HTMLInputElement; const v = i.value; i.value = ""; ask(v); });
  $$("[data-ask]").forEach((b) => b.addEventListener("click", () => ask(b.dataset.ask!)));
  $$(".p2-fid").forEach((b) => b.addEventListener("click", () => {
    const id = b.dataset.fid!;
    if (S.findings.find((f: any) => f.id.toLowerCase() === id.toLowerCase())) {
      S.selectedFindingId = S.findings.find((f: any) => f.id.toLowerCase() === id.toLowerCase()).id;
      chat.open = false; S.view = "results"; C.render(); mountAssistant();
    } else toast(`${id} is not in the open run`, true);
  }));
}
