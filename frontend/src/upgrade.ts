import "./upgrade.css";

const SEVS = ["CRITICAL", "ERROR", "WARNING", "INFO"];

/** Clickable severity breakdown; a second click clears the filter. */
export function severityBar(findings: { severity?: string }[], active: string): string {
  const n = SEVS.map((s) => findings.filter((f) => f.severity === s).length);
  if (!n.some(Boolean)) return "";
  return `<div class="sevbar" role="group" aria-label="Findings by severity">${SEVS.map((s, i) =>
    n[i] ? `<button type="button" class="sv-${s}" style="flex-grow:${n[i]}" data-sevbar="${s}" aria-pressed="${active === s}"><b>${n[i]}</b> ${s.toLowerCase()}</button>` : "").join("")}</div>
  <p class="keys muted small"><kbd>J</kbd> <kbd>K</kbd> next / previous finding · <kbd>Ctrl K</kbd> commands</p>`;
}

export function initUpgrade(): void {
  document.addEventListener("click", (e) => {
    const b = (e.target as HTMLElement).closest<HTMLElement>("[data-sevbar]");
    const sel = document.getElementById("fsev") as HTMLSelectElement | null;
    if (!b || !sel) return;
    sel.value = sel.value === b.dataset.sevbar ? "" : b.dataset.sevbar!;
    sel.dispatchEvent(new Event("change"));
  });
  document.addEventListener("keydown", (e) => {
    const t = e.target as HTMLElement;
    if (e.ctrlKey || e.metaKey || e.altKey || t.closest("input,select,textarea,[role=dialog]")) return;
    if (e.key !== "j" && e.key !== "k") return;
    const rows = [...document.querySelectorAll<HTMLElement>("#findinglist [data-fid]")];
    if (!rows.length) return;
    const cur = rows.findIndex((r) => r.classList.contains("sel"));
    const next = Math.max(0, Math.min(rows.length - 1, cur + (e.key === "j" ? 1 : -1)));
    rows[next].click();
    document.querySelector("#findinglist .sel")?.scrollIntoView({ block: "nearest" });
  });
}
