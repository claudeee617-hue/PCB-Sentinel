import { test, expect } from "@playwright/test";
import fs from "fs"; import path from "path";
const ZIP = path.resolve(process.cwd(), "../samples/DemoBoard.zip");
test("every sidebar view opens without console/CSP/page errors", async ({ page, request }) => {
  const errs: string[] = [];
  page.on("pageerror", (e) => errs.push("pageerror: " + e.message));
  page.on("console", (m) => { if (m.type() === "error") errs.push("console: " + m.text()); });
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  const pid = (await up.json()).project.id;
  const jid = (await (await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Quick" } })).json()).job_id;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60000 }).toBe("completed");
  await page.goto("/");
  await page.locator(`[data-open-project="${pid}"]`).click();
  await expect(page.locator('[data-nav="results"]')).toBeEnabled();
  const ids = await page.locator("[data-nav]").evaluateAll((els) => [...new Set(els.map((e) => e.getAttribute("data-nav")))]);
  for (const id of ids) {
    const b = page.locator(`.navbtn[data-nav="${id}"]`);
    if (!(await b.count()) || (await b.isDisabled())) continue;
    await b.click(); await page.waitForTimeout(400);
    const txt = await page.locator("main, #main, .main").first().innerText().catch(() => "");
    expect(txt, `view ${id} renders a broken value`).not.toMatch(/\[object Object\]|undefined|NaN/);
  }
  expect(errs).toEqual([]);
});