import { test, expect, APIRequestContext } from "@playwright/test";
import fs from "fs";
import path from "path";

const ZIP = process.env.PCB_SENTINEL_DEMO_ZIP || path.resolve(process.cwd(), "../samples/DemoBoard.zip");

async function importAndRun(request: APIRequestContext, runs = 2) {
  const up = await request.post("/api/projects/import", {
    multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } },
  });
  expect(up.ok()).toBeTruthy();
  const pid = (await up.json()).project.id as string;
  const jobs: string[] = [];
  for (let i = 0; i < runs; i++) {
    const r = await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Deep" } });
    expect(r.ok()).toBeTruthy();
    const jid = (await r.json()).job_id as string;
    await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60_000 }).toBe("completed");
    jobs.push(jid);
  }
  return { pid, jobs };
}

async function openProject(page: any, pid: string) {
  await page.goto("/");
  await page.locator(`[data-open-project="${pid}"]`).click();
  await expect(page.locator('[data-nav="compare"]')).toBeEnabled();
}

async function expectFloatingControlsSeparated(page: any) {
  const layout = await page.evaluate(() => {
    const tool = document.querySelector("#ps-toolchain-trigger") as HTMLElement | null;
    const ask = document.querySelector("#p2-fab") as HTMLElement | null;
    const drawer = document.querySelector(".p2-drawer") as HTMLElement | null;
    if (!tool || !ask || !drawer) return null;
    const a = tool.getBoundingClientRect();
    const b = ask.getBoundingClientRect();
    const overlap = a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
    const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    return {
      overlap,
      askReceivesPointer: !!hit && ask.contains(hit),
      toolZ: Number.parseInt(getComputedStyle(document.querySelector("#ps-toolchain-live")!).zIndex, 10),
      drawerZ: Number.parseInt(getComputedStyle(drawer).zIndex, 10),
    };
  });
  expect(layout).not.toBeNull();
  expect(layout.overlap).toBe(false);
  expect(layout.askReceivesPointer).toBe(true);
  expect(layout.toolZ).toBeLessThan(layout.drawerZ);
}

test.describe("P2 dashboard", () => {
  test("sidebar navigation has distinct color accents and its own scroll area", async ({ page }) => {
    await page.goto("/");
    const nav = page.locator(".side-nav .navbtn");
    await expect(nav).toHaveCount(24);
    const accents = await nav.evaluateAll((items) => items.map((item) => (item as HTMLElement).style.getPropertyValue("--nav-color")));
    expect(new Set(accents).size).toBeGreaterThanOrEqual(20);
    await expect(page.locator(".side-nav")).toHaveCSS("overflow-y", "auto");
  });


  test("compare view: identical runs show no change, swap works, JSON downloads", async ({ page, request }) => {
    const { pid, jobs } = await importAndRun(request);
    const errors: string[] = [];
    page.on("pageerror", (e: Error) => errors.push(e.message));
    page.on("response", (r: any) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });
    page.on("console", (m: any) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text()); });
    await openProject(page, pid);
    await page.locator('[data-nav="compare"]').click();
    await expect(page.getByRole("heading", { name: "Compare runs" })).toBeVisible();
    await page.selectOption("#cmp-a", jobs[0]);
    await page.selectOption("#cmp-b", jobs[1]);
    await expect(page.locator(".p2-verdict")).toHaveText(/No change/i);
    await expect(page.locator(".stat .label", { hasText: "New" })).toBeVisible();
    await expect(page.locator(".p2-tab.on")).toBeVisible();
    await page.locator("#cmp-swap").click();
    await expect(page.locator("#cmp-a")).toHaveValue(jobs[1]);
    const [dl] = await Promise.all([page.waitForEvent("download"), page.locator("#cmp-dl").click()]);
    expect(dl.suggestedFilename()).toMatch(/^compare-.*\.json$/);
    expect(errors).toEqual([]);
  });

  test("history view: rename, trend chart, retention preview is dry-run, support bundle needs a selection", async ({ page, request }) => {
    const { pid, jobs } = await importAndRun(request);
    await openProject(page, pid);
    await page.locator('[data-nav="history"]').click();
    await expect(page.locator("svg.p2-trend")).toBeVisible();
    await page.locator("#hist-rename-btn").click();
    await page.locator("#hist-name").fill("E2E Board");
    await page.locator("#hist-rename button[type=submit]").click();
    await expect(page.locator(".p2-pname")).toContainText("E2E Board");
    await expect(page.locator("#h-support")).toBeDisabled();
    await page.locator(`[data-hsel="${jobs[0]}"]`).check();
    await expect(page.locator("#h-support")).toBeEnabled();
    await page.locator("#h-keep").fill("1");
    await page.locator("#h-preview").click();
    await expect(page.locator("#h-run-cleanup")).toBeVisible();
    // preview must not have deleted anything
    const list = await (await request.get(`/api/projects/${pid}`)).json();
    expect(list.jobs.length).toBe(2);
  });

  test("Ask Sentinel is off by default and is keyboard accessible", async ({ page, request }) => {
    const { pid } = await importAndRun(request, 1);
    await page.route("**/api/assistant/status", (r: any) => r.fulfill({ json: { enabled: false, mode: "off", starter_prompts: [] } }));
    await openProject(page, pid);
    const fab = page.getByRole("button", { name: /Open Ask Sentinel/i });
    await expect(fab).toBeVisible();
    await expectFloatingControlsSeparated(page);
    await fab.click();
    const dlg = page.getByRole("dialog", { name: "Ask Sentinel" });
    await expect(dlg).toBeVisible();
    await expect(dlg).toContainText("Ask Sentinel is off");
    await expect(dlg).toContainText("cannot change");
    await page.keyboard.press("Escape");
    await expect(dlg).toBeHidden();
  });

  test("Ask Sentinel answer renders evidence links that open the finding (UI path, mocked engine)", async ({ page, request }) => {
    const { pid, jobs } = await importAndRun(request, 1);
    const findings = (await (await request.get(`/api/jobs/${jobs[0]}/findings?state=FAIL`)).json()).findings;
    const fid = findings[0].id as string;
    await page.route("**/api/assistant/status", (r: any) => r.fulfill({ json: { enabled: true, mode: "local" } }));
    await page.route(`**/api/jobs/${jobs[0]}/assistant`, (r: any) =>
      r.fulfill({ json: { answer: `Blocking: [${fid}] fails.`, references: [fid], uncertainty: "Based only on this run.", source: "local", disclaimer: "x" } }));
    await openProject(page, pid);
    await expectFloatingControlsSeparated(page);
    await page.getByRole("button", { name: /Open Ask Sentinel/i }).click();
    await page.getByRole("button", { name: "Why is this HOLD?" }).click();
    const chip = page.locator(".p2-fid", { hasText: fid }).first();
    await expect(chip).toBeVisible();
    await chip.click();
    await expect(page.getByRole("dialog", { name: "Ask Sentinel" })).toBeHidden();
    await expect(page.locator(".crumb")).toContainText("Results");
  });

  test("real engine: assistant endpoint refuses when disabled, adapters list is honest", async ({ request }) => {
    const { jobs } = await importAndRun(request, 1);
    const st = await (await request.get("/api/assistant/status")).json();
    if (!st.enabled) {
      const r = await request.post(`/api/jobs/${jobs[0]}/assistant`, { data: { question: "why hold?" } });
      expect(r.status()).toBe(403);
    }
    const ad = (await (await request.get(`/api/jobs/${jobs[0]}/adapters`)).json()).adapters;
    const by = Object.fromEntries(ad.map((a: any) => [a.id, a]));
    expect(by.thermal.status).toBe("implemented");
    expect(by.thermal.state).toContain("BLOCKED");
    expect(by.si_pi.status).toBe("implemented");
    expect(by.rf.status).toBe("implemented");
    expect(by.em_solver.status).toBe("planned");
    expect(by.emc.status).toBe("not_supported");
  });

  test("mobile: no horizontal scroll on compare view, drawer fits the viewport", async ({ page, request }) => {
    const { pid } = await importAndRun(request);
    await page.setViewportSize({ width: 390, height: 844 });
    await openProject(page, pid);
    await page.locator('[data-nav="compare"]').click();
    await expect(page.locator(".p2-verdict")).toBeVisible();
    await expectFloatingControlsSeparated(page);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(over).toBeLessThanOrEqual(1);
    await page.getByRole("button", { name: /Open Ask Sentinel/i }).click();
    // the drawer re-renders once the assistant status arrives, so measure with a retrying poll instead of a held locator
    await expect.poll(() => page.evaluate(() => document.querySelector(".p2-drawer.open")?.getBoundingClientRect().width ?? -1)).toBeGreaterThan(0);
    await expect.poll(() => page.evaluate(() => document.querySelector(".p2-drawer.open")?.getBoundingClientRect().width ?? 9999)).toBeLessThanOrEqual(390);
  });
});
