// Readable rendering of tool results: facts, tables and nested groups instead of a JSON dump.
import { esc } from "./api";

const HIDDEN = new Set(["state", "message", "note", "assumptions", "evidence_type"]);
const MAX_ROWS = 8;
const MAX_COLS = 6;

const isObj = (v: any) => v !== null && typeof v === "object" && !Array.isArray(v);
const isScalar = (v: any) => v === null || typeof v !== "object";
const label = (k: string) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function cell(v: any): string {
  if (v === null || v === undefined || v === "") return `<span class="muted">none</span>`;
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return esc(Number.isInteger(v) ? String(v) : String(Math.round(v * 10000) / 10000));
  if (Array.isArray(v)) return v.every(isScalar) ? esc(v.slice(0, 8).join(", ")) + (v.length > 8 ? ` +${v.length - 8}` : "") || `<span class="muted">none</span>` : `${v.length} items`;
  if (isObj(v)) return esc(Object.entries(v).slice(0, 4).map(([k, x]) => `${label(k)}: ${isScalar(x) ? x : "…"}`).join("; "));
  return esc(String(v));
}

function table(rows: any[]): string {
  const cols = Array.from(new Set(rows.slice(0, MAX_ROWS).flatMap((r) => Object.keys(r)))).slice(0, MAX_COLS);
  return `<div class="dv-scroll"><table><tr>${cols.map((c) => `<th>${esc(label(c))}</th>`).join("")}</tr>
    ${rows.slice(0, MAX_ROWS).map((r) => `<tr>${cols.map((c) => `<td title="${isScalar(r[c]) ? esc(String(r[c] ?? "")) : ""}">${cell(r[c])}</td>`).join("")}</tr>`).join("")}</table></div>
    ${rows.length > MAX_ROWS ? `<p class="muted small">${rows.length - MAX_ROWS} more rows in the raw data.</p>` : ""}`;
}

function body(d: any, depth: number): string {
  const facts: string[] = [];
  const blocks: string[] = [];
  for (const [k, v] of Object.entries(d as Record<string, any>)) {
    if (depth === 0 && HIDDEN.has(k)) continue;
    const title = esc(label(k));
    if (isScalar(v)) facts.push(`<div><dt>${title}</dt><dd${String(v).length > 40 ? ' class="long"' : ""}>${cell(v)}</dd></div>`);
    else if (Array.isArray(v)) {
      if (!v.length) facts.push(`<div><dt>${title}</dt><dd><span class="muted">none</span></dd></div>`);
      else if (v.every(isObj)) blocks.push(`<details class="dv-group" ${depth === 0 && !blocks.length ? "open" : ""}><summary>${title} <span class="muted">${v.length}</span></summary>${table(v)}</details>`);
      else blocks.push(`<div class="dv-list"><b>${title}</b><ul>${v.slice(0, 20).map((x) => `<li>${cell(x)}</li>`).join("")}</ul></div>`);
    } else if (depth < 2) {
      blocks.push(`<details class="dv-group"><summary>${title}</summary>${body(v, depth + 1)}</details>`);
    } else facts.push(`<div><dt>${title}</dt><dd>${cell(v)}</dd></div>`);
  }
  return (facts.length ? `<dl class="dv-facts">${facts.join("")}</dl>` : "") + blocks.join("");
}

/** Some endpoints wrap the result in one key; use the inner object so its state is the one shown. */
export function unwrap(d: any): any {
  if (!isObj(d) || d.state !== undefined) return d;
  const inner = Object.values(d).filter((v: any) => isObj(v) && v.state !== undefined);
  return inner.length === 1 ? inner[0] : d;
}

export function dataView(d: any): string {
  const raw = `<details class="dv-raw"><summary>Show raw data</summary><pre class="tk-json">${esc(JSON.stringify(d, null, 2))}</pre></details>`;
  return `<div class="dv">${isObj(d) ? body(d, 0) : cell(d)}${raw}</div>`;
}
