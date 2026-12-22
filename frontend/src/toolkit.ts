/* Dashboard views for the local toolkit features (F06/F09/F10/F17/F18/F20/F21/F22/F23/
   F30/F31/F32/F35/F36/F37/F39/F40/F41/F42/F43/F45/F46/F48) plus the ECO draft view (F38). */
import "./p2.css";
import { dataView, unwrap } from "./dataview";
import { apiGet, apiPost, apiGetDownload, esc, num, toast } from "./api";

export interface TkCtx { S: any; render: () => void; }
let C: TkCtx;

const $ = (sel: string) => document.querySelector(sel) as HTMLElement | null;
const $$ = (sel: string) => Array.from(document.querySelectorAll(sel)) as HTMLElement[];
const k = (name: string) => `${C.S.jobId}:${name}`;

export function initToolkit(ctx: TkCtx) {
  C = ctx;
  C.S.tk = C.S.tk || { cache: {}, loading: {}, errors: {} };
}

function resultHtml(name: string, title: string, note = "", idle = false): string {
  const key = k(name);
  const tk = C.S.tk;
  const err = tk.errors[key];
  // "Run" cards stay empty until asked; only auto-loading cards show a placeholder.
  if (idle && !err && !tk.loading[key] && !tk.cache[key]) return "";
  if (err) return `<div class="card"><h2>${esc(title)}</h2><p class="p2-err">${esc(err)}</p></div>`;
  if (tk.loading[key] || !tk.cache[key]) return `<div class="card"><h2>${esc(title)}</h2><div class="p2-skeleton"><div></div><div></div><div></div></div></div>`;
  const full = tk.cache[key];
  const d = unwrap(full);
  const state = d.state || "OK";
  const msg = d.message || d.note || "";
  const extra = Array.isArray(d.assumptions) ? d.assumptions : [];
  return `<div class="card tk-result"><div class="p2-ad-head">${title ? `<h2>${esc(title)}</h2>` : ""}<span class="badge b-${esc(state === "PASS" || state === "OK" || state === "READY" || state === "INTEGRATED_METADATA_ONLY" ? "PASS" : state === "BLOCKED" || state === "NOT_FOUND" || state === "MISMATCH" || state === "NOT_TESTED" ? "BLOCKED" : "WARNING")}">${esc(state)}</span></div>
    ${note ? `<p class="small muted" style="margin-top:-4px">${esc(note)}</p>` : ""}
    ${msg ? `<p class="small" style="margin-top:6px">${esc(msg)}</p>` : ""}
    ${Array.isArray(extra) && extra.length ? `<details class="small" style="margin-top:6px"><summary class="muted" style="cursor:pointer">Assumptions and limits</summary><ul style="margin:6px 0 0 16px">${extra.map((a: any) => `<li>${esc(a)}</li>`).join("")}</ul></details>` : ""}
    ${dataView(d)}</div>`;
}

function autoCard(name: string, title: string, url: string, note = ""): string {
  return `<div data-tk-auto data-tk-key="${esc(name)}" data-tk-url="${esc(url)}" data-tk-title="${esc(title)}" data-tk-note="${esc(note)}">${resultHtml(name, title, note)}</div>`;
}

function buttonCard(name: string, title: string, url: string, controls = "", note = ""): string {
  return `<div class="card"><div class="p2-ad-head"><h2>${esc(title)}</h2></div>
    ${note ? `<p class="small muted" style="margin-top:-4px">${esc(note)}</p>` : ""}
    <div class="tk-controls">${controls}<button class="ghost small" data-tk-key="${esc(name)}" data-tk-url="${esc(url)}">Run</button></div>
    <div data-tk-slot="${esc(name)}">${resultHtml(name, "", "", true)}</div></div>`;
}

export function advisorsView(): string {
  const jid = esc(C.S.jobId);
  return `<h1>Routing advisors</h1><p class="sub">Read-only advisory views (F06/F09/F10). Candidates never edit the board; any change needs preview, diff, approval, undo and re-verification.</p>
    <div class="tk-grid">
      ${buttonCard("routing-advisor", "Routing advisor (F06)", `/api/jobs/${jid}/routing-advisor`, `<label class="small muted">Trace width mm <input id="tk-rw" type="number" min="0.05" step="0.05" value="0.25" /></label>`, "L-shaped candidate routes; obstacles, clearance and DRC are not solved here.")}
      ${autoCard("trace-optimizer", "Trace optimisation advisor (F09)", `/api/jobs/${jid}/trace-optimizer`, "Detour savings and duplicate tracks; geometry only.")}
      ${autoCard("unrouted-recovery", "Unrouted net recovery (F10)", `/api/jobs/${jid}/unrouted-recovery`, "Groups unrouted findings and suggests an order. Native validation still required.")}
    </div>`;
}

export function fabToolsView(): string {
  const jid = esc(C.S.jobId);
  return `<h1>Manufacturing tools</h1><p class="sub">Local Gerber/drill comparison, assembly feasibility, component risk indicators and quote preparation (F17/F18/F20/F23/F48). No supplier is contacted.</p>
    <div class="tk-grid">
      ${autoCard("gerber-compare", "Gerber-to-PCB comparator (F17)", `/api/jobs/${jid}/gerber-compare`, "Geometry-only comparison of parsed Gerber layers against native PCB data.")}
      ${buttonCard("drill-intelligence", "Drill map intelligence (F18)", `/api/jobs/${jid}/drill-intelligence`, `<label class="small muted">Via max diameter mm <input id="tk-via" type="number" min="0.05" step="0.05" value="0.45" /></label>`, "Tool classification threshold is editable; plating is not inferred.")}
      ${autoCard("assembly-feasibility", "Assembly feasibility (F20)", `/api/jobs/${jid}/assembly-feasibility`, "Courtyard, side, 3D coverage and not-tested list.")}
      ${autoCard("component-risk", "Component risk indicators (F23)", `/api/jobs/${jid}/component-risk`, "Data-quality flags only; never counterfeit claims.")}
      ${autoCard("quote-prep", "Quote preparation (F48)", `/api/jobs/${jid}/quote-prep`, "Quote-ready BOM summary with missing MPNs flagged. No prices fetched.")}
    </div>`;
}

export function structureView(): string {
  const jid = esc(C.S.jobId);
  const nets: string[] = ((C.S.ir || {}).board?.nets || []).map(String);
  const netOpts = nets.slice(0, 200).map((n) => `<option value="${esc(n)}"></option>`).join("");
  return `<h1>Stack, 3D &amp; firmware</h1><p class="sub">Layer stack, 3D/exploded data, signal animation preview, MCU pin conflicts, firmware metadata and voice/text commands (F41/F42/F45/F43/F31/F32/F35/F30).</p>
    <div class="tk-grid">
      ${autoCard("stack", "Layer stack explorer (F41)", `/api/jobs/${jid}/stack`, "Layers come from parsed data; unknown dielectric data stays unknown.")}
      ${autoCard("models3d", "3D component explorer (F42)", `/api/jobs/${jid}/models3d`, "Model references and bounding-box preview data only.")}
      ${autoCard("exploded", "Exploded assembly order (F45)", `/api/jobs/${jid}/exploded`, "Illustrative order, display-only.")}
      ${buttonCard("signal-animation", "Signal animation preview (F43)", `/api/jobs/${jid}/signal-animation`, `<label class="small muted">Net <input id="tk-net" list="tk-nets" placeholder="e.g. GND" /></label><datalist id="tk-nets">${netOpts}</datalist>`, "Illustrative track-order path; not a field solver or timing view.")}
      ${autoCard("mcu-pin-conflicts", "MCU pin conflicts (F31)", `/api/jobs/${jid}/mcu-pin-conflicts`, "Net-list conflicts and pins without a net; MCU detection uses editable keywords.")}
    </div>
    <div class="tk-grid">
      <div class="card"><h2>Firmware build metadata (F32)</h2>
        <p class="small muted" style="margin-top:-4px">Recorded as supplied; PCB Sentinel does not compile or run firmware.</p>
        <form id="tk-fw" class="tk-form"><textarea id="tk-fw-json" aria-label="Firmware build metadata JSON" rows="5">${esc(JSON.stringify({ build_status: "passed", version: "1.0.0", artifacts: ["firmware.bin"] }, null, 2))}</textarea><button class="primary small" type="submit">Record firmware</button></form>
        <div id="tk-fw-out"></div></div>
      <div class="card"><h2>Hardware-firmware trace (F35)</h2>
        <p class="small muted" style="margin-top:-4px">Map MCU pins to schematic nets (expected JSON object).</p>
        <form id="tk-ft" class="tk-form"><textarea id="tk-ft-json" aria-label="Firmware pin map JSON" rows="5">${esc(JSON.stringify({ "PA0": "LED1", "PA1": "GND" }, null, 2))}</textarea><button class="primary small" type="submit">Trace pin map</button></form>
        <div id="tk-ft-out"></div></div>
      <div class="card"><h2>Voice / text command (F30)</h2>
        <p class="small muted" style="margin-top:-4px">Local text command; no audio is stored or uploaded. Speech, if used, comes from the browser itself.</p>
        <form id="tk-voice" class="tk-form"><input id="tk-voice-text" aria-label="Local command text" placeholder="search GND" /><button class="primary small" type="submit">Run command</button></form>
        <div id="tk-voice-out"></div></div>
    </div>`;
}

export function collabView(): string {
  const jid = esc(C.S.jobId);
  const pid = C.S.project?.id || "";
  const runs = (C.S.history || []).filter((j: any) => j.status === "completed");
  const opts = (sel: string) => runs.map((j: any) => `<option value="${esc(j.id)}" ${j.id === sel ? "selected" : ""}>${esc(j.id)} · ${esc(j.profile)} · ${esc(j.gate || "")}</option>`).join("");
  const fidOpts = (C.S.findings || []).slice(0, 300).map((f: any) => `<option value="${esc(f.id)}">${esc(f.id)} · ${esc(f.title)}</option>`).join("");
  return `<h1>Reviews, timeline &amp; release</h1><p class="sub">Local review foundation, revision timeline, assignments, audit trail, lifecycle notes, alternative comparison, ECO draft and the evidence/release package (F36/F37/F39/F40/F21/F22/F38/F46).</p>
    <div class="tk-grid">
      ${pid ? autoCard("timeline", "Revision timeline (F37)", `/api/projects/${esc(pid)}/timeline`, "Runs oldest first with finding-count deltas and gate changes.") : `<div class="card"><h2>Revision timeline (F37)</h2><p class="muted small">Open a project to see its timeline.</p></div>`}
      ${autoCard("audit", "Audit trail (F40)", `/api/jobs/${jid}/audit`, "Local hash-chained audit log; not a remote tamper-proof service.")}
    </div>
    <div class="tk-grid">
      <div class="card"><h2>Design review notes (F36)</h2>
        <div id="tk-reviews"></div>
        <form id="tk-review-form" class="tk-form">
          <label class="field">Author<input id="tk-rev-author" placeholder="name" required /></label>
          <label class="field">Verdict<select id="tk-rev-verdict"><option value="comment">comment</option><option value="approve">approve</option><option value="request_changes">request_changes</option></select></label>
          <label class="field">Comment<textarea id="tk-rev-comment" rows="2"></textarea></label>
          <button class="primary small" type="submit">Add review note</button>
        </form></div>
      <div class="card"><h2>Finding assignments (F39)</h2>
        <div id="tk-assignments"></div>
        <form id="tk-assign-form" class="tk-form">
          <label class="field">Finding<input id="tk-as-fid" list="tk-fids" placeholder="F-…" required /><datalist id="tk-fids">${fidOpts}</datalist></label>
          <label class="field">Assignee<input id="tk-as-who" placeholder="name" required /></label>
          <label class="field">Status<select id="tk-as-status"><option>open</option><option>in_progress</option><option>resolved</option><option>wont_fix</option></select></label>
          <button class="primary small" type="submit">Save assignment</button>
        </form></div>
    </div>
    <div class="tk-grid">
      <div class="card"><h2>Component lifecycle notes (F21)</h2>
        <p class="small muted" style="margin-top:-4px">Manual/source-supplied only; no supplier database is queried.</p>
        <div id="tk-lifecycle"></div>
        <form id="tk-life-form" class="tk-form">
          <label class="field">MPN<input id="tk-lc-mpn" required /></label>
          <label class="field">Status<select id="tk-lc-status"><option>active</option><option>nrnd</option><option>eol</option><option>obsolete</option><option>unknown</option></select></label>
          <label class="field">Source evidence<input id="tk-lc-source" placeholder="URL or document reference" required /></label>
          <label class="field">Revision<input id="tk-lc-rev" /></label>
          <button class="primary small" type="submit">Save lifecycle record</button>
        </form></div>
      <div class="card"><h2>Alternative comparison (F22)</h2>
        <p class="small muted" style="margin-top:-4px">Compares supplied fields only. Never auto-substitutes.</p>
        <form id="tk-alt-form" class="tk-form"><textarea id="tk-alt-json" aria-label="Alternative comparison JSON" rows="8">${esc(JSON.stringify({ target: { mpn: "RC0603-10K", package: "0603", footprint: "R_0603", value: "10k" }, candidates: [{ mpn: "RC0603-10K-1%", package: "0603", footprint: "R_0603", value: "10k" }] }, null, 2))}</textarea><button class="primary small" type="submit">Compare</button></form>
        <div id="tk-alt-out"></div></div>
    </div>
    <div class="tk-grid">
      <div class="card"><h2>ECO draft (F38)</h2>
        <p class="small muted" style="margin-top:-4px">Draft change list between two stored runs. Read-only; not an approved change order.</p>
        <div class="tk-controls"><label class="small muted">Baseline <select id="tk-eco-a">${opts(runs[1]?.id || runs[0]?.id)}</select></label>
        <label class="small muted">Candidate <select id="tk-eco-b">${opts(runs[0]?.id)}</select></label>
        <button class="ghost small" id="tk-eco-run" ${runs.length < 2 ? "disabled" : ""}>Build ECO draft</button></div>
        <div id="tk-eco-out"></div></div>
      <div class="card"><h2>Evidence / release package (F46)</h2>
        <p class="small muted" style="margin-top:-4px">Versioned ZIP with reports, documentation, passport, benchmark, findings, config, reviews, audit, hashes and repair diffs. No uploaded source files or secrets.</p>
        <button class="primary small" id="tk-release">Download release package</button>
        <div id="tk-release-out" class="small muted" style="margin-top:8px"></div></div>
    </div>`;
}

async function fetchInto(name: string, url: string) {
  const key = k(name);
  const tk = C.S.tk;
  tk.loading[key] = true; tk.errors[key] = "";
  C.render();
  try { tk.cache[key] = await apiGet(url); }
  catch (e: any) { tk.errors[key] = e.message; }
  tk.loading[key] = false;
  C.render();
}

function showInline(slotId: string, data: any, err?: string) {
  const el = document.getElementById(slotId);
  if (!el) return;
  if (err) { el.innerHTML = `<p class="p2-err small">${esc(err)}</p>`; return; }
  el.innerHTML = `<div class="small tk-inline"><span class="badge b-${data.state === "PASS" || data.state === "OK" || data.state === "READY" || data.state === "INTEGRATED_METADATA_ONLY" || data.state === "TRACED" ? "PASS" : data.state === "BLOCKED" || data.state === "NOT_FOUND" || data.state === "NOT_TESTED" ? "BLOCKED" : "WARNING"}">${esc(data.state || "OK")}</span> ${esc(data.message || data.note || "")}${data.answer ? `<div style="margin-top:6px">${esc(data.answer)}</div>` : ""}</div>`;
}

export function bindToolkit() {
  const view = C.S.view;
  const jid = C.S.jobId;
  if (view === "advisors") {
    $$("[data-tk-key][data-tk-url]").forEach((b) => b.addEventListener("click", () => {
      const name = (b as HTMLElement).dataset.tkKey!;
      let url = (b as HTMLElement).dataset.tkUrl!;
      if (name === "routing-advisor") {
        const w = ($("#tk-rw") as HTMLInputElement)?.value;
        if (w) url += `?trace_width_mm=${encodeURIComponent(w)}`;
      }
      fetchInto(name, url);
    }));
    $$("[data-tk-auto]").forEach((el) => {
      const name = (el as HTMLElement).dataset.tkKey!;
      const url = (el as HTMLElement).dataset.tkUrl!;
      if (!C.S.tk.cache[k(name)] && !C.S.tk.loading[k(name)]) fetchInto(name, url);
    });
  }
  if (view === "fabtools") {
    $$("[data-tk-key][data-tk-url]").forEach((b) => b.addEventListener("click", () => {
      const name = (b as HTMLElement).dataset.tkKey!;
      let url = (b as HTMLElement).dataset.tkUrl!;
      if (name === "drill-intelligence") {
        const v = ($("#tk-via") as HTMLInputElement)?.value;
        if (v) url += `?via_max_diameter_mm=${encodeURIComponent(v)}`;
      }
      fetchInto(name, url);
    }));
    $$("[data-tk-auto]").forEach((el) => {
      const name = (el as HTMLElement).dataset.tkKey!;
      const url = (el as HTMLElement).dataset.tkUrl!;
      if (!C.S.tk.cache[k(name)] && !C.S.tk.loading[k(name)]) fetchInto(name, url);
    });
  }
  if (view === "structure") {
    $$("[data-tk-key][data-tk-url]").forEach((b) => b.addEventListener("click", () => {
      const name = (b as HTMLElement).dataset.tkKey!;
      let url = (b as HTMLElement).dataset.tkUrl!;
      if (name === "signal-animation") {
        const n = ($("#tk-net") as HTMLInputElement)?.value.trim() || "";
        url += `?net=${encodeURIComponent(n)}`;
      }
      fetchInto(name, url);
    }));
    $$("[data-tk-auto]").forEach((el) => {
      const name = (el as HTMLElement).dataset.tkKey!;
      const url = (el as HTMLElement).dataset.tkUrl!;
      if (!C.S.tk.cache[k(name)] && !C.S.tk.loading[k(name)]) fetchInto(name, url);
    });
    $("#tk-fw")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const firmware = JSON.parse(($("#tk-fw-json") as HTMLTextAreaElement).value || "{}");
        const r = await apiPost(`/api/jobs/${jid}/firmware`, { firmware });
        showInline("tk-fw-out", r.firmware);
      } catch (err: any) { showInline("tk-fw-out", null, err.message); }
    });
    $("#tk-ft")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const pinmap = JSON.parse(($("#tk-ft-json") as HTMLTextAreaElement).value || "{}");
        const r = await apiPost(`/api/jobs/${jid}/firmware-trace`, { pinmap });
        showInline("tk-ft-out", r.firmware_trace);
      } catch (err: any) { showInline("tk-ft-out", null, err.message); }
    });
    $("#tk-voice")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const text = ($("#tk-voice-text") as HTMLInputElement).value || "";
        const r = await apiPost(`/api/jobs/${jid}/voice`, { text });
        showInline("tk-voice-out", r.voice);
      } catch (err: any) { showInline("tk-voice-out", null, err.message); }
    });
  }
  if (view === "collab") bindCollab();
}

function renderReviews(rows: any[]) {
  const el = $("#tk-reviews");
  if (el) el.innerHTML = rows.length ? `<div class="p2-tablewrap"><table><tr><th>Author</th><th>Verdict</th><th>Comment</th><th>Time</th></tr>${rows.map((r: any) => `<tr><td>${esc(r.author)}</td><td>${esc(r.verdict)}</td><td>${esc(r.comment)}</td><td class="muted small">${esc(r.created_at)}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No review notes yet.</p>`;
}

function renderAssignments(rows: Record<string, any>) {
  const el = $("#tk-assignments");
  const vals = Object.values(rows || {});
  if (el) el.innerHTML = vals.length ? `<div class="p2-tablewrap"><table><tr><th>Finding</th><th>Assignee</th><th>Status</th><th>Note</th></tr>${vals.map((a: any) => `<tr><td class="mono">${esc(a.finding_id)}</td><td>${esc(a.assignee)}</td><td>${esc(a.status)}</td><td>${esc(a.note)}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No assignments yet.</p>`;
}

function renderLifecycle(records: Record<string, any>) {
  const el = $("#tk-lifecycle");
  const vals = Object.values(records || {});
  if (el) el.innerHTML = vals.length ? `<div class="p2-tablewrap"><table><tr><th>MPN</th><th>Status</th><th>Source</th><th>Revision</th></tr>${vals.map((r: any) => `<tr><td class="mono">${esc(r.mpn)}</td><td>${esc(r.status)}</td><td>${esc(r.source)}</td><td>${esc(r.revision)}</td></tr>`).join("")}</table></div>` : `<p class="muted small">No lifecycle records yet.</p>`;
}

function bindCollab() {
  const jid = C.S.jobId;
  const pid = C.S.project?.id || "";
  $$("[data-tk-auto]").forEach((el) => {
    const name = (el as HTMLElement).dataset.tkKey!;
    const url = (el as HTMLElement).dataset.tkUrl!;
    if (!C.S.tk.cache[k(name)] && !C.S.tk.loading[k(name)]) {
      const key = k(name);
      C.S.tk.loading[key] = true;
      apiGet(url).then((d) => { C.S.tk.cache[key] = d; }).catch((e) => { C.S.tk.errors[key] = e.message; }).finally(() => { C.S.tk.loading[key] = false; C.render(); });
    } else if (el instanceof HTMLElement) {
      el.innerHTML = resultHtml(name, (el as HTMLElement).dataset.tkTitle || "", (el as HTMLElement).dataset.tkNote || "");
    }
  });
  const loadReviews = async () => { try { const d = await apiGet(`/api/jobs/${jid}/reviews`); renderReviews(d.reviews || []); } catch { /* shown by form errors */ } };
  const loadAssignments = async () => { try { const d = await apiGet(`/api/jobs/${jid}/assignments`); renderAssignments(d.assignments || {}); } catch { /* ignore */ } };
  const loadLifecycle = async () => { try { const d = await apiGet("/api/lifecycle"); renderLifecycle(d.records || {}); } catch { /* ignore */ } };
  loadReviews(); loadAssignments(); loadLifecycle();
  $("#tk-review-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiPost(`/api/jobs/${jid}/reviews`, {
        author: ($("#tk-rev-author") as HTMLInputElement).value,
        verdict: ($("#tk-rev-verdict") as HTMLSelectElement).value,
        comment: ($("#tk-rev-comment") as HTMLTextAreaElement).value,
      });
      toast("Review note added"); await loadReviews();
    } catch (err: any) { toast(err.message, true); }
  });
  $("#tk-assign-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiPost(`/api/jobs/${jid}/assignments`, {
        finding_id: ($("#tk-as-fid") as HTMLInputElement).value,
        assignee: ($("#tk-as-who") as HTMLInputElement).value,
        status: ($("#tk-as-status") as HTMLSelectElement).value,
      });
      toast("Assignment saved"); await loadAssignments();
    } catch (err: any) { toast(err.message, true); }
  });
  $("#tk-life-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiPost("/api/lifecycle", {
        mpn: ($("#tk-lc-mpn") as HTMLInputElement).value,
        status: ($("#tk-lc-status") as HTMLSelectElement).value,
        source: ($("#tk-lc-source") as HTMLInputElement).value,
        revision: ($("#tk-lc-rev") as HTMLInputElement).value,
        note: "",
      });
      toast("Lifecycle record saved"); await loadLifecycle();
    } catch (err: any) { toast(err.message, true); }
  });
  $("#tk-alt-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = $("#tk-alt-out");
    try {
      const body = JSON.parse(($("#tk-alt-json") as HTMLTextAreaElement).value || "{}");
      const r = await apiPost("/api/alternatives", body);
      if (out) out.innerHTML = resultHtml("alternatives-inline", "Alternative comparison");
      C.S.tk.cache[k("alternatives-inline")] = r.alternatives;
      if (out) out.innerHTML = `<div class="small tk-inline"><span class="badge b-${r.alternatives.state === "BLOCKED" ? "BLOCKED" : "WARNING"}">${esc(r.alternatives.state)}</span> ${esc(r.alternatives.message || "")}</div>${dataView(r.alternatives)}`;
    } catch (err: any) { if (out) out.innerHTML = `<p class="p2-err small">${esc(err.message)}</p>`; }
  });
  $("#tk-eco-run")?.addEventListener("click", async () => {
    const out = $("#tk-eco-out");
    const a = ($("#tk-eco-a") as HTMLSelectElement)?.value || "";
    const b = ($("#tk-eco-b") as HTMLSelectElement)?.value || "";
    if (!a || !b || a === b) { if (out) out.innerHTML = `<p class="small muted">Pick two different runs.</p>`; return; }
    if (out) out.innerHTML = `<div class="p2-skeleton"><div></div><div></div></div>`;
    try {
      const d = await apiGet(`/api/eco?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);
      if (out) out.innerHTML = `<div class="small tk-inline"><span class="badge b-WARNING">${esc(d.state)}</span> ${esc(d.note || "")} · ${d.summary?.total_changes ?? 0} change(s)</div>${dataView(d)}`;
    } catch (err: any) { if (out) out.innerHTML = `<p class="p2-err small">${esc(err.message)}</p>`; }
  });
  $("#tk-release")?.addEventListener("click", async () => {
    const out = $("#tk-release-out");
    if (out) out.textContent = "Building release package…";
    try {
      await apiGetDownload(`/api/jobs/${jid}/release-package`, `pcb-sentinel-${jid}-release.zip`);
      if (out) out.textContent = "Release package downloaded.";
    } catch (err: any) { if (out) out.textContent = ""; toast(err.message, true); }
  });
}
