import { apiGet, apiPost, esc } from "./api";
import "./toolchain-live.css";

type ToolState = {
  available?: boolean;
  state?: string;
  version?: string;
  path?: string;
  note?: string;
};

const root = document.createElement("aside");
root.id = "ps-toolchain-live";
root.setAttribute("aria-label", "PCB Sentinel live toolchain");
root.innerHTML = `
  <section id="ps-toolchain-popover" class="ps-tl-popover" aria-labelledby="ps-tl-title" hidden>
    <header class="ps-tl-header">
      <div>
        <h2 id="ps-tl-title">Live toolchain</h2>
        <p>Local executables · refreshes every 20 seconds</p>
      </div>
      <button id="ps-toolchain-close" class="ps-tl-icon" type="button" aria-label="Close toolchain panel">×</button>
    </header>
    <div id="ps-toolchain-results" class="ps-tl-results" aria-live="polite">
      <p class="ps-tl-muted">Checking local tools…</p>
    </div>
    <div class="ps-tl-actions">
      <button id="ps-toolchain-refresh" type="button">Refresh status</button>
      <button id="ps-toolchain-selftest" type="button" class="primary">Run self-test</button>
    </div>
    <p class="ps-tl-foot">A CLI smoke PASS confirms tool commands run. It does not mean your uploaded design passed ERC, DRC or simulation.</p>
    <div id="ps-toolchain-selftest-results" class="ps-tl-selftest" aria-live="polite"></div>
  </section>
  <button id="ps-toolchain-trigger" class="ps-tl-trigger" type="button" aria-expanded="false" aria-controls="ps-toolchain-popover">
    <span class="ps-tl-lamp" aria-hidden="true"></span><span>Toolchain · checking</span>
  </button>
`;
document.body.append(root);

const popover = root.querySelector<HTMLElement>("#ps-toolchain-popover")!;
const trigger = root.querySelector<HTMLButtonElement>("#ps-toolchain-trigger")!;
const statusBox = root.querySelector<HTMLElement>("#ps-toolchain-results")!;
const testBox = root.querySelector<HTMLElement>("#ps-toolchain-selftest-results")!;
const refreshButton = root.querySelector<HTMLButtonElement>("#ps-toolchain-refresh")!;
const testButton = root.querySelector<HTMLButtonElement>("#ps-toolchain-selftest")!;
const closeButton = root.querySelector<HTMLButtonElement>("#ps-toolchain-close")!;

function stateClass(state: string): string {
  const normalized = String(state || "").toUpperCase();
  return normalized === "PASS" || normalized === "AVAILABLE" ? "pass" :
    normalized === "PARTIAL" || normalized === "WARNING" ? "warning" : "blocked";
}

function toolLabel(name: string): string {
  return name === "kicad-cli" ? "KiCad CLI" : name === "ngspice" ? "ngspice" : name;
}

function renderTool(name: string, tool: ToolState): string {
  const state = tool.available ? (tool.state || "AVAILABLE") : "BLOCKED";
  return `
    <article class="ps-tl-tool">
      <div class="ps-tl-tool-head">
        <strong>${esc(toolLabel(name))}</strong>
        <span class="ps-tl-badge ${stateClass(state)}">${esc(state)}</span>
      </div>
      <div class="ps-tl-version">${esc(tool.version || "Version not detected")}</div>
      ${tool.path ? `<div class="ps-tl-path" title="${esc(tool.path)}">${esc(tool.path)}</div>` : ""}
      ${tool.note ? `<p class="ps-tl-note">${esc(tool.note)}</p>` : ""}
    </article>`;
}

function renderStatus(data: Record<string, ToolState>) {
  const keys = ["kicad-cli", "ngspice"];
  statusBox.innerHTML = keys.map((key) => renderTool(key, data[key] || {})).join("");
  const available = keys.filter((key) => data[key]?.available).length;
  const statusText = available === 2 ? "2/2 detected" : `${available}/2 detected`;
  trigger.querySelector("span:last-child")!.textContent = `Toolchain · ${statusText}`;
  trigger.classList.toggle("has-blocked", available !== 2);
}

function renderSelfTest(data: any) {
  const tools = data?.tools || {};
  const kicad = tools["kicad-cli"] || {};
  const ngspice = tools.ngspice || {};
  const kChecks = Object.entries(kicad.checks || {}).map(([key, value]: [string, any]) =>
    `<li><span>${esc(key === "schematic_erc_cli" ? "Schematic ERC command" : "PCB DRC command")}</span><b class="${stateClass(value.state)}">${esc(value.state)}</b><small>${esc(value.note || "")}</small></li>`
  ).join("");
  const sim = ngspice.simulation || {};
  testBox.innerHTML = `
    <div class="ps-tl-test-head">
      <strong>Self-test: ${esc(data.overall_state || "UNKNOWN")}</strong>
      <span>${esc(data.checked_at || "")}</span>
    </div>
    <ul>
      <li><span>KiCad native CLI entry points</span><b class="${stateClass(kicad.state)}">${esc(kicad.state || "BLOCKED")}</b></li>
      ${kChecks}
      <li><span>ngspice generated RC simulation</span><b class="${stateClass(sim.state || ngspice.state)}">${esc(sim.state || ngspice.state || "BLOCKED")}</b><small>${esc(ngspice.note || "")}</small></li>
      ${sim.waveform_points ? `<li><span>Waveform samples</span><b>${esc(sim.waveform_points)}</b></li>` : ""}
    </ul>
    <p class="ps-tl-foot">${esc(data.scope_note || "")}</p>`;
}

async function refreshStatus() {
  refreshButton.disabled = true;
  try {
    const data = await apiGet("/api/toolchain");
    renderStatus(data || {});
    statusBox.dataset.checkedAt = new Date().toISOString();
  } catch (error: any) {
    trigger.querySelector("span:last-child")!.textContent = "Toolchain · API unavailable";
    statusBox.innerHTML = `<p class="ps-tl-error">${esc(error?.message || "Could not read local toolchain status.")}</p>`;
  } finally {
    refreshButton.disabled = false;
  }
}

async function runSelfTest() {
  testButton.disabled = true;
  testButton.textContent = "Testing…";
  testBox.innerHTML = '<p class="ps-tl-muted">Running KiCad CLI and ngspice smoke tests…</p>';
  try {
    const data = await apiPost("/api/toolchain/self-test", {});
    renderSelfTest(data);
    await refreshStatus();
  } catch (error: any) {
    testBox.innerHTML = `<p class="ps-tl-error">${esc(error?.message || "Toolchain self-test failed to run.")}</p>`;
  } finally {
    testButton.disabled = false;
    testButton.textContent = "Run self-test";
  }
}

function setOpen(open: boolean) {
  popover.hidden = !open;
  trigger.setAttribute("aria-expanded", String(open));
  if (open) refreshStatus();
}

trigger.addEventListener("click", () => setOpen(popover.hidden));
closeButton.addEventListener("click", () => setOpen(false));
refreshButton.addEventListener("click", refreshStatus);
testButton.addEventListener("click", runSelfTest);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshStatus();
});
window.setInterval(() => {
  if (!document.hidden) refreshStatus();
}, 20_000);

refreshStatus();
