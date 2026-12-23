import "./style.css";
import { apiGet, apiPost, uploadZip, uploadDatasheet, esc, pct, num, toast, getToken, installAuthedDownloads } from "./api";
import { mountBoard, findingXY } from "./boardView";
import { drawWaveform, drawDrillMap } from "./charts";
import { bindBoard3D } from "./viewer3d";
import { initP2, compareView, bindCompare, historyView, bindHistory, mountAdapters, mountAssistant, P2_NAV_ICONS } from "./p2";
import { initPanel, panelView, bindPanel } from "./panel";
import { initPalette } from "./palette";

installAuthedDownloads();
initPalette(() => [
  ...VIEWS.map(([id, label]) => ({
    id: "view-" + id, label, group: "Go to view", hint: S.view === id ? "current view" : "",
    disabledReason: needsJob(id) && !S.jobId ? "needs a verification run" : undefined,
    run: () => setView(id),
  })),
  ...(S.projects || []).slice(0, 8).map((p: any) => ({
    id: "proj-" + p.id, label: "Open " + p.name, group: "Recent projects", hint: String(p.created_at || "").replace("T", " ").slice(0, 16),
    run: () => { openProject(p.id); },
  })),
  { id: "act-import", label: "Import a new project", group: "Actions", hint: "upload a KiCad ZIP", run: () => setView("import") },
]);
import { initHeatmap, heatmapView, bindHeatmap } from "./heatmap";
import { initInsights, insightsView, bindInsights } from "./insights";
import { initToolkit, advisorsView, fabToolsView, structureView, collabView, bindToolkit } from "./toolkit";
import { initSpecialists, specialistsView, bindSpecialists } from "./specialists";

const ICON_PATHS: Record<string, string> = {
  import: '<path d="M12 16V5"/><path d="m7 10 5-5 5 5"/><path d="M4 19h16"/>',
  project: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  live: '<path d="M2 12h4l3-7 5 14 3-7h5"/>',
  results: '<path d="M12 3 5 6v6c0 4 3 6.5 7 9 4-2.5 7-5 7-9V6z"/><path d="m9 12 2 2 4-4"/>',
  board: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  heatmap: '<rect x="3" y="3" width="6" height="6" rx="1"/><rect x="15" y="3" width="6" height="6" rx="1"/><rect x="3" y="15" width="6" height="6" rx="1"/><rect x="15" y="15" width="6" height="6" rx="1"/><path d="M9 6h6M6 9v6M18 9v6M9 18h6"/>',
  manufacturing: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16M3 12h18"/>',
  assembly: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  datasheets: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 12h6M9 16h4"/>',
  simulation: '<path d="M3 12c2 0 2-6 4-6s2 12 4 12 2-10 4-10 2 4 6 4"/>',
  reports: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  nets: '<circle cx="5" cy="12" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 12h5l5-7M12 12l5 7"/>',
  viewer3d: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/><path d="M12 13v10"/>',
  bomassist: '<circle cx="11" cy="11" r="6"/><path d="m20 20-4.5-4.5M8 11h6M11 8v6"/>',
  testbench: '<path d="M4 4h16v16H4z"/><path d="M8 9h8M8 13h5M8 17h8"/>',
  advisors: '<path d="M4 19 20 5"/><path d="M20 5v6M20 5h-6"/><circle cx="6" cy="6" r="2"/><circle cx="18" cy="18" r="2"/>',
  fabtools: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><circle cx="12" cy="14" r="3"/><path d="M12 11v1M12 16v1M9 14h1M14 14h1"/>',
  specialists: '<path d="M12 3 4 7v6c0 4 3.5 7.5 8 8 4.5-.5 8-4 8-8V7z"/><path d="M9 12h6M12 9v6"/>',
  insights: '<path d="M4 19V5"/><path d="M4 19h16"/><path d="m7 15 3-4 3 3 4-6"/>',
  structure: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/><path d="M12 13v10"/>',
  collab: '<circle cx="9" cy="8" r="3"/><path d="M3 20a6 6 0 0 1 12 0"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.5a5 5 0 0 1 5 5"/>',
};
const LOGO = `<svg class="brand-mark" viewBox="0 0 40 40" fill="none" aria-hidden="true"><defs><linearGradient id="lg" x1="0" y1="0" x2="40" y2="40"><stop stop-color="#22d3ee"/><stop offset="1" stop-color="#818cf8"/></linearGradient></defs><path d="M13 6v-3M20 6v-3M27 6v-3M13 37v-3M20 37v-3M27 37v-3M6 13h-3M6 20h-3M6 27h-3M37 13h-3M37 20h-3M37 27h-3" stroke="url(#lg)" stroke-width="1.8" stroke-linecap="round"/><rect x="6.5" y="6.5" width="27" height="27" rx="8" stroke="url(#lg)" stroke-width="2" fill="rgba(34,211,238,.08)"/><rect class="m-chip" x="13" y="13" width="14" height="14" rx="3.5" fill="url(#lg)"/><circle cx="20" cy="20" r="2.4" fill="#06121e"/></svg>`;
Object.assign(ICON_PATHS, P2_NAV_ICONS);
const icon = (id: string) => `<span class="ico"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICON_PATHS[id] || ""}</svg></span>`;

/** Animate number count-ups and bar fills after a view renders. */
function runAnimations(root: ParentNode = document) {
  const reduce = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  root.querySelectorAll<HTMLElement>("[data-count]").forEach((el) => {
    const target = Number(el.dataset.count || 0);
    const suffix = el.dataset.suffix || "";
    if (reduce || !isFinite(target)) { el.textContent = String(target) + suffix; return; }
    const start = performance.now();
    const dur = 750;
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(target * eased)) + suffix;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  root.querySelectorAll<HTMLElement>("[data-fill]").forEach((el) => {
    const w = el.dataset.fill || "0";
    el.style.width = "0%";
    requestAnimationFrame(() => requestAnimationFrame(() => { el.style.width = w + "%"; }));
  });
}

const S: any = {
  view: "import",
  profiles: null,
  toolchain: null,
  projects: [],
  project: null,
  projectDetail: null,
  candidates: [],
  lastImport: null,
  jobId: localStorage.getItem("sentinel_jobId") || "",
  job: null,
  findings: [],
  ir: null,
  waveforms: null,
  history: [],
  selectedFindingId: "",
  selectedTxnId: "",
  filter: { state: "", severity: "", text: "" },
  stream: null,
  lastSeq: 0,
  live: null,
  run: { profile: "Deep", manufacturer: "generic-2layer", options: "" },
  board: { zoom: 1, panX: 0, panY: 0, layers: {}, selectedFindingId: "", selectedNet: "" },
  nets: { selected: "" },
  simCircuit: "",
  view3d: { yaw: -0.65, pitch: 0.55, zoom: 1 },
  view3dCleanup: null,
  bomSearch: "",
  testbenches: null,
  testbenchJob: "",
  testbenchSelected: "",
  testbenchLoading: false,
  dsList: [],
  dsBusy: false,
  boardCleanup: null,
};

const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];
const view = () => S.view;

function timeAgo(iso: string): string {
  const t = Date.parse(iso || "");
  if (!isFinite(t)) return String(iso || "");
  const sec = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)} min ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  if (sec < 86400 * 30) return `${Math.floor(sec / 86400)}d ago`;
  return new Date(t).toISOString().slice(0, 10);
}

const VIEWS = [
  ["import", "Import project"],
  ["project", "Project & run"],
  ["live", "Live run"],
  ["results", "Results & repair"],
  ["board", "PCB viewer"],
  ["nets", "Net explorer"],
  ["viewer3d", "3D viewer"],
  ["heatmap", "Congestion heatmap"],
  ["manufacturing", "Gerber & drill"],
  ["panel", "Panelization"],
  ["assembly", "BOM & placement"],
  ["bomassist", "BOM assistant"],
  ["datasheets", "Datasheet PDF"],
  ["simulation", "Simulation"],
  ["testbench", "SPICE testbench"],
  ["advisors", "Routing advisors"],
  ["fabtools", "Fab tools"],
  ["specialists", "Specialist analyses"],
  ["insights", "Insights & docs"],
  ["structure", "Stack, 3D & firmware"],
  ["collab", "Reviews & release"],
  ["compare", "Compare runs"],
  ["history", "Project history"],
  ["reports", "Reports"],
];

function needsJob(v: string) {
  return ["live", "results", "board", "nets", "viewer3d", "manufacturing", "assembly", "simulation", "reports", "compare", "bomassist", "testbench", "datasheets", "panel", "heatmap", "advisors", "fabtools", "specialists", "insights", "structure", "collab"].includes(v) || (v === "history" && !S.project);
}

function badge(state: string) {
  return `<span class="badge b-${esc(state)}">${esc(state)}</span>`;
}

function setView(v: string) {
  if (needsJob(v) && !S.jobId) { toast("Import a project and run verification first.", true); return; }
  S.view = v;
  render();
}

async function refreshProjects() {
  try {
    const d = await apiGet("/api/projects");
    S.projects = d.projects || [];
  } catch (e: any) { toast(e.message, true); }
}

async function refreshMeta() {
  try {
    S.profiles = await apiGet("/api/profiles");
    S.toolchain = await apiGet("/api/toolchain");
    const profs = Object.keys(S.profiles?.profiles || {});
    if (!S.run.profile || !profs.includes(S.run.profile)) S.run.profile = S.profiles?.default_profile || profs[0] || "";
    const mfrs = Object.keys(S.profiles?.manufacturers || {});
    if (!S.run.manufacturer || !mfrs.includes(S.run.manufacturer)) S.run.manufacturer = S.profiles?.default_manufacturer || mfrs[0] || "";
  } catch (e: any) { toast(e.message, true); }
}

async function openProject(pid: string) {
  try {
    const d = await apiGet(`/api/projects/${pid}`);
    S.project = d.project;
    S.projectDetail = d;
    S.candidates = d.project.candidates || [];
    S.history = d.jobs || [];
    const jobs = d.jobs || [];
    if (jobs.length) {
      await loadJob(jobs[0].id, false);
    } else {
      S.view = "project";
    }
  } catch (e: any) { toast(e.message, true); }
}

function flattenFindings(job: any): any[] {
  const out: any[] = [];
  for (const c of job?.checks || []) {
    for (const f of c.findings || []) {
      out.push({ ...f, check_name: c.name });
    }
  }
  return out;
}

async function loadJob(jid: string, goView = true) {
  if (S.stream) { S.stream.close(); S.stream = null; }
  try {
    const d = await apiGet(`/api/jobs/${jid}`);
    S.job = d.job;
    S.jobId = jid;
    localStorage.setItem("sentinel_jobId", jid);
    S.findings = flattenFindings(S.job);
    S.ir = null;
    S.waveforms = null;
    S.testbenches = null; S.testbenchJob = ""; S.testbenchSelected = "";
    S.dsList = [];
    if (S.job.status === "completed") {
      try { S.ir = (await apiGet(`/api/jobs/${jid}/ir`)).ir; } catch { /* ignore */ }
      try { S.waveforms = (await apiGet(`/api/jobs/${jid}/waveforms`)).waveforms; } catch { /* ignore */ }
      try { S.dsList = (await apiGet(`/api/jobs/${jid}/datasheets`)).datasheets || []; } catch { /* ignore */ }
      if (goView) S.view = "results";
      else if (S.view === "live") S.view = "results";
    } else if (S.job.status === "running" || S.job.status === "queued") {
      if (goView) S.view = "live";
      startStream(jid);
    } else {
      if (goView) S.view = "results";
    }
    render();
  } catch (e: any) { toast(e.message, true); }
}

function startStream(jid: string) {
  if (S.stream) { S.stream.close(); S.stream = null; }
  S.lastSeq = 0;
  S.live = { percent: 0, stages: S.job?.stages || [], checks: S.job?.checks || [], events: [] };
  const onData = (data: any, stop: () => void) => {
    if (data.type === "stage" && data.stage) {
      const st = S.live.stages.find((s: any) => s.id === data.stage.id);
      if (st) Object.assign(st, data.stage); else S.live.stages.push(data.stage);
      renderLive();
    } else if (data.type === "progress") {
      S.live.percent = data.progress?.percent ?? S.live.percent;
      S.live.progress = data.progress;
      renderLive();
    } else if (data.type === "check" && data.check) {
      S.live.checks.push(data.check);
      renderLive();
    } else if (data.type === "done") {
      stop();
      S.stream = null;
      loadJob(jid, true);
      refreshProjects();
    }
  };
  // Poll the events endpoint. Used when EventSource cannot be used: it cannot send an Authorization
  // header (token mode), and the server may refuse a stream with 429 when too many are open.
  const poll = () => {
    let stopped = false;
    let last = 0;
    const timer = window.setInterval(async () => {
      if (stopped) return;
      try {
        const r = await apiGet(`/api/jobs/${jid}/events?after=${last}`);
        for (const ev of r.events || []) {
          last = ev.seq;
          if (stopped) return;
          onData(ev, () => { stopped = true; window.clearInterval(timer); });
        }
      } catch { /* transient; retry on next tick */ }
    }, 600);
    S.stream = { close: () => { stopped = true; window.clearInterval(timer); } };
  };
  if (getToken()) { poll(); return; }
  const es = new EventSource(`/api/jobs/${jid}/stream?after=0`);
  S.stream = es;
  es.onmessage = (ev) => {
    let data: any;
    try { data = JSON.parse(ev.data); } catch { return; }
    onData(data, () => es.close());
  };
  es.onerror = () => {
    // A refused stream (429, 404) leaves the EventSource CLOSED for good: switch to polling once.
    if (es.readyState === EventSource.CLOSED && S.stream === es) { es.close(); poll(); }
  };
}

function liveSummary() {
  return S.live || { percent: S.job?.progress?.percent || 0, stages: S.job?.stages || [], checks: S.job?.checks || [], progress: S.job?.progress || {} };
}

// ---------------- views ----------------

function importView() {
  const imp = S.lastImport;
  return `
  <h1>Import a KiCad project</h1>
  <p class="sub">Upload one complete project ZIP. PCB Sentinel validates the archive, unpacks it into an isolated read-only workspace, and inventories every artifact. Source files stay on this machine.</p>
  <div class="import-grid">
  <div class="card">
    <div class="dropzone" id="dropzone">
      <div class="dz-icon"><svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg></div>
      <b>Drop your KiCad project ZIP here</b>
      <div class="muted" style="margin:8px 0">or click to browse files</div>
      <input type="file" id="zipfile" accept=".zip,application/zip" style="display:none" />
      <div class="hint">Limit: 100 MB compressed, 300 MB expanded, 3000 files. Path traversal, symlinks, encrypted and bomb archives are rejected.</div>
      <div class="upbar" id="upbar" style="display:none"><i id="upfill"></i></div>
      <div id="uploadprog" class="hint" style="margin-top:8px"></div>
    </div>
  </div>
  <div class="card">
    <h2>Recent projects</h2>
    ${S.projects.length ? `<div style="overflow-x:auto"><table><tr><th>Project</th><th>Status</th><th>Files</th><th>Created</th><th></th></tr>
      ${(S.showAllProjects ? S.projects : S.projects.slice(0, 5)).map((p: any) => `<tr><td><b>${esc(p.name)}</b><div class="muted small">${esc(p.zip_name)}</div></td>
      <td><span class="badge ${p.status === "ready" ? "b-PASS" : "b-WARNING"}">${esc(p.status)}</span></td>
      <td>${p.files}</td><td class="muted" title="${esc(p.created_at)}">${esc(timeAgo(p.created_at))}</td>
      <td><button class="ghost small" data-open-project="${esc(p.id)}">Open</button></td></tr>`).join("")}</table></div>
      ${S.projects.length > 5 ? `<button class="ghost small" id="toggleprojects" style="margin-top:10px">${S.showAllProjects ? "Show fewer" : `Show all ${S.projects.length}`}</button>` : ""}`
      : `<p class="muted">No projects imported yet. Drop a KiCad ZIP to start your first one.</p>`}
  </div>
  </div>
  ${imp ? importResultHtml(imp) : ""}`;
}

function importResultHtml(imp: any) {
  const p = imp.project;
  const caps = imp.import.capabilities || {};
  const man = imp.manifest || [];
  const multi = imp.candidates && imp.candidates.length > 1;
  return `
  <div class="card">
    <h2>Imported: ${esc(p.name)}</h2>
    <div class="chips" style="margin-bottom:10px">
      ${Object.keys(caps).map((k) => `<span class="chip ${caps[k] ? "on" : "off"}">${esc(k)}</span>`).join("")}
    </div>
    <div class="muted small" style="margin-bottom:10px">Status: <b>${esc(imp.status)}</b> &middot; ${imp.import.files} files &middot; SHA-256 of ZIP: <span class="mono">${esc(p.zip_sha256 || "").slice(0, 16)}…</span>
    ${imp.import.missing_optional?.length ? ` &middot; Missing optional artifacts: ${esc(imp.import.missing_optional.join(", "))}` : ""}
    &middot; Rejected entries: ${imp.import.rejected_entries?.length || 0}</div>
    <div class="muted small" style="margin-bottom:10px">File types: ${Object.entries(imp.import.types || {}).map(([k, v]) => `${esc(k)}=${v}`).join(", ") || "none"}</div>
    ${imp.import.rejected_entries?.length ? `<details style="margin-bottom:10px"><summary class="muted small" style="cursor:pointer">Rejected archive entries (${imp.import.rejected_entries.length})</summary><ul class="small" style="margin:6px 0 0 16px">${imp.import.rejected_entries.map((r: any) => `<li class="mono">${esc(String(r))}</li>`).join("")}</ul></details>` : ""}
    ${multi ? `<h3>Multiple project candidates found - choose one</h3>
      <div class="row">${imp.candidates.map((c: any) => `<div class="card col" style="margin:0">
        <b>${esc(c.name)}</b> <span class="muted small">(${esc(c.root) || "."})</span>
        <div class="muted small">project: ${esc(c.files.project || "-")}<br>schematic: ${esc(c.files.schematic || "missing")}<br>pcb: ${esc(c.files.pcb || "missing")}</div>
        <div style="margin-top:8px"><button class="primary small" data-select-cand="${esc(c.id)}" data-pid="${esc(p.id)}">Select and continue</button></div>
      </div>`).join("")}</div>` : `<button class="primary" data-open-project="${esc(p.id)}">Open project and run checks</button>`}
    <details style="margin-top:14px"><summary class="muted small" style="cursor:pointer">Import manifest (${man.length} files)</summary>
      <table style="margin-top:8px"><tr><th>File</th><th>Type</th><th>Role</th><th>Size</th><th>Status</th><th>SHA-256</th></tr>
      ${man.slice(0, 200).map((m: any) => `<tr><td class="mono">${esc(m.path)}</td><td>${esc(m.type)}</td><td>${esc(m.role)}</td><td>${m.size}</td><td>${esc(m.status)}</td><td class="mono muted">${esc(m.sha256).slice(0, 12)}…</td></tr>`).join("")}
      </table>
    </details>
  </div>`;
}

function projectView() {
  const p = S.project;
  if (!p) return `<h1>Project</h1><p class="sub">No project open. Import a project ZIP first.</p><button class="primary" data-nav="import">Go to import</button>`;
  const needsSel = p.status === "needs_selection" || !p.selected_candidate;
  const tc = S.toolchain || {};
  return `
  <h1>${esc(p.name)}</h1>
  <p class="sub">${esc(p.status)} &middot; ${p.manifest.length} files &middot; selected candidate: <b>${esc(p.selected_candidate?.name || "none")}</b>${p.working_dir ? ` &middot; working copy: <span class="mono">${esc(p.working_dir)}</span>` : ""}</p>
  ${needsSel ? `<div class="card"><h2>Choose the project to analyze</h2>
    <div class="row">${p.candidates.map((c: any) => `<div class="card col" style="margin:0"><b>${esc(c.name)}</b><div class="muted small">${esc(c.files.project || "")}<br>${esc(c.files.schematic || "no schematic")}<br>${esc(c.files.pcb || "no pcb")}</div>
    <div style="margin-top:8px"><button class="primary small" data-select-cand="${esc(c.id)}" data-pid="${esc(p.id)}">Use this project</button></div></div>`).join("")}</div></div>` : ""}
  <div class="split">
    <div class="card">
      <h2>Run verification</h2>
      <label class="field">Verification profile
        <select id="profile">
          ${Object.keys(S.profiles?.profiles || {}).map((k) => `<option value="${esc(k)}" ${S.run.profile === k ? "selected" : ""}>${esc(k)} - ${esc(S.profiles.profiles[k].description)}</option>`).join("")}
        </select>
      </label>
      <label class="field">Fabrication profile
        <select id="manufacturer">
          ${Object.keys(S.profiles?.manufacturers || {}).map((k) => `<option value="${esc(k)}" ${S.run.manufacturer === k ? "selected" : ""}>${esc(k)} - ${esc(S.profiles.manufacturers[k].name)} v${esc(S.profiles.manufacturers[k].version)}</option>`).join("")}
        </select>
      </label>
      <label class="field">Run options (JSON, optional)
        <textarea id="runoptions" placeholder='{"net_currents": {"+5V": 0.2}, "high_speed_nets": [], "stackup": {"er": 4.3, "h_mm": 0.2, "t_mm": 0.035, "type": "microstrip"}, "supply_voltage_v": 5}'>${esc(S.run.options)}</textarea>
      </label>
      <div class="muted small" style="margin-bottom:10px">Useful options: <span class="mono">net_currents</span> (voltage-drop estimate), <span class="mono">stackup</span> (impedance), <span class="mono">high_speed_nets</span> (return paths), <span class="mono">checks</span> (Custom profile).</div>
      <button class="primary" id="startjob" ${needsSel ? "disabled" : ""}>Start verification</button>
      ${S.jobId ? ` <button class="ghost" data-nav="results">Open last result</button>` : ""}
    </div>
    <div class="card">
      <h2>Toolchain doctor</h2>
      <table><tr><th>Tool</th><th>Available</th><th>Version</th></tr>
      ${Object.keys(tc).map((k) => `<tr><td>${esc(k)}</td><td>${tc[k].available ? badge("PASS") : badge("BLOCKED")}</td><td>${esc(tc[k].version || "-")}</td></tr>`).join("")}
      </table>
      <div class="hint" style="margin-top:8px">${Object.values(tc).map((t: any) => t.note).filter(Boolean).map(esc).join("<br>")}</div>
      <h3>Source manifest</h3>
      <div class="muted small">${p.manifest.length} files inventoried. Design hashes:
      ${Object.entries(p.manifest.filter((m: any) => ["kicad_pcb", "kicad_schematic", "kicad_project_settings"].includes(m.type)).reduce((a: any, m: any) => { a[m.path] = m.sha256; return a; }, {})).map(([k, v]: any) => `<div class="mono">${esc(String(k))}: ${esc(String(v).slice(0, 16))}…</div>`).join("") || "<span class='muted'>none</span>"}</div>
    </div>
  </div>
  <div class="card"><h2>Job history for this project</h2>
    ${S.history.length ? `<table><tr><th>Job</th><th>Profile</th><th>Status</th><th>Gate</th><th>Created</th><th></th></tr>
      ${S.history.map((j: any) => `<tr><td class="mono">${esc(j.id)}</td><td>${esc(j.profile)}</td><td>${esc(j.status)}</td><td>${gateBadge(j.gate)}</td><td class="muted">${esc(j.created_at)}</td><td><button class="ghost small" data-open-job="${esc(j.id)}">Open</button></td></tr>`).join("")}</table>`
      : `<p class="muted">No jobs yet.</p>`}
  </div>`;
}

function gateBadge(gate: string) {
  if (!gate) return `<span class="muted">-</span>`;
  const cls = gate === "HOLD" ? "FAIL" : (gate === "REVIEW REQUIRED" ? "WARNING" : "PASS");
  return `<span class="badge b-${cls}">${esc(gate)}</span>`;
}

function liveView() {
  const L = liveSummary();
  const pr = L.progress || {};
  const stages = L.stages || [];
  const checks = L.checks || [];
  const counts = pr.counts || {};
  return `
  <h1>Live verification ${S.job ? `&middot; <span class="mono">${esc(S.jobId)}</span>` : ""}</h1>
  <p class="sub">Progress is computed from completed work units (checks planned against eligible items), not an animation timer.</p>
  <div class="card">
    <div class="runhero">
      <div class="pct" aria-hidden="true">${Math.round(L.percent || 0)}<small>%</small></div>
      <div class="runmeta">
        <div class="current">${esc(S.job?.status === "completed" ? "Verification complete" : pr.current_check || "Starting...")}</div>
        <div class="scanline"><i style="width:${Math.min(100, L.percent || 0)}%"></i></div>
        <div class="muted small">Completed checks: ${pr.completed_checks ?? 0} / ${pr.total_checks ?? (S.job?.progress?.total_checks ?? 0)} &middot; Work units: ${pr.completed_units ?? 0} / ${pr.total_units ?? 0}
        &middot; ETA: ${pr.eta_seconds === null || pr.eta_seconds === undefined ? "estimating" : num(pr.eta_seconds, 0) + " s"}</div>
      </div>
    </div>
    <div class="chips" style="margin-top:12px">${Object.keys(counts).filter((k) => counts[k]).map((k) => `${badge(k)} <span class="small">${counts[k]}</span>`).join(" ")}</div>
    ${S.job && S.job.status !== "completed" ? `<div style="margin-top:12px"><button class="danger small" id="canceljob">Cancel job</button></div>` : ""}
  </div>
  <div class="split">
    <div class="card"><h2>Stages</h2>
      ${stages.map((st: any) => `<div class="stage ${esc(st.state)}"><span>${esc(st.name)}</span><span class="muted">${esc(st.state)}${st.message ? " - " + esc(st.message) : ""}</span></div>`).join("")}
    </div>
    <div class="card"><h2>Checks completed</h2>
      ${checks.length ? checks.map((c: any) => `<div class="checkline">${badge(c.state)}<span class="name">${esc(c.name || c.check_id)}</span><span class="muted">${Array.isArray(c.findings) ? c.findings.length + " finding" + (c.findings.length === 1 ? "" : "s") : (c.findings ?? "")}</span></div>`).join("") : `<p class="muted small">Waiting for the first check...</p>`}
    </div>
  </div>`;
}

function filteredFindings() {
  const f = S.filter;
  return S.findings.filter((x: any) => {
    if (f.state && x.state !== f.state) return false;
    if (f.severity && x.severity !== f.severity) return false;
    if (f.text) {
      const hay = `${x.title} ${x.explanation} ${x.check_id} ${JSON.stringify(x.refs || {})}`.toLowerCase();
      if (!hay.includes(f.text.toLowerCase())) return false;
    }
    return true;
  });
}

function findingDetail(f: any) {
  if (!f) return `<div class="card detail"><h2>Finding detail</h2><p class="muted">Select a finding to see evidence, explanation and repair options.</p></div>`;
  const r = f.refs || {};
  const loc = [];
  if (r.ref) loc.push(`ref ${r.ref}${r.pin ? "." + r.pin : ""}`);
  if (r.net) loc.push(`net ${r.net}`);
  if (r.net_a) loc.push(`net A ${r.net_a}`);
  if (r.net_b) loc.push(`net B ${r.net_b}`);
  if (Array.isArray(r.nets)) loc.push(`nets ${r.nets.join(", ")}`);
  if (r.layer) loc.push(`layer ${r.layer}`);
  if (r.x !== undefined && r.x !== null) loc.push(`at (${num(r.x)}, ${num(r.y)})`);
  const actions = (S.job?.repair_plan || []).filter((a: any) => (a.finding_ids || []).includes(f.id));
  return `<div class="card detail">
    <div class="meta" style="margin-bottom:6px">${badge(f.state)}${f.severity && f.severity !== f.state ? ` <span class="sev-${esc(f.severity)}" style="font-weight:700">${esc(f.severity)}</span>` : ""} <span class="muted small">${esc(f.check_name || f.check_id)} &middot; ${esc(f.id)}</span></div>
    <h2 style="margin-bottom:6px">${esc(f.title)}</h2>
    <div class="kv">
      ${f.explanation ? `<div class="k">Explanation</div><div>${esc(f.explanation)}</div>` : ""}
      ${f.why_it_matters ? `<div class="k">Why it matters</div><div>${esc(f.why_it_matters)}</div>` : ""}
      ${f.observed !== null && f.observed !== undefined ? `<div class="k">Observed</div><div>${esc(String(f.observed))} ${esc(f.unit || "")}</div>` : ""}
      ${f.expected !== null && f.expected !== undefined ? `<div class="k">Expected / limit</div><div>${esc(String(f.expected))} ${esc(f.unit || "")}</div>` : ""}
      ${loc.length ? `<div class="k">Location</div><div>${esc(loc.join("; "))}</div>` : ""}
      ${f.evidence ? `<div class="k">Evidence</div><div>${esc(f.evidence)} <span class="muted">(${esc(f.evidence_type || "")})</span></div>` : ""}
      ${f.confidence ? `<div class="k">Confidence</div><div>${esc(f.confidence)}</div>` : ""}
      ${f.source_file ? `<div class="k">Source</div><div class="mono">${esc(f.source_file)}${f.source_line ? ":" + f.source_line : ""}</div>` : ""}
      ${f.suggested_fix ? `<div class="k">Suggested fix</div><div>${esc(f.suggested_fix)}${f.repair_tier ? ` <span class="muted">(Tier ${esc(f.repair_tier)})</span>` : ""}</div>` : ""}
      ${f.revalidation ? `<div class="k">Revalidation</div><div>${esc(f.revalidation)}</div>` : ""}
    </div>
    ${actions.length ? `<h3>Repair options</h3>${actions.map((a: any) => `<div class="small" style="margin-bottom:4px">${esc(a.title)} <span class="muted">(Tier ${esc(a.tier)}, ${a.auto_applicable ? "auto-applicable" : "manual"}) - ${esc(a.status)}</span></div>`).join("")}` : ""}
    <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">
      ${findingXY(f) && S.ir?.board ? `<button class="ghost small" id="showonboard" data-fid="${esc(f.id)}">Show on board</button>` : ""}
      ${f.repair_tier ? `<span class="muted small">Tier ${esc(f.repair_tier)} repair - approve it in the repair plan.</span>` : ""}
    </div>
  </div>`;
}

function checkMap(checks: any[]): string {
  if (!checks.length) return `<p class="muted small">Waiting for the first check...</p>`;
  const groups = new Map<string, any[]>();
  for (const c of checks) {
    const g = String(c.category || "other").replace(/_/g, " ");
    groups.set(g, [...(groups.get(g) || []), c]);
  }
  return `<div class="cmap">${[...groups].map(([g, list]) => `<div class="cmap-group"><span class="cmap-name">${esc(g.replace(/^./, (x) => x.toUpperCase()))}</span><div class="cmap-cells">${list.map((c: any) => `<button type="button" class="cell s-${esc(c.state)}" data-cell="${esc(c.check_id)}" aria-label="${esc(c.name || c.check_id)}: ${esc(c.state)}" title="${esc(c.name || c.check_id)}: ${esc(c.state)}"></button>`).join("")}</div></div>`).join("")}</div>
  <div class="cmap-key"><span><i class="s-PASS"></i>Clean</span><span><i class="s-FAIL"></i>Failed</span><span><i class="s-WARNING"></i>Warning</span><span><i class="s-BLOCKED"></i>Not verified</span><span><i class="s-NOT_APPLICABLE"></i>Not applicable</span></div>`;
}

function verdictHero(job: any, gate: string, gcls: string): string {
  const checks = job.checks || [];
  const ran = checks.filter((c: any) => c.state !== "NOT_RUN").length;
  const clean = checks.filter((c: any) => c.state === "PASS").length;
  const fc: Record<string, number> = {};
  for (const f of S.findings) fc[f.state] = (fc[f.state] || 0) + 1;
  const errors = fc.FAIL || 0, warns = fc.WARNING || 0;
  const blocked = (fc.BLOCKED || 0) + (fc.INCONCLUSIVE || 0) + (fc.UNSUPPORTED || 0);
  const word = gcls === "PASS" ? "No blockers found" : gcls === "HOLD" ? "Release on hold" : "Needs review";
  const reasons = String(job.gate_reason || "").split(";").map((x) => x.trim()).filter(Boolean);
  return `<section class="verdict v-${gcls}" aria-label="Release gate">
    <div class="verdict-body">
      <div class="verdict-word">${word}</div>
      <div class="verdict-gate">${esc(gate)}</div>
      <dl class="tally">
        <div class="t-err"><dt>Errors</dt><dd data-count="${errors}">${errors}</dd></div>
        <div class="t-warn"><dt>Warnings</dt><dd data-count="${warns}">${warns}</dd></div>
        <div class="t-blk"><dt>Not verified</dt><dd data-count="${blocked}">${blocked}</dd></div>
      </dl>
      ${reasons.length ? `<ul class="verdict-why">${reasons.slice(0, 4).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
      <div class="verdict-actions">
        <button class="primary" data-scroll="findings-card">Review findings</button>
        <button class="ghost" data-goto="reports">Open reports</button>
      </div>
    </div>
    <div class="verdict-map">
      <div class="verdict-score" role="img" aria-label="${clean} of ${ran} checks ran clean"><b>${clean}</b><span>of ${ran} checks ran clean</span></div>
      ${checkMap(checks)}
    </div>
  </section>`;
}

function resultsView() {
  const job = S.job;
  if (!job) return `<h1>Results</h1><p class="sub">No job loaded.</p>`;
  const gate = job.gate || (job.status === "running" ? "RUNNING" : "");
  const gcls = gate === "HOLD" ? "HOLD" : gate === "SOFTWARE CHECKS PASSED" ? "PASS" : "REVIEW";
  const cov = job.coverage || {};
  const sel = S.findings.find((f: any) => f.id === S.selectedFindingId);
  const list = filteredFindings();
  const auto = (job.repair_plan || []).filter((a: any) => a.auto_applicable);
  const manual = (job.repair_plan || []).filter((a: any) => !a.auto_applicable);
  const txns = job.repair_txns || [];
  return `
  <h1>Results &middot; ${esc(S.project?.name || "")}</h1>
  <p class="sub">Job <span class="mono">${esc(job.id)}</span> &middot; profile <b>${esc(job.profile)}</b> &middot; ${esc(job.status)}</p>
  ${gate && gate !== "RUNNING" ? verdictHero(job, gate, gcls) : ""}
  <div class="card">
    <h2>Coverage <span class="muted small" style="font-weight:500;letter-spacing:0">work completion ratios, not a correctness probability</span></h2>
    <div class="grid">
      ${[["Rule coverage", "rule_coverage"], ["Net connectivity coverage", "net_connectivity_coverage"], ["Route geometry coverage", "route_geometry_coverage"], ["Simulation coverage", "simulation_coverage"], ["Model coverage", "model_coverage"]].map(([label, key]) => {
        const v = cov[key];
        const w = v === null || v === undefined ? 0 : Math.round(Math.max(0, Math.min(1, v)) * 100);
        return `<div><b class="small">${label}</b><div class="bar"><div data-fill="${w}"></div></div><span class="muted small">${pct(v, 1)}</span></div>`;
      }).join("")}
    </div>
    <div class="muted small" style="margin-top:8px">Checks ran: ${cov.checks_ran ?? 0} / ${cov.checks_selected ?? 0}. ${esc(cov.note || "")}</div>
  </div>
  <div class="row">
    <div class="card col" id="findings-card">
      <h2>Findings</h2>
      <div class="toolbar">
        <select id="fstate" aria-label="Filter findings by state"><option value="">All states</option>${["FAIL", "WARNING", "BLOCKED", "INCONCLUSIVE", "PASS", "NOT_APPLICABLE", "UNSUPPORTED", "NOT_RUN"].map((s) => `<option ${S.filter.state === s ? "selected" : ""}>${s}</option>`).join("")}</select>
        <select id="fsev" aria-label="Filter findings by severity"><option value="">All severities</option>${["CRITICAL", "ERROR", "WARNING", "INFO"].map((s) => `<option ${S.filter.severity === s ? "selected" : ""}>${s}</option>`).join("")}</select>
        <input type="text" id="ftext" aria-label="Search findings" placeholder="Search findings" value="${esc(S.filter.text)}" />
        <span class="muted small">${list.length} of ${S.findings.length}</span>
      </div>
      <div style="max-height:520px;overflow-y:auto" id="findinglist">
        ${list.length ? list.map((f: any) => `<div class="finding ${f.id === S.selectedFindingId ? "sel" : ""}" data-fid="${esc(f.id)}">
          <div class="meta">${badge(f.state)}${f.severity && f.severity !== f.state ? ` <span class="sev-${esc(f.severity)}" style="font-weight:700">${esc(f.severity)}</span>` : ""} <span>${esc(f.check_name || f.check_id)}</span></div>
          <div class="t">${esc(f.title)}</div>
          ${f.explanation ? `<div class="expl">${esc(f.explanation)}</div>` : ""}
        </div>`).join("") : `<p class="muted">No findings match the filter.</p>`}
      </div>
    </div>
    <div class="col">${findingDetail(sel)}</div>
  </div>
  <div class="card">
    <h2>Repair plan</h2>
    <p class="hint">Tier A and Tier B actions are deterministic edits. Tier C actions (pad net assignment) change connectivity and are high risk. Every action runs in a new working copy after your approval; the original upload is never changed. All selected checks are re-run and the repair is rejected if it introduces new errors.</p>
    ${auto.length ? `<h3>Auto-applicable repairs - Tier A/B and constrained Tier C (approval required)</h3>
      <div style="margin-bottom:8px;display:flex;gap:8px;flex-wrap:wrap">
        <button class="primary small" id="fixnext">Fix next</button>
        <button class="ghost small" id="selectallrepairs">Select all proposed</button>
      </div>
      <table><tr><th></th><th>Action</th><th>File</th><th>Risk</th><th></th></tr>
      ${auto.map((a: any) => `<tr><td><input type="checkbox" class="repair-cb" value="${esc(a.id)}" aria-label="Select repair: ${esc(a.title)}" ${a.status === "applied" ? "disabled" : ""} /></td>
      <td><b>${esc(a.title)}</b><div class="muted small">${esc(a.description)}</div>${a.status !== "proposed" ? `<span class="badge b-${a.status === "applied" ? "PASS" : "WARNING"}">${esc(a.status)}</span>` : ""}</td>
      <td class="mono small">${esc(a.file)}</td><td>${esc(a.risk)}</td>
      <td><button class="ghost small" data-preview-repair="${esc(a.id)}">Preview</button></td></tr>`).join("")}</table>
      <div style="margin-top:10px"><button class="primary" id="applyrepairs">Approve and apply selected repairs</button></div>`
      : `<p class="muted">No auto-applicable repairs in this plan.</p>`}
    ${manual.length ? `<h3>Tier B/C - manual or engineering decision</h3>
      <details><summary class="muted small" style="cursor:pointer">${manual.length} suggested manual actions</summary>
      <table style="margin-top:8px"><tr><th>Tier</th><th>Suggestion</th></tr>
      ${manual.slice(0, 60).map((a: any) => `<tr><td>${esc(a.tier)}</td><td>${esc(a.title)}</td></tr>`).join("")}</table></details>` : ""}
    ${txns.length ? `<h3>Repair transactions</h3>
      ${txns.map((t: any) => `<div class="card" style="background:var(--panel2);margin-bottom:8px">
        <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <div><b class="mono">${esc(t.id)}</b> <span class="badge b-${t.status === "applied" ? "PASS" : (t.status === "undone" ? "WARNING" : "FAIL")}">${esc(t.status)}</span> <span class="muted small">${esc(t.timestamp)}</span></div>
          <div>${t.status === "applied" ? `<button class="danger small" data-undo-txn="${esc(t.id)}">Undo repair</button>` : ""}
          <button class="ghost small" data-toggle-txn="${esc(t.id)}">Show diff</button></div>
        </div>
        <ul class="small" style="margin:6px 0">${(t.actions || []).map((a: any) => `<li>${esc(a.title)} (Tier ${esc(a.tier)})</li>`).join("")}</ul>
        ${t.regression?.rejected_reason ? `<div class="small sev-ERROR">${esc(t.regression.rejected_reason)}</div>` : ""}
        <div class="small muted">Resolved: ${t.regression?.resolved_findings?.length || 0} &middot; new findings: ${t.regression?.new_findings?.length || 0} &middot; new errors: ${t.regression?.new_errors?.length || 0} &middot; gate: ${esc(t.before_gate || "-")} &rarr; ${esc(t.after_gate || "-")}</div>
        ${(t.regression?.resolved_findings?.length ? `<ul class="small" style="margin:4px 0 0 16px">${(t.regression.resolved_findings || []).map((f: any) => `<li>${esc(f.title || f.check_id)} <span class="muted">(${esc(f.check_id || "")})</span></li>`).join("")}</ul>` : "")}
        <div id="diff-${esc(t.id)}" style="display:none"><pre class="diff">${(t.diff || "").split("\n").map((l: string) => `<span class="${l.startsWith("+") ? "add" : (l.startsWith("-") ? "del" : "")}">${esc(l)}</span>`).join("\n")}</pre></div>
      </div>`).join("")}` : ""}
  </div>
  <div class="card">
    <h2>All checks</h2>
    <table><tr><th>Check</th><th>State</th><th>Findings</th><th>Message</th><th>Evidence</th><th>Duration</th></tr>
    ${(job.checks || []).map((c: any) => `<tr data-jumpcheck="${esc(c.check_id)}" style="cursor:pointer"><td><b>${esc(c.name)}</b><div class="muted mono">${esc(c.check_id)}</div></td><td>${badge(c.state)}</td><td>${(c.findings || []).length}</td><td class="small">${esc(c.message)}</td><td class="small muted">${esc(c.evidence_type)}</td><td class="small">${c.duration_ms ? num(c.duration_ms, 0) + " ms" : "—"}</td></tr>`).join("")}
    </table>
  </div>`;
}

function boardView() {
  const ir = S.ir;
  if (!ir || !ir.board) return `<h1>PCB viewer</h1><p class="sub">No board geometry available.</p>`;
  const b = ir.board;
  const layers: string[] = b.copper_layers || [];
  const boardFindings = S.findings.filter((f: any) => findingXY(f));
  return `
  <h1>PCB viewer &middot; ${esc(b.file)}</h1>
  <p class="sub">Drag to pan, scroll to zoom, click a colored marker to open the issue. Highlighted traces belong to the selected net.</p>
  <div class="toolbar">
    ${layers.map((l) => `<button class="chip ${S.board.layers[l] === false ? "off" : "on"}" data-layer="${esc(l)}">${esc(l)}</button>`).join("")}
    <button class="ghost small" id="fitboard">Fit view</button>
    ${S.board.selectedNet ? `<span class="chip on">net: ${esc(S.board.selectedNet)}</span><button class="ghost small" id="clearnet">Clear net</button>` : ""}
    <span class="muted small">${b.footprints.length} footprints &middot; ${b.tracks.length} tracks &middot; ${b.vias.length} vias &middot; ${b.pads.length} pads &middot; outline ${b.outline_bbox ? b.outline_bbox.map((v: number) => num(v, 1)).join(" x ") + " mm" : "missing"}</span>
  </div>
  <div class="split">
    <div><canvas id="boardcanvas" role="img" aria-label="PCB board view with ${b.footprints.length} footprints, ${b.tracks.length} tracks and ${b.vias.length} vias"></canvas></div>
    <div>
      <div class="card"><h2>Issues on board (${boardFindings.length})</h2>
        <div style="max-height:300px;overflow-y:auto">
        ${boardFindings.map((f: any) => `<div class="checkline" data-fid="${esc(f.id)}" style="cursor:pointer">${badge(f.state)}<span class="name">${esc(f.title)}</span></div>`).join("") || `<p class="muted small">No located findings.</p>`}
        </div>
      </div>
      <div id="boarddetail">${findingDetail(S.findings.find((f: any) => f.id === S.board.selectedFindingId))}</div>
    </div>
  </div>`;
}

function netExplorerView() {
  const ir = S.ir;
  if (!ir) return `<h1>Net explorer</h1><p class="sub">No parsed design data available. Run verification first.</p>`;
  const board = ir.board || {};
  const sch = ir.schematic || {};
  const names = new Set<string>();
  (board.nets || []).forEach((n: string) => n && names.add(n));
  Object.keys(sch.nets || {}).forEach((n: string) => names.add(n));
  (board.pads || []).forEach((p: any) => p.net && names.add(p.net));
  (board.tracks || []).forEach((t: any) => t.net && names.add(t.net));
  (board.vias || []).forEach((v: any) => v.net && names.add(v.net));
  (board.zones || []).forEach((z: any) => z.net && names.add(z.net));
  const all = Array.from(names).sort((a, b) => a.localeCompare(b));
  if (!S.nets.selected && all.length) S.nets.selected = all[0];
  const net = S.nets.selected;
  const trackLength = (t: any) => {
    const pts = t.pts || [];
    let len = 0;
    for (let i = 1; i < pts.length; i++) len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    return len;
  };
  const pins: string[] = (sch.nets || {})[net] || [];
  const pads = (board.pads || []).filter((p: any) => p.net === net);
  const tracks = (board.tracks || []).filter((t: any) => t.net === net);
  const vias = (board.vias || []).filter((v: any) => v.net === net);
  const zones = (board.zones || []).filter((z: any) => z.net === net);
  const findings = (S.findings || []).filter((f: any) => {
    const r = f.refs || {};
    if (r.net === net || r.net_a === net || r.net_b === net) return true;
    if (Array.isArray(r.nets) && r.nets.includes(net)) return true;
    return false;
  });
  const count = (n: string) => {
    const p = (board.pads || []).filter((x: any) => x.net === n).length;
    const t = (board.tracks || []).filter((x: any) => x.net === n).length;
    return `${p}p/${t}t`;
  };
  return `
  <h1>Net explorer</h1>
  <p class="sub">Pick a net to see its schematic pins, PCB pads, tracks, vias, zones and related findings together. Highlight it on the board view.</p>
  <div class="net-layout">
    <div class="card net-list"><h2>Nets (${all.length})</h2>
      <div style="max-height:520px;overflow-y:auto">
      ${all.map((n) => `<button class="net-item ${n === net ? "on" : ""}" data-net="${esc(n)}"><span class="mono">${esc(n)}</span><span class="muted small">${esc(count(n))}</span></button>`).join("") || `<p class="muted small">No nets found.</p>`}
      </div>
    </div>
    <div class="card net-detail">
      ${net ? `
      <div class="toolbar"><h2 style="margin:0">${esc(net)}</h2>
        <button class="primary small" data-net-board="${esc(net)}">Highlight on board</button></div>
      <div class="net-sections">
        <div><h3>Schematic pins (${pins.length})</h3>${pins.length ? `<div class="chips">${pins.map((p) => `<span class="chip on mono">${esc(p)}</span>`).join("")}</div>` : `<p class="muted small">No schematic pins recorded for this net.</p>`}</div>
        <div><h3>PCB pads (${pads.length})</h3>${pads.length ? `<div style="overflow-x:auto"><table><tr><th>Ref</th><th>Pad</th><th>X</th><th>Y</th><th>Layer</th></tr>${pads.map((p: any) => `<tr><td>${esc(p.ref)}</td><td>${esc(p.number)}</td><td>${num(p.x, 2)}</td><td>${num(p.y, 2)}</td><td class="small">${esc((p.layers || []).join(", "))}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No PCB pads on this net.</p>`}</div>
        <div><h3>Tracks (${tracks.length}) &middot; ${num(tracks.reduce((a: number, t: any) => a + trackLength(t), 0), 2)} mm</h3>${tracks.length ? `<div style="overflow-x:auto"><table><tr><th>Layer</th><th>Width</th><th>Length</th><th>Line</th></tr>${tracks.map((t: any) => `<tr><td>${esc(t.layer)}</td><td>${num(t.width, 2)} mm</td><td>${num(trackLength(t), 2)} mm</td><td>${esc(String(t.line || ""))}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No tracks on this net.</p>`}</div>
        <div><h3>Vias (${vias.length})</h3>${vias.length ? `<div style="overflow-x:auto"><table><tr><th>X</th><th>Y</th><th>Size</th><th>Drill</th><th>Layers</th></tr>${vias.map((v: any) => `<tr><td>${num(v.x, 2)}</td><td>${num(v.y, 2)}</td><td>${num(v.size, 2)}</td><td>${num(v.drill, 2)}</td><td class="small">${esc((v.layers || []).join(", "))}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No vias on this net.</p>`}</div>
        <div><h3>Zones (${zones.length})</h3>${zones.length ? zones.map((z: any) => `<div class="small">${esc(z.net)} &middot; layers ${esc((z.layers || []).join(", "))}${z.keepout ? " &middot; keepout" : ""}</div>`).join("") : `<p class="muted small">No zones on this net.</p>`}</div>
        <div><h3>Findings (${findings.length})</h3>${findings.length ? findings.map((f: any) => `<div class="checkline" data-fid="${esc(f.id)}" style="cursor:pointer">${badge(f.state)}<span class="name">${esc(f.title)}</span></div>`).join("") : `<p class="muted small">No findings reference this net.</p>`}</div>
      </div>` : `<p class="muted">Select a net from the list.</p>`}
    </div>
  </div>`;
}

function viewer3DView() {
  const ir = S.ir;
  if (!ir || !ir.board) return `<h1>3D viewer</h1><p class="sub">No board geometry available. Run verification first.</p>`;
  const b = ir.board;
  const models = (b.footprints || []).reduce((n: number, f: any) => n + (f.models || []).filter((m: any) => m.bbox).length, 0);
  return `
  <h1>3D viewer &middot; ${esc(b.file)}</h1>
  <p class="sub">Drag to rotate, scroll to zoom. The view draws the board box and parsed 3D model bounding boxes. It is an approximation, not exact STEP/WRL geometry.</p>
  <div class="card">
    <div class="toolbar"><button class="ghost small" id="reset3d">Reset view</button><span class="muted small">${models} model bounding box(es) &middot; board thickness ${num(b.thickness, 2)} mm</span></div>
    <canvas id="viewer3dc"></canvas>
  </div>`;
}

function manufacturingView() {
  const ir = S.ir;
  if (!ir) return `<h1>Gerber & drill</h1><p class="sub">No manufacturing data.</p>`;
  const gerbers = ir.gerbers || [];
  const drills = ir.drills || [];
  return `
  <h1>Gerber & drill inspection</h1>
  <p class="sub">Parsed fabrication outputs. Native design files stay the source of design intent; exports are validated as the files a fabricator would receive.</p>
  <div class="card"><h2>Gerber layers (${gerbers.length})</h2>
    <table><tr><th>File</th><th>Layer</th><th>Units</th><th>Extents (mm)</th><th>Draws</th><th>Flashes</th><th>Regions</th><th>Draw length</th><th>Warnings</th></tr>
    ${gerbers.map((g: any) => `<tr><td class="mono">${esc(g.file)}</td><td>${g.layer ? `<span class="chip on">${esc(g.layer)}</span>` : `<span class="badge b-INCONCLUSIVE">ambiguous</span>`}</td><td>${esc(g.units)}</td>
    <td class="mono small">${g.extents ? g.extents.map((v: number) => num(v, 2)).join(", ") : "-"}</td><td>${g.stats.draws}</td><td>${g.stats.flashes}</td><td>${g.stats.regions}</td><td>${num(g.stats.draw_length_mm, 2)} mm</td><td class="small muted">${esc((g.warnings || []).join("; "))}</td></tr>`).join("")}
    </table></div>
  <div class="card"><h2>Drill files (${drills.length})</h2>
    <table><tr><th>File</th><th>Plating</th><th>Source</th><th>Units / format</th><th>Tools</th><th>Hits</th><th>Slots</th><th>Extents</th></tr>
    ${drills.map((d: any) => `<tr><td class="mono">${esc(d.file)}</td><td>${d.plating === "ambiguous" ? `<span class="badge b-INCONCLUSIVE">ambiguous</span>` : `<span class="badge b-${d.plating === "PTH" ? "PASS" : "WARNING"}">${esc(d.plating)}</span>`}</td><td>${esc(d.plating_source)}</td><td>${esc(d.units)} ${esc(d.format)}</td>
    <td class="small">${Object.entries(d.tools || {}).map(([k, v]: any) => `${esc(k)}=${num(v, 2)}mm`).join(", ")}</td><td>${(d.hits || []).length}</td><td>${(d.slots || []).length}</td><td class="mono small">${d.extents ? d.extents.map((v: number) => num(v, 2)).join(", ") : "-"}</td></tr>`).join("")}
    </table></div>
  <div class="card"><h2>Drill map</h2><canvas id="drillcanvas" role="img" aria-label="Drill map of parsed Excellon hits"></canvas></div>`;
}

function assemblyView() {
  const ir = S.ir;
  if (!ir) return `<h1>BOM & placement</h1><p class="sub">No assembly data.</p>`;
  return `
  <h1>BOM & pick-and-place reconciliation</h1>
  <p class="sub">Parsed assembly artifacts compared with PCB footprints in the results checks.</p>
  <div class="row">
    <div class="card col"><h2>BOM lines (${(ir.bom || []).length})</h2>
      <table><tr><th>Refs</th><th>Value</th><th>Footprint</th><th>MPN</th><th>Qty</th></tr>
      ${(ir.bom || []).map((l: any) => `<tr><td>${esc(l.refs.join(", "))}</td><td>${esc(l.value)}</td><td class="small">${esc(l.footprint)}</td><td class="small">${esc(l.mpn)}</td><td>${l.qty}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">No BOM file</td></tr>`}
      </table></div>
    <div class="card col"><h2>Placement rows (${(ir.placements || []).length})</h2>
      <table><tr><th>Ref</th><th>X</th><th>Y</th><th>Rot</th><th>Side</th></tr>
      ${(ir.placements || []).map((r: any) => `<tr><td>${esc(r.ref)}</td><td>${num(r.x)}</td><td>${num(r.y)}</td><td>${num(r.rot, 1)}</td><td>${esc(r.side)}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">No placement file</td></tr>`}
      </table></div>
  </div>
  <div class="card"><h2>PCB footprints (${(ir.board?.footprints || []).length})</h2>
    <table><tr><th>Ref</th><th>Value</th><th>Footprint</th><th>X</th><th>Y</th><th>Rot</th><th>Side</th><th>3D model</th></tr>
    ${(ir.board?.footprints || []).map((f: any) => `<tr><td><b>${esc(f.ref)}</b></td><td>${esc(f.value)}</td><td class="small">${esc(f.fp_name)}</td><td>${num(f.x, 2)}</td><td>${num(f.y, 2)}</td><td>${num(f.rot, 1)}</td><td>${esc(f.side)}</td>
    <td class="small">${(f.models || []).map((m: any) => `${esc(m.path)} ${m.exists ? badge("PASS") : badge("FAIL")}`).join("<br>") || "<span class='muted'>none</span>"}</td></tr>`).join("")}
    </table></div>`;
}

function bomAssistantView() {
  const ir = S.ir;
  if (!ir) return `<h1>BOM assistant</h1><p class="sub">No parsed assembly data available. Run verification first.</p>`;
  const schByRef: Record<string, any> = {};
  for (const sym of ir.schematic?.symbols || []) schByRef[sym.ref] = sym;
  const pcbRefs = new Set<string>((ir.board?.footprints || []).map((f: any) => f.ref));
  const dsKeys = ["datasheet", "data sheet", "datasheet url", "datasheet link"];
  const findField = (obj: any, keys: string[]) => {
    if (!obj) return "";
    for (const k of Object.keys(obj)) {
      if (keys.includes(k.toLowerCase().trim())) return String(obj[k] || "");
    }
    return "";
  };
  const parts = (ir.bom || []).map((line: any) => {
    const syms = (line.refs || []).map((r: string) => schByRef[r]).filter(Boolean);
    const dsFromSch = syms.map((s: any) => findField(s.fields, dsKeys)).find(Boolean) || "";
    const dsFromBom = findField(line.raw, dsKeys);
    const datasheet = dsFromBom || dsFromSch;
    const refsOnPcb = (line.refs || []).filter((r: string) => pcbRefs.has(r)).length;
    return {
      refs: line.refs || [], value: line.value || "", footprint: line.footprint || "", mpn: line.mpn || "",
      qty: line.qty, datasheet, datasheetSource: dsFromBom ? "BOM" : (dsFromSch ? "schematic" : ""),
      refsOnPcb, refsTotal: (line.refs || []).length, line: line.line,
    };
  });
  const q = (S.bomSearch || "").toLowerCase().trim();
  const shown = parts.filter((p: any) => !q || `${p.refs.join(" ")} ${p.value} ${p.footprint} ${p.mpn} ${p.datasheet}`.toLowerCase().includes(q));
  const missingMpn = parts.filter((p: any) => !p.mpn).length;
  const missingDs = parts.filter((p: any) => !p.datasheet).length;
  return `
  <h1>BOM assistant</h1>
  <p class="sub">Local BOM part metadata helper. It matches BOM lines with schematic fields and PCB footprints. It does not call any external or AI service. Datasheet extraction from uploaded PDFs is a separate, secured feature.</p>
  <div class="card">
    <div class="toolbar">
      <label class="small muted">Search <input id="bomsearch" value="${esc(S.bomSearch)}" placeholder="ref, value, MPN, footprint..." style="margin-left:6px" /></label>
      <span class="badge b-${missingMpn ? "WARNING" : "PASS"}">${missingMpn} missing MPN</span>
      <span class="badge b-${missingDs ? "WARNING" : "PASS"}">${missingDs} missing datasheet link</span>
    </div>
    <div style="overflow-x:auto"><table><tr><th>Refs</th><th>Value</th><th>Footprint</th><th>MPN</th><th>Qty</th><th>PCB match</th><th>Datasheet</th></tr>
    ${shown.map((p: any) => `<tr><td>${esc(p.refs.join(", "))}</td><td>${esc(p.value)}</td><td class="small">${esc(p.footprint)}</td><td class="small">${esc(p.mpn) || "<span class='muted'>missing</span>"}</td><td>${p.qty}</td><td>${p.refsOnPcb}/${p.refsTotal} ${p.refsOnPcb === p.refsTotal ? badge("PASS") : badge("FAIL")}</td><td class="small">${p.datasheet ? ((p.datasheet.startsWith("http://") || p.datasheet.startsWith("https://")) ? `<a href="${esc(p.datasheet)}" target="_blank" rel="noopener noreferrer">datasheet</a>` : esc(p.datasheet)) + ` <span class="muted">(${esc(p.datasheetSource)})</span>` : "<span class='muted'>not set</span>"}</td></tr>`).join("") || `<tr><td colspan="7" class="muted">No BOM lines match the search.</td></tr>`}
    </table></div>
  </div>`;
}

function simulationView() {
  const wfs = S.waveforms || {};
  const keys = Object.keys(wfs);
  if (!keys.length) {
    return `<h1>Simulation viewer</h1><p class="sub">No simulated or analytically estimated circuits in this run.</p>
    <div class="card"><p class="muted">Run a profile that includes the simulation check (${(() => { const ps = Object.entries(S.profiles?.profiles || {}).filter(([, p]: any) => (p.checks || []).includes("simulation")).map(([k]) => k); return ps.length ? ps.map((p) => `<b>${esc(p)}</b>`).join(", ") : "see Fabrication profiles"})}) to enable passive circuit extraction. If ngspice is not installed, circuits are computed with analytical estimates and clearly labeled as estimates.</p></div><div id="adapters-slot"></div>`;
  }
  if (!S.simCircuit || !wfs[S.simCircuit]) S.simCircuit = keys[0];
  const wf = wfs[S.simCircuit];
  return `
  <h1>Simulation viewer</h1>
  <p class="sub">Every result is labeled as simulated, analytically estimated, static geometry check or physically measured. Software results are not physical measurements.</p>
  <div class="card">
    <div class="toolbar">
      <label class="small muted">Circuit <select id="simselect">${keys.map((k) => `<option value="${esc(k)}" ${S.simCircuit === k ? "selected" : ""}>${esc(wfs[k].title || k)}</option>`).join("")}</select></label>
      <span class="badge b-${wf.source === "simulated" ? "PASS" : "WARNING"}">${esc(wf.source)}</span>
    </div>
    ${wf.simulation_error ? `<div class="card" style="border-color:#d29922;margin-top:10px"><b>ngspice ${esc(wf.simulation_error.kind || "failure")}</b><pre class="small" style="white-space:pre-wrap">${esc(wf.simulation_error.message || "")}</pre><p class="small muted">Analytical estimate shown instead; this is not a SPICE result.</p></div>` : ""}
    <canvas id="wavecanvas" role="img" aria-label="Simulation waveform for ${esc(wf.title || S.simCircuit)}"></canvas>
    <div class="row" style="margin-top:12px">
      <div class="col"><h3>Metrics</h3><div class="kv">${Object.entries(wf.metrics || {}).map(([k, v]: any) => `<div class="k">${esc(k)}</div><div class="mono">${esc(typeof v === "number" ? v.toPrecision(6) : String(v))}</div>`).join("")}</div></div>
      <div class="col"><h3>Assumptions and limits</h3><ul class="small muted">${(wf.assumptions || []).map((a: string) => `<li>${esc(a)}</li>`).join("")}<li>Evidence type: ${esc(wf.evidence_type || wf.source)}</li></ul></div>
    </div>
  </div>
  <div id="adapters-slot"></div>`;
}

function testbenchView() {
  const d = S.testbenches;
  if (!d) return `<h1>SPICE testbench builder</h1><p class="sub">Generating safe passive-circuit testbenches from the schematic...</p><div class="card"><p class="muted">No uploaded .lib/.cir files are included. No .control block is generated.</p></div>`;
  if (!d.testbenches?.length) return `<h1>SPICE testbench builder</h1><p class="sub">No passive circuits found in the schematic.</p><div class="card"><p class="muted">${esc((d.warnings || []).join("; ") || "The schematic has no supported passive circuit (RC, RL, LC or divider).")}</p></div>`;
  if (!S.testbenchSelected || !d.testbenches.some((t: any) => t.id === S.testbenchSelected)) S.testbenchSelected = d.testbenches[0].id;
  const tb = d.testbenches.find((t: any) => t.id === S.testbenchSelected) || d.testbenches[0];
  return `
  <h1>SPICE testbench builder</h1>
  <p class="sub">Netlists are generated by PCB Sentinel from the parsed schematic. Uploaded .lib/.cir files are never included. No .control block is generated. Component values must be finite and positive.</p>
  ${(d.warnings || []).length ? `<div class="card"><b>Warnings</b><ul class="small">${d.warnings.map((w: string) => `<li>${esc(w)}</li>`).join("")}</ul></div>` : ""}
  <div class="tb-layout">
    <div class="card"><h2>Testbenches (${d.count})</h2>
      ${d.testbenches.map((t: any) => `<button class="tb-item ${t.id === tb.id ? "on" : ""}" data-tb="${esc(t.id)}"><span class="mono">${esc(t.id)}</span><span class="muted small">${esc(t.type)}</span></button>`).join("")}
    </div>
    <div class="card">
      <div class="toolbar"><h2 style="margin:0">${esc(tb.id)}</h2><button class="ghost small" id="copytb">Copy netlist</button></div>
      <div class="small muted" style="margin-bottom:8px">Type: ${esc(tb.type)} &middot; input net: <span class="mono">${esc(tb.input)}</span> &middot; output net: <span class="mono">${esc(tb.output)}</span> &middot; components: ${esc((tb.components || []).join(", "))}</div>
      <pre class="tbnet mono">${esc(tb.netlist)}</pre>
    </div>
  </div>`;
}

function datasheetsView() {
  const list = S.dsList || [];
  const cards = list.map((d: any) => {
    const id = esc(d.id);
    const ver = d.manual_verification;
    const state = d.verified ? badge("PASS") : badge("WARNING");
    const warnings = (d.warnings || []).map((w: string) => `<li>${esc(w)}</li>`).join("");
    const matches = (d.bom_matches || []).map((m: any) => `<tr><td>${esc((m.refs || []).join(", "))}</td><td>${esc(m.value)}</td><td class="small">${esc(m.mpn || "missing")}</td><td>${m.matched ? badge("PASS") : badge("NOT_APPLICABLE")}</td><td>${m.source_page ? `p. ${esc(m.source_page)}` : "&mdash;"}</td><td class="small">${esc(m.reason)}</td></tr>`).join("");
    const ratings = (d.ratings || []).map((r: any) => `<tr><td class="small">${esc(r.category)}</td><td>${esc(r.parameter)}</td><td class="mono">${esc(r.value)}</td><td>p. ${esc(r.source_page)}</td><td>${badge(r.confidence === "high" ? "PASS" : "WARNING")} <span class="small muted">${esc(r.confidence)}</span></td></tr>`).join("");
    const mpns = (d.mpns || []).map((m: any) => `<li class="mono">${esc(m.value)} <span class="muted small">(p. ${esc(m.source_page)}, ${esc(m.confidence)})</span></li>`).join("");
    const pins = (d.pinout || []).map((p: any) => `<li>${esc(p.description)} <span class="muted small">(p. ${esc(p.source_page)}, ${esc(p.confidence)})</span></li>`).join("");
    const pkgs = (d.packages || []).map((p: any) => `<li class="mono">${esc(p.package)} <span class="muted small">(p. ${esc(p.source_page)})</span></li>`).join("");
    return `<div class="card">
      <div class="toolbar"><h2 style="margin:0">${esc(d.file?.name || "datasheet.pdf")}</h2>${state}<span class="small muted">${esc(d.id)} &middot; ${esc(d.file?.pages)} page(s) &middot; ${esc(d.file?.size_bytes)} bytes</span></div>
      <div class="small muted" style="margin:6px 0">SHA-256: <span class="mono">${esc(d.file?.sha256)}</span> &middot; ${esc(d.parser)}</div>
      <div class="small muted" style="margin-bottom:8px">${esc(d.security)}</div>
      ${warnings ? `<details open><summary><b>Warnings (${(d.warnings || []).length})</b></summary><ul class="small" style="margin:6px 0 0 18px">${warnings}</ul></details>` : ""}
      <h3>BOM matching</h3>
      <div style="overflow-x:auto"><table><tr><th>Refs</th><th>Value</th><th>MPN</th><th>Match</th><th>Source page</th><th>Reason</th></tr>${matches || `<tr><td colspan="6" class="muted">No BOM lines in this job.</td></tr>`}</table></div>
      <h3>Ratings and absolute maximums (candidate values)</h3>
      <div style="overflow-x:auto"><table><tr><th>Category</th><th>Parameter</th><th>Value</th><th>Page</th><th>Confidence</th></tr>${ratings || `<tr><td colspan="5" class="muted">No ratings parsed. Check the PDF manually.</td></tr>`}</table></div>
      <div class="grid2" style="margin-top:10px">
        <div><h3>MPNs</h3>${mpns ? `<ul class="small" style="margin:4px 0 0 18px">${mpns}</ul>` : `<p class="muted small">No MPN parsed.</p>`}<h3>Packages</h3>${pkgs ? `<ul class="small" style="margin:4px 0 0 18px">${pkgs}</ul>` : `<p class="muted small">No package parsed.</p>`}</div>
        <div><h3>Pinout</h3>${pins ? `<ul class="small" style="margin:4px 0 0 18px">${pins}</ul>` : `<p class="muted small">No pinout parsed.</p>`}</div>
      </div>
      <h3>Manual verification</h3>
      <p class="small">${ver ? `Last set ${esc(ver.at)}: <b>${ver.verified ? "manually verified" : "not verified"}</b>${ver.note ? ` &mdash; ${esc(ver.note)}` : ""}` : "Extracted values are not verified. Check each value against its source page before design use."}</p>
      <div class="toolbar"><input id="dsnote-${id}" maxlength="500" placeholder="Verification note (optional)" value="${esc(ver?.note || "")}" /><button class="primary small" data-ds-verify="${id}" data-ds-verified="1">Mark manually verified</button><button class="ghost small" data-ds-verify="${id}" data-ds-verified="0">Clear verification</button></div>
    </div>`;
  }).join("");
  return `
  <h1>Datasheet PDF extraction</h1>
  <p class="sub">Secure local PDF parsing for this job. Uploaded files are untrusted: only passive text is read, active/embedded content is rejected, the raw file is not kept, and no external or AI service is called. Every value is a candidate that needs manual verification.</p>
  <div class="card"><h2>Upload a datasheet PDF</h2>
    <p class="small muted">Accepted: .pdf, application/pdf, %PDF- signature, max ${esc(datasheetLimitLabel)}. Encrypted PDFs and active content are refused.</p>
    <div class="toolbar"><input type="file" id="dsfile" accept="application/pdf,.pdf" ${S.dsBusy ? "disabled" : ""} /><span class="small muted">${S.dsBusy ? "Parsing locally..." : "Extraction runs on this machine."}</span></div>
  </div>
  ${cards || `<div class="card"><p class="muted">No datasheets extracted for this job yet. Extract a PDF to see MPN matching, ratings, pinout and package candidates with source pages.</p></div>`}`;
}

const datasheetLimitLabel = "10 MB / 80 pages";

function reportsView() {
  const job = S.job;
  if (!job) return `<h1>Reports</h1><p class="sub">No job loaded.</p>`;
  const jid = esc(job.id);
  const ready = job.status === "completed";
  return `
  <h1>Reports & history</h1>
  <p class="sub">Every report includes scope, coverage, tool versions, input hashes and limitations. Report file hashes are stored with the job.</p>
  <div class="card"><h2>Download</h2>
    <div class="toolbar">
      ${ready ? `<a href="/api/jobs/${jid}/report?format=html" target="_blank"><button class="primary">HTML report</button></a>
      <a href="/api/jobs/${jid}/report?format=pdf" target="_blank"><button class="ghost">PDF report</button></a>
      <a href="/api/jobs/${jid}/report?format=json" target="_blank"><button class="ghost">JSON report</button></a>
      <a href="/api/jobs/${jid}/report?format=csv" target="_blank"><button class="ghost">Findings CSV</button></a>
      <a href="/api/jobs/${jid}/bundle"><button class="primary">Result bundle ZIP</button></a>` : `<span class="muted">Reports are available after the job completes.</span>`}
    </div>
    <div class="kv small">${Object.entries(job.report_hashes || {}).map(([k, v]: any) => `<div class="k">${esc(k)}</div><div class="mono muted">${esc(String(v))}</div>`).join("")}</div>
  </div>
  <div class="card"><h2>Input hashes (SHA-256)</h2>
    <table><tr><th>File</th><th>SHA-256</th></tr>${Object.entries(job.input_hashes || {}).sort().map(([k, v]: any) => `<tr><td class="mono">${esc(String(k))}</td><td class="mono muted">${esc(String(v).slice(0, 20))}…</td></tr>`).join("")}</table></div>
  <div class="card"><h2>Job history</h2>
    <table><tr><th>Job</th><th>Profile</th><th>Status</th><th>Gate</th><th>Finished</th><th></th></tr>
    ${(S.history.length ? S.history : []).map((j: any) => `<tr><td class="mono">${esc(j.id)}</td><td>${esc(j.profile)}</td><td>${esc(j.status)}</td><td>${gateBadge(j.gate)}</td><td class="muted small">${esc(j.finished_at || "")}</td><td><button class="ghost small" data-open-job="${esc(j.id)}">Open</button></td></tr>`).join("") || `<tr><td colspan="6" class="muted">No jobs yet.</td></tr>`}
    </table></div>`;
}

// ---------------- render & bindings ----------------

function render() {
  if (S.boardCleanup) { S.boardCleanup(); S.boardCleanup = null; }
  if (S.view3dCleanup && S.view !== "viewer3d") { S.view3dCleanup(); S.view3dCleanup = null; }
  let mainHtml = "";
  switch (view()) {
    case "import": mainHtml = importView(); break;
    case "project": mainHtml = projectView(); break;
    case "live": mainHtml = liveView(); break;
    case "results": mainHtml = resultsView(); break;
    case "board": mainHtml = boardView(); break;
    case "nets": mainHtml = netExplorerView(); break;
    case "viewer3d": mainHtml = viewer3DView(); break;
    case "heatmap": mainHtml = heatmapView(); break;
    case "manufacturing": mainHtml = manufacturingView(); break;
    case "panel": mainHtml = panelView(); break;
    case "assembly": mainHtml = assemblyView(); break;
    case "bomassist": mainHtml = bomAssistantView(); break;
    case "datasheets": mainHtml = datasheetsView(); break;
    case "simulation": mainHtml = simulationView(); break;
    case "testbench": mainHtml = testbenchView(); break;
    case "advisors": mainHtml = advisorsView(); break;
    case "fabtools": mainHtml = fabToolsView(); break;
    case "specialists": mainHtml = specialistsView(); break;
    case "insights": mainHtml = insightsView(); break;
    case "structure": mainHtml = structureView(); break;
    case "collab": mainHtml = collabView(); break;
    case "reports": mainHtml = reportsView(); break;
    case "compare": mainHtml = compareView(); break;
    case "history": mainHtml = historyView(); break;
    default: mainHtml = importView();
  }
  const navBtn = ([id, label]: string[]) => `<button class="navbtn ${S.view === id ? "active" : ""}" data-nav="${id}" aria-label="${esc(label)}" ${S.view === id ? 'aria-current="page"' : ""} ${needsJob(id) && !S.jobId ? "disabled" : ""}>${icon(id)}<span class="lbl">${label}</span>${id === "results" && S.findings.length ? `<span class="navpill" aria-label="${S.findings.filter((f: any) => f.state === "FAIL" || f.state === "WARNING").length} open findings">${S.findings.filter((f: any) => f.state === "FAIL" || f.state === "WARNING").length}</span>` : ""}</button>`;
  const NAV_GROUPS: [string, string[]][] = [
    ["Workspace", ["import", "project", "live"]],
    ["Inspect", ["results", "board", "nets", "viewer3d", "heatmap"]],
    ["Manufacturing", ["manufacturing", "panel", "assembly", "bomassist", "datasheets", "fabtools"]],
    ["Simulate", ["simulation", "testbench", "specialists", "advisors"]],
    ["Review & release", ["insights", "structure", "collab", "compare", "history", "reports"]],
  ];
  const nav = NAV_GROUPS.map(([title, ids]) => `<div class="nav-group">${title}</div><div class="nav-trace">${ids.map((id) => VIEWS.find((v) => v[0] === id)).filter(Boolean).map((v) => navBtn(v as string[])).join("")}</div>`).join("");
  const tc = S.toolchain || {};
  const toolChips = ["kicad-cli", "ngspice"].map((k) => {
    const t = tc[k];
    if (!t) return "";
    const v = t.available ? String(t.version || "").split(" ")[0] : "not installed";
    return `<span class="toolchip ${t.available ? "on" : "off"}" title="${esc(t.note || t.version || k)}"><i></i>${esc(k)} &middot; ${esc(v)}</span>`;
  }).join("");
  const currentLabel = VIEWS.find((v) => v[0] === S.view)?.[1] || "";
  const topbar = `<div class="topbar"><button class="menubtn" data-menu aria-label="Open menu" aria-controls="sidebar" aria-expanded="false"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button><div class="crumb"><span class="slash">/</span><b>${esc(S.project?.name || "No project")}</b><span class="slash">/</span><span>${esc(currentLabel)}</span></div><button class="palette-trigger" data-open-palette aria-label="Open command palette (Control K)"><span>Jump to&hellip;</span><kbd>Ctrl K</kbd></button>${toolChips}${S.jobId ? `<span class="toolchip on"><i></i>job ${esc(S.jobId)}</span>` : ""}</div>`;
  const app = $("#app")!;
  app.innerHTML = `<div class="scrim" data-menu-close></div><div class="sidebar" id="sidebar">\n      <div class="brand">${LOGO}
      <div class="logo">PCB <span>Sentinel</span><small>verification cockpit &middot; v${esc(S.toolchain?.version || "1.4.0")}</small></div></div>
      <nav class="navlist" aria-label="Views">${nav}</nav>
      <div class="side-foot"><span class="dot"></span>Local-first &middot; files stay here<br>No fake PASS. No 100% guarantee.</div>
    </div>
    <div class="main" id="mainwrap">${topbar}<div class="content view-enter" id="main">${mainHtml}</div></div>`;
  bind();
  if (S.view === "compare") bindCompare();
  if (S.view === "panel") bindPanel();
  if (S.view === "history") bindHistory();
  runAnimations($("#main") || document);
  if (S.view === "simulation") drawSim();
  if (S.view === "board") mountBoardActive();
  if (S.view === "viewer3d") mount3DActive();
  if (S.view === "heatmap") bindHeatmap();
  if (S.view === "advisors" || S.view === "fabtools" || S.view === "structure" || S.view === "collab") bindToolkit();
  if (S.view === "insights") bindInsights();
  if (S.view === "specialists") bindSpecialists();
  if (S.view === "manufacturing") drawDrills();
  if (S.view === "simulation") mountAdapters();
  if (S.view === "testbench") mountTestbench();
  mountAssistant();
  if (S.view === "datasheets") bindDatasheets();
}

function renderLive() {
  if (S.view !== "live") return;
  const main = $("#main");
  if (!main) return;
  main.innerHTML = liveView();
  bind();
}

function setMenu(open: boolean) {
  $("#app")?.classList.toggle("menu-open", open);
  $("[data-menu]")?.setAttribute("aria-expanded", String(open));
}

function bind() {
  $("[data-menu]")?.addEventListener("click", () => { setMenu(true); ($(".navbtn.active") || $(".navbtn"))?.focus(); });
  $("[data-menu-close]")?.addEventListener("click", () => setMenu(false));
  $("#sidebar")?.addEventListener("keydown", (e) => { if ((e as KeyboardEvent).key === "Escape") { setMenu(false); $("[data-menu]")?.focus(); } });
  $$("[data-goto]").forEach((b) => b.addEventListener("click", () => setView(b.dataset.goto!)));
  $$("[data-scroll]").forEach((b) => b.addEventListener("click", () => {
    const t = document.getElementById(b.dataset.scroll!);
    if (t) { t.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }); t.setAttribute("tabindex", "-1"); (t as HTMLElement).focus({ preventScroll: true }); }
  }));
  $$("[data-nav]").forEach((b) => b.addEventListener("click", () => { setMenu(false); S.view = (b as HTMLElement).dataset.nav; render(); }));
  $("#toggleprojects")?.addEventListener("click", () => { S.showAllProjects = !S.showAllProjects; render(); });
  $$("[data-open-project]").forEach((b) => b.addEventListener("click", async () => { await openProject((b as HTMLElement).dataset.openProject!); }));
  $$("[data-open-job]").forEach((b) => b.addEventListener("click", async () => { await loadJob((b as HTMLElement).dataset.openJob!, true); }));
  $$("[data-select-cand]").forEach((b) => b.addEventListener("click", async () => {
    try {
      const pid = (b as HTMLElement).dataset.pid!;
      const cid = (b as HTMLElement).dataset.selectCand!;
      await apiPost(`/api/projects/${pid}/select`, { candidate_id: cid });
      await openProject(pid);
      S.view = "project"; render();
      toast("Project selected");
    } catch (e: any) { toast(e.message, true); }
  }));
  const dz = $("#dropzone");
  const input = $("#zipfile") as HTMLInputElement | null;
  if (dz && input) {
    dz.addEventListener("click", () => input.click());
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("drag"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault(); dz.classList.remove("drag");
      const f = (e as DragEvent).dataTransfer?.files?.[0];
      if (f) doImport(f);
    });
    input.addEventListener("change", () => { if (input.files?.[0]) doImport(input.files[0]); });
  }
  const start = $("#startjob");
  if (start) start.addEventListener("click", startJob);
  const cancel = $("#canceljob");
  if (cancel) cancel.addEventListener("click", async () => { try { await apiPost(`/api/jobs/${S.jobId}/cancel`, {}); toast("Cancellation requested"); } catch (e: any) { toast(e.message, true); } });
  // results filters
  const fs = $("#fstate") as HTMLSelectElement | null;
  if (fs) fs.addEventListener("change", () => { S.filter.state = fs.value; render(); });
  const fsev = $("#fsev") as HTMLSelectElement | null;
  if (fsev) fsev.addEventListener("change", () => { S.filter.severity = fsev.value; render(); });
  const ft = $("#ftext") as HTMLInputElement | null;
  if (ft) {
    ft.addEventListener("change", () => { S.filter.text = ft.value; render(); });
    ft.addEventListener("keydown", (e) => { if (e.key === "Enter") { S.filter.text = ft.value; render(); } });
  }
  $$("#findinglist .finding, [data-fid]").forEach((el) => el.addEventListener("click", (ev) => {
    const fid = (el as HTMLElement).dataset.fid;
    if (!fid) return;
    if (S.view === "board") {
      S.board.selectedFindingId = fid;
      $("#boarddetail")!.innerHTML = findingDetail(S.findings.find((f: any) => f.id === fid));
      mountBoardActive();
      return;
    }
    S.selectedFindingId = fid;
    render();
  }));
  const sob = $("#showonboard");
  if (sob) sob.addEventListener("click", () => {
    S.board.selectedFindingId = (sob as HTMLElement).dataset.fid!;
    S.board.zoom = 1.6; S.board.panX = 0; S.board.panY = 0;
    S.view = "board"; render();
  });
  const apply = $("#applyrepairs");
  if (apply) apply.addEventListener("click", applyRepairs);
  const fn = $("#fixnext");
  if (fn) fn.addEventListener("click", fixNext);
  const sa = $("#selectallrepairs");
  if (sa) sa.addEventListener("click", () => {
    $$(".repair-cb").forEach((cb) => { (cb as HTMLInputElement).checked = !(cb as HTMLInputElement).disabled; });
    toast("Selected all proposed repairs");
  });
  $$("[data-preview-repair]").forEach((b) => b.addEventListener("click", () => {
    const a = (S.job?.repair_plan || []).find((x: any) => x.id === (b as HTMLElement).dataset.previewRepair);
    if (a) showRepairPreview(a);
  }));
  $$("[data-undo-txn]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmModal("Undo this repair and restore the previous findings state?"))) return;
    try { await apiPost(`/api/jobs/${S.jobId}/repairs/undo`, { txn_id: (b as HTMLElement).dataset.undoTxn }); toast("Repair undone"); await loadJob(S.jobId, true); } catch (e: any) { toast(e.message, true); }
  }));
  $$("[data-toggle-txn]").forEach((b) => b.addEventListener("click", () => {
    const el = document.getElementById("diff-" + (b as HTMLElement).dataset.toggleTxn);
    if (el) el.style.display = el.style.display === "none" ? "block" : "none";
  }));
  $$("[data-cell]").forEach((el) => el.addEventListener("click", () => {
    const cid = el.dataset.cell!;
    S.findings = flattenFindings(S.job);
    const mine = S.findings.filter((f: any) => f.check_id === cid);
    if (!mine.length) { toast(`${el.title}. No findings to show.`); return; }
    S.filter = { state: "", severity: "", text: cid };
    S.selectedFindingId = mine[0].id;
    S.view = "results";
    render();
    document.getElementById("findings-card")?.scrollIntoView({ block: "start" });
  }));
  $$("[data-jumpcheck]").forEach((tr) => tr.addEventListener("click", () => {
    S.filter = { state: "", severity: "", text: "" };
    const cid = (tr as HTMLElement).dataset.jumpcheck!;
    S.findings = flattenFindings(S.job);
    const first = S.findings.find((f: any) => f.check_id === cid && f.state !== "PASS"); 
    if (first) S.selectedFindingId = first.id;
    render();
  }));
  $$("[data-layer]").forEach((b) => b.addEventListener("click", () => {
    const l = (b as HTMLElement).dataset.layer!;
    S.board.layers[l] = S.board.layers[l] === false ? true : false;
    render();
  }));
  const fit = $("#fitboard");
  if (fit) fit.addEventListener("click", () => { S.board.zoom = 1; S.board.panX = 0; S.board.panY = 0; render(); });
  const simsel = $("#simselect") as HTMLSelectElement | null;
  if (simsel) simsel.addEventListener("change", () => { S.simCircuit = simsel.value; render(); });

  $$("[data-net]").forEach((b) => b.addEventListener("click", () => { S.nets.selected = (b as HTMLElement).dataset.net || ""; render(); }));
  $$("[data-net-board]").forEach((b) => b.addEventListener("click", () => {
    S.board.selectedNet = (b as HTMLElement).dataset.netBoard || "";
    S.board.zoom = 1.6; S.board.panX = 0; S.board.panY = 0;
    S.view = "board"; render();
  }));
  const clearnet = $("#clearnet");
  if (clearnet) clearnet.addEventListener("click", () => { S.board.selectedNet = ""; render(); });
  const bs = $("#bomsearch") as HTMLInputElement | null;
  if (bs) {
    bs.addEventListener("change", () => { S.bomSearch = bs.value; render(); });
    bs.addEventListener("keydown", (e) => { if (e.key === "Enter") { S.bomSearch = bs.value; render(); } });
  }
  $$("[data-tb]").forEach((b) => b.addEventListener("click", () => { S.testbenchSelected = (b as HTMLElement).dataset.tb || ""; render(); }));
  const copyTb = $("#copytb");
  if (copyTb) copyTb.addEventListener("click", async () => {
    const tb = (S.testbenches?.testbenches || []).find((t: any) => t.id === S.testbenchSelected);
    if (!tb) return;
    try { await navigator.clipboard.writeText(tb.netlist); toast("Testbench netlist copied"); }
    catch { toast("Clipboard unavailable; select and copy the netlist manually.", true); }
  });
}

async function doImport(file: File) {
  if (!file.name.toLowerCase().endsWith(".zip")) { toast("Upload one complete project ZIP file.", true); return; }
  const prog = $("#uploadprog");
  const upbar = $("#upbar"); const upfill = $("#upfill");
  if (prog) prog.textContent = "Uploading...";
  if (upbar) upbar.style.display = "block";
  try {
    const data = await uploadZip(file, (p) => { if (prog) prog.textContent = `Uploading ${p}%`; if (upfill) upfill.style.width = `${p}%`; });
    S.lastImport = data;
    await refreshProjects();
    if (data.status === "ready") {
      S.project = data.project;
      toast("Project imported and inventory complete");
      await openProject(data.project.id);
      S.view = "project";
    } else {
      S.view = "import";
    }
    render();
  } catch (e: any) {
    toast(e.message, true);
    if (prog) prog.textContent = "";
    if (upbar) upbar.style.display = "none";
  }
}

async function startJob() {
  if (!S.project) return;
  S.run.profile = ($("#profile") as HTMLSelectElement)?.value || S.run.profile;
  S.run.manufacturer = ($("#manufacturer") as HTMLSelectElement)?.value || S.run.manufacturer;
  S.run.options = ($("#runoptions") as HTMLTextAreaElement)?.value || "";
  let options: any = {};
  if (S.run.options.trim()) {
    try { options = JSON.parse(S.run.options); }
    catch (e) { toast("Run options must be valid JSON.", true); return; }
  }
  const startBtn = $("#startjob") as HTMLButtonElement | null;
  if (startBtn) { startBtn.disabled = true; startBtn.textContent = "Starting verification..."; }
  try {
    const r = await apiPost(`/api/projects/${S.project.id}/jobs`, { profile: S.run.profile, manufacturer: S.run.manufacturer, options });
    S.jobId = r.job_id;
    S.job = null;
    S.findings = [];
    S.view = "live";
    render();
    await loadJob(r.job_id, true);
  } catch (e: any) { toast(e.message, true); if (startBtn) { startBtn.disabled = false; startBtn.textContent = "Start verification"; } }
}

async function applyRepairs() {
  const ids = $$(".repair-cb:checked").map((el) => (el as HTMLInputElement).value);
  if (!ids.length) { toast("Select at least one repair action.", true); return; }
  const ok = await confirmModal(`Apply ${ids.length} repair(s) to a NEW working copy? The original upload is not modified. Affected checks will re-run and the repair is rejected if it adds new errors.`);
  if (!ok) return;
  const applyBtn = $("#applyrepairs") as HTMLButtonElement | null;
  if (applyBtn) { applyBtn.disabled = true; applyBtn.textContent = "Applying and revalidating..."; }
  try {
    const r = await apiPost(`/api/jobs/${S.jobId}/repairs/apply`, { action_ids: ids, approve: true });
    const t = r.transaction;
    if (t.status === "applied") toast("Repair applied and revalidated");
    else toast("Repair rejected: " + (t.regression?.rejected_reason || "new errors introduced"), true);
    await loadJob(S.jobId, true);
  } catch (e: any) { toast(e.message, true); }
  finally { if (applyBtn) { applyBtn.disabled = false; applyBtn.textContent = "Approve and apply selected repairs"; } }
}

async function fixNext() {
  const auto = (S.job?.repair_plan || []).filter((a: any) => a.auto_applicable && a.status !== "applied");
  if (!auto.length) { toast("No auto-applicable repairs remaining.", true); return; }
  $$(".repair-cb").forEach((cb) => { (cb as HTMLInputElement).checked = false; });
  const target = auto[0];
  const cb = document.querySelector(`.repair-cb[value="${target.id}"]`) as HTMLInputElement | null;
  if (cb) cb.checked = true;
  toast(`Fixing next: ${target.title}`);
  await applyRepairs();
}

function showRepairPreview(a: any) {
  const overlay = document.createElement("div");
  overlay.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.55);display:grid;place-items:center;z-index:200;";
  const box = document.createElement("div");
  box.style.cssText = "background:#0f172a;border:1px solid #334155;border-radius:12px;padding:20px;max-width:560px;width:92%;color:#e2e8f0;box-shadow:0 20px 60px rgba(0,0,0,.5);max-height:80vh;overflow:auto;";
  const findings = (S.findings || []).filter((f: any) => (a.finding_ids || []).includes(f.id));
  box.innerHTML = `
    <h3 style="margin:0 0 10px">Repair preview</h3>
    <div class="muted small" style="margin-bottom:8px">${esc(a.tier)} &middot; ${esc(a.risk)} risk &middot; ${esc(a.status)}</div>
    <div style="margin-bottom:8px"><b>${esc(a.title)}</b></div>
    <div class="small" style="margin-bottom:8px">${esc(a.description)}</div>
    <div class="small mono" style="margin-bottom:8px">File: ${esc(a.file)}${a.params?.line ? ` &middot; line ${esc(String(a.params.line))}` : ""}</div>
    ${a.params && Object.keys(a.params).length ? `<div class="small muted" style="margin-bottom:8px">Params: <span class="mono">${esc(JSON.stringify(a.params))}</span></div>` : ""}
    ${findings.length ? `<div class="small" style="margin-top:8px"><b>Affected findings (${findings.length})</b><ul style="margin:4px 0 0 16px">${findings.map((f: any) => `<li>${esc(f.title)} <span class="muted">(${esc(f.check_id)})</span></li>`).join("")}</ul></div>` : ""}
    <div style="display:flex;justify-content:flex-end;margin-top:14px"><button id="rp-close" class="primary">Close</button></div>`;
  overlay.appendChild(box);
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  box.querySelector("#rp-close")!.addEventListener("click", close);
  overlay.addEventListener("click", (e) => { if (e.target === overlay) close(); });
}

function confirmModal(message: string): Promise<boolean> {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.55);display:grid;place-items:center;z-index:200;";
    const box = document.createElement("div");
    box.style.cssText = "background:#0f172a;border:1px solid #334155;border-radius:12px;padding:20px;max-width:420px;width:90%;color:#e2e8f0;box-shadow:0 20px 60px rgba(0,0,0,.5);";
    box.innerHTML = `<p style="margin:0 0 16px;line-height:1.5">${message.replace(/</g, "&lt;")}</p>
      <div style="display:flex;gap:8px;justify-content:flex-end">
        <button id="cm-cancel" class="ghost">Cancel</button>
        <button id="cm-ok" class="primary">Confirm</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    const cleanup = (v: boolean) => { overlay.remove(); resolve(v); };
    box.querySelector("#cm-cancel")!.addEventListener("click", () => cleanup(false));
    box.querySelector("#cm-ok")!.addEventListener("click", () => cleanup(true));
    overlay.addEventListener("click", (e) => { if (e.target === overlay) cleanup(false); });
  });
}

function mount3DActive() {
  if (S.view3dCleanup) { S.view3dCleanup(); S.view3dCleanup = null; }
  const canvas = $("#viewer3dc") as HTMLCanvasElement | null;
  if (!canvas || !S.ir?.board) return;
  S.view3dCleanup = bindBoard3D(canvas, S.ir, S.view3d);
  const reset = $("#reset3d");
  if (reset) reset.addEventListener("click", () => {
    S.view3d = { yaw: -0.65, pitch: 0.55, zoom: 1 };
    if (S.view3dCleanup) S.view3dCleanup();
    mount3DActive();
  });
}

function mountBoardActive() {
  const canvas = $("#boardcanvas") as HTMLCanvasElement | null;
  if (!canvas || !S.ir?.board) return;
  const located = S.findings.filter((f: any) => findingXY(f));
  // layer defaults
  for (const l of S.ir.board.copper_layers || []) if (S.board.layers[l] === undefined) S.board.layers[l] = true;
  S.board.selectedFindingId = S.board.selectedFindingId || S.selectedFindingId;
  S.boardCleanup = mountBoard(canvas, S.ir, located, S.board, (f) => {
    if (!f) return;
    S.board.selectedFindingId = f.id;
    S.selectedFindingId = f.id;
    const d = $("#boarddetail");
    if (d) d.innerHTML = findingDetail(f);
    mountBoardActive();
  });
}

async function mountTestbench() {
  if (!S.jobId || S.testbenchLoading) return;
  if (S.testbenchJob === S.jobId && S.testbenches) return;
  S.testbenchLoading = true;
  try {
    const d = await apiGet(`/api/jobs/${S.jobId}/testbenches`);
    S.testbenches = d; S.testbenchJob = S.jobId;
    S.testbenchSelected = d.testbenches?.[0]?.id || "";
  } catch (e: any) {
    S.testbenches = { testbenches: [], warnings: [e.message], count: 0 };
    S.testbenchJob = S.jobId;
  } finally {
    S.testbenchLoading = false;
  }
  if (S.view === "testbench") render();
}

function bindDatasheets() {
  const inp = $("#dsfile") as HTMLInputElement | null;
  if (inp) inp.addEventListener("change", async () => {
    const f = inp.files?.[0];
    if (!f || !S.jobId) return;
    S.dsBusy = true; render();
    try {
      const r = await uploadDatasheet(S.jobId, f);
      S.dsList = [r.datasheet, ...(S.dsList || [])];
      toast("Datasheet parsed locally; verify values manually");
    } catch (e: any) { toast(e.message, true); }
    finally { S.dsBusy = false; render(); }
  });
  $$("[data-ds-verify]").forEach((btn) => btn.addEventListener("click", async () => {
    const id = (btn as HTMLElement).dataset.dsVerify!;
    const verified = (btn as HTMLElement).dataset.dsVerified === "1";
    const noteEl = document.getElementById(`dsnote-${id}`) as HTMLInputElement | null;
    try {
      const r = await apiPost(`/api/jobs/${S.jobId}/datasheets/${id}/verify`, { verified, note: noteEl?.value || "" });
      S.dsList = (S.dsList || []).map((d: any) => d.id === id ? r.datasheet : d);
      toast(verified ? "Marked manually verified" : "Verification cleared");
      render();
    } catch (e: any) { toast(e.message, true); }
  }));
}

function drawSim() {
  const canvas = $("#wavecanvas") as HTMLCanvasElement | null;
  const wfs = S.waveforms || {};
  if (canvas && wfs[S.simCircuit]) drawWaveform(canvas, wfs[S.simCircuit]);
}

function drawDrills() {
  const canvas = $("#drillcanvas") as HTMLCanvasElement | null;
  if (canvas && S.ir) drawDrillMap(canvas, S.ir);
}

function bootStatus(text: string, pct?: number) {
  const st = document.getElementById("boot-status");
  if (st) st.textContent = text;
  const bar = document.getElementById("boot-bar");
  if (bar && pct !== undefined) bar.style.width = pct + "%";
}

async function boot() {
  bootStatus("Checking toolchain and local workspace", 24);
  await refreshMeta();
  bootStatus("Inventorying saved projects", 52);
  await refreshProjects();
  bootStatus("Restoring last session", 76);
  if (S.jobId) {
    try { await loadJob(S.jobId, false); } catch { S.jobId = ""; }
    if (S.job && ["completed", "failed", "cancelled"].includes(S.job.status)) S.view = "results";
    else if (S.job) S.view = "live";
  }
  bootStatus("Ready", 100);
  render();
  const el = document.getElementById("boot");
  if (el) {
    const elapsed = performance.now() - ((window as any).__bootStart || performance.now());
    const wait = Math.max(300, 1200 - elapsed);
    setTimeout(() => { el.classList.add("hide"); setTimeout(() => el.remove(), 700); }, wait);
  }
}

window.addEventListener("resize", () => {
  if (S.view === "simulation") drawSim();
  if (S.view === "board") mountBoardActive();
  if (S.view === "viewer3d") mount3DActive();
  if (S.view === "manufacturing") drawDrills();
});

initHeatmap({ S, render });
initInsights({ S, render });
initToolkit({ S, render });
initSpecialists({ S, render });
initP2({
  S, render, gateBadge, badge,
  openJob: (jid: string) => loadJob(jid, true),
  openProject, refreshProjects, confirmModal,
});
initPanel({ S, render });
boot();
