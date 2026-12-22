// Command palette: Ctrl/Cmd+K (or "/" outside inputs) opens a searchable list of every view,
// recent project and quick action. Keyboard only works too: arrows, Enter, Esc.
import { esc } from "./api";

export interface PaletteItem {
  id: string;
  label: string;
  group: string;
  hint?: string;
  disabledReason?: string;
  run: () => void;
}

let getItems: () => PaletteItem[] = () => [];
let overlay: HTMLElement | null = null;
let lastFocus: HTMLElement | null = null;
let shown: PaletteItem[] = [];
let active = 0;

// Subsequence match with a bonus for word starts and contiguous runs. Returns -1 for no match.
export function score(query: string, text: string): number {
  const q = query.trim().toLowerCase();
  if (!q) return 0;
  const t = text.toLowerCase();
  let ti = 0, s = 0, run = 0;
  for (const ch of q) {
    if (ch === " ") { run = 0; continue; }
    const at = t.indexOf(ch, ti);
    if (at < 0) return -1;
    const wordStart = at === 0 || /[\s&/_-]/.test(t[at - 1]);
    run = at === ti ? run + 1 : 0;
    s += 1 + (wordStart ? 3 : 0) + run * 2 - Math.min(at - ti, 6) * 0.2;
    ti = at + 1;
  }
  return s - t.length * 0.01;
}

function isTyping(el: Element | null): boolean {
  const e = el as HTMLElement | null;
  if (!e) return false;
  return e.tagName === "INPUT" || e.tagName === "TEXTAREA" || e.tagName === "SELECT" || e.isContentEditable;
}

function filtered(q: string): PaletteItem[] {
  const items = getItems();
  if (!q.trim()) return items;
  return items
    .map((it) => ({ it, s: Math.max(score(q, it.label), score(q, it.group + " " + it.label) - 1, it.hint ? score(q, it.hint) - 2 : -1) }))
    .filter((x) => x.s >= 0)
    .sort((a, b) => b.s - a.s)
    .map((x) => x.it);
}

function renderList() {
  const list = overlay!.querySelector("#pal-list") as HTMLElement;
  const input = overlay!.querySelector("#pal-input") as HTMLInputElement;
  shown = filtered(input.value);
  if (active >= shown.length) active = Math.max(0, shown.length - 1);
  if (!shown.length) {
    list.innerHTML = `<div class="pal-empty">Nothing matches &ldquo;${esc(input.value)}&rdquo;. Try a view name such as board, reports or compare.</div>`;
    input.removeAttribute("aria-activedescendant");
    return;
  }
  let lastGroup = "";
  const grouped = !input.value.trim(); // headings only while browsing; a search result list is flat and ranked
  list.innerHTML = shown.map((it, i) => {
    const head = grouped && it.group !== lastGroup ? `<div class="pal-group" role="presentation">${esc(it.group)}</div>` : "";
    lastGroup = it.group;
    return `${head}<div class="pal-item${i === active ? " active" : ""}${it.disabledReason ? " off" : ""}" role="option" id="pal-opt-${i}" data-i="${i}" aria-selected="${i === active}" aria-disabled="${it.disabledReason ? "true" : "false"}">
      <span class="pal-label">${esc(it.label)}</span>
      <span class="pal-hint">${esc(it.disabledReason || it.hint || (grouped ? "" : it.group))}</span></div>`;
  }).join("");
  input.setAttribute("aria-activedescendant", `pal-opt-${active}`);
  (list.querySelector(".pal-item.active") as HTMLElement | null)?.scrollIntoView({ block: "nearest" });
}

function choose(i: number) {
  const it = shown[i];
  if (!it) return;
  if (it.disabledReason) return;
  closePalette(false);
  it.run();
}

export function closePalette(restoreFocus = true) {
  if (!overlay) return;
  overlay.remove();
  overlay = null;
  if (restoreFocus && lastFocus && document.contains(lastFocus)) lastFocus.focus();
}

export function openPalette() {
  if (overlay) return;
  lastFocus = document.activeElement as HTMLElement | null;
  active = 0;
  overlay = document.createElement("div");
  overlay.className = "pal-overlay";
  overlay.innerHTML = `
    <div class="pal" role="dialog" aria-modal="true" aria-label="Jump to a view, project or action">
      <input id="pal-input" class="pal-input" type="text" autocomplete="off" spellcheck="false" role="combobox"
        aria-expanded="true" aria-controls="pal-list" aria-autocomplete="list" placeholder="Jump to a view, project or action">
      <div id="pal-list" class="pal-list" role="listbox" aria-label="Results"></div>
      <div class="pal-foot"><span><kbd>&uarr;</kbd><kbd>&darr;</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Esc</kbd> close</span></div>
    </div>`;
  document.body.appendChild(overlay);
  const input = overlay.querySelector("#pal-input") as HTMLInputElement;
  const list = overlay.querySelector("#pal-list") as HTMLElement;
  input.focus();
  renderList();
  input.addEventListener("input", () => { active = 0; renderList(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(shown.length - 1, active + 1); renderList(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(0, active - 1); renderList(); }
    else if (e.key === "Enter") { e.preventDefault(); choose(active); }
    else if (e.key === "Escape") { e.preventDefault(); closePalette(); }
    else if (e.key === "Tab") { e.preventDefault(); } // keep focus in the dialog
  });
  list.addEventListener("click", (e) => {
    const el = (e.target as HTMLElement).closest(".pal-item") as HTMLElement | null;
    if (el) choose(Number(el.dataset.i));
  });
  list.addEventListener("mousemove", (e) => {
    const el = (e.target as HTMLElement).closest(".pal-item") as HTMLElement | null;
    if (el && Number(el.dataset.i) !== active) {
      active = Number(el.dataset.i);
      list.querySelectorAll(".pal-item").forEach((n, i) => { n.classList.toggle("active", i === active); n.setAttribute("aria-selected", String(i === active)); });
      input.setAttribute("aria-activedescendant", `pal-opt-${active}`);
    }
  });
  overlay.addEventListener("mousedown", (e) => { if (e.target === overlay) closePalette(); });
}

export function initPalette(items: () => PaletteItem[]) {
  getItems = items;
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); overlay ? closePalette() : openPalette(); return; }
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !isTyping(document.activeElement) && !overlay) { e.preventDefault(); openPalette(); }
  });
  document.addEventListener("click", (e) => {
    if ((e.target as HTMLElement | null)?.closest?.("[data-open-palette]")) openPalette();
  });
}
