const TOKEN_KEY = "pcbSentinelToken";

export function getToken(): string {
  try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
}

function askToken(): string {
  const t = (window.prompt("This PCB Sentinel server needs an API token (PCB_SENTINEL_API_TOKEN):") || "").trim();
  try { if (t) sessionStorage.setItem(TOKEN_KEY, t); } catch { /* storage blocked: token lasts for this call only */ }
  return t;
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const t = getToken();
  return t ? { ...extra, Authorization: `Bearer ${t}` } : extra;
}

// Sends the request; on 401 asks for the token once and retries.
async function authedFetch(path: string, init: RequestInit = {}, headers: Record<string, string> = {}): Promise<Response> {
  let r = await fetch(path, { ...init, headers: authHeaders(headers) });
  if (r.status === 401 && askToken()) r = await fetch(path, { ...init, headers: authHeaders(headers) });
  return r;
}

export async function apiGet(path: string): Promise<any> {
  const r = await authedFetch(path);
  if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail || r.statusText);
  return r.json();
}

export async function apiPost(path: string, body: any): Promise<any> {
  const r = await authedFetch(path, { method: "POST", body: JSON.stringify(body ?? {}) }, { "Content-Type": "application/json" });
  const data = await r.json().catch(() => ({ detail: r.statusText }));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}

export async function uploadZip(file: File, onProgress?: (pct: number) => void): Promise<any> {
  const send = (): Promise<{ status: number; text: string }> => new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/projects/import");
    const t = getToken();
    if (t) xhr.setRequestHeader("Authorization", `Bearer ${t}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => resolve({ status: xhr.status, text: xhr.responseText });
    xhr.onerror = () => reject(new Error("Network error while uploading"));
    xhr.send(fd);
  });
  let res = await send();
  if (res.status === 401 && askToken()) res = await send();
  let data: any = {};
  try { data = JSON.parse(res.text); } catch { data = { detail: res.text }; }
  if (res.status >= 200 && res.status < 300) return data;
  throw new Error(data.detail || `Upload failed (${res.status})`);
}

export async function uploadDatasheet(jid: string, file: File): Promise<any> {
  const send = () => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return fetch(`/api/jobs/${encodeURIComponent(jid)}/datasheets/extract`, {
      method: "POST", body: fd, headers: authHeaders(),
    });
  };
  let r = await send();
  if (r.status === 401 && askToken()) r = await send();
  const data = await r.json().catch(() => ({ detail: r.statusText }));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}

export function esc(s: any): string {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function pct(v: any, digits = 0): string {
  if (v === null || v === undefined) return "n/a";
  return (Number(v) * 100).toFixed(digits) + "%";
}

export function num(v: any, digits = 3): string {
  if (v === null || v === undefined || v === "") return "";
  const n = Number(v);
  if (!isFinite(n)) return String(v);
  return Number.isInteger(n) ? String(n) : n.toFixed(digits).replace(/0+$/, "").replace(/\.$/, "");
}

const TOAST_ICONS: Record<string, string> = {
  ok: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
  err: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 8v5"/><circle cx="12" cy="16.5" r=".6" fill="currentColor"/><path d="M10.3 3.9 2.4 17.5A1.8 1.8 0 0 0 4 20.2h16a1.8 1.8 0 0 0 1.6-2.7L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>',
};

/** Animated toast: slides in, shows a shrinking timer bar, then slides out. */
export function toast(msg: string, isErr = false) {
  let host = document.querySelector(".toasts") as HTMLElement | null;
  if (!host) {
    host = document.createElement("div");
    host.className = "toasts";
    host.setAttribute("aria-live", "polite");
    document.body.appendChild(host);
  }
  const el = document.createElement("div");
  el.className = "toast" + (isErr ? " err" : " ok");
  el.setAttribute("role", isErr ? "alert" : "status");
  el.innerHTML = `<span class="tico">${isErr ? TOAST_ICONS.err : TOAST_ICONS.ok}</span><span class="tmsg">${esc(msg)}</span><button class="tx" aria-label="Dismiss">&times;</button><i class="tlife"></i>`;
  host.appendChild(el);
  const life = isErr ? 6500 : 4200;
  const close = () => {
    if (!el.isConnected || el.classList.contains("out")) return;
    el.classList.add("out");
    setTimeout(() => el.remove(), 280);
  };
  const timer = setTimeout(close, life);
  el.querySelector(".tx")?.addEventListener("click", () => { clearTimeout(timer); close(); });
  while (host.children.length > 4) host.firstElementChild?.remove();
}

export async function apiDelete(path: string): Promise<any> {
  const r = await authedFetch(path, { method: "DELETE" });
  const data = await r.json().catch(() => ({ detail: r.statusText }));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}

/** GET a binary response (ZIP/report) with the same auth handling as apiGet. */
export async function apiGetDownload(path: string, filename: string): Promise<void> {
  const r = await authedFetch(path);
  if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail || r.statusText);
  saveBlob(await r.blob(), filename);
}

/** POST JSON and save the binary response (e.g. a ZIP) through a temporary link. */
export async function apiPostDownload(path: string, body: any, filename: string): Promise<void> {
  const r = await authedFetch(path, { method: "POST", body: JSON.stringify(body ?? {}) }, { "Content-Type": "application/json" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail || r.statusText);
  saveBlob(await r.blob(), filename);
}

/**
 * Plain <a href="/api/..."> links cannot send an Authorization header. When a token is in use, fetch the
 * file with the header and save it instead of letting the browser navigate (reports then download, not open in a tab).
 */
export function installAuthedDownloads(): void {
  document.addEventListener("click", async (ev) => {
    if (!getToken()) return;
    const a = (ev.target as Element | null)?.closest?.("a[href^='/api/']") as HTMLAnchorElement | null;
    if (!a) return;
    ev.preventDefault();
    try {
      const r = await authedFetch(a.getAttribute("href") || "");
      if (!r.ok) throw new Error((await r.json().catch(() => ({ detail: r.statusText }))).detail || r.statusText);
      const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(r.headers.get("content-disposition") || "");
      saveBlob(await r.blob(), a.getAttribute("download") || (m ? decodeURIComponent(m[1]) : "download"));
    } catch (e: any) { toast(e.message || "Download failed", true); }
  });
}

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
