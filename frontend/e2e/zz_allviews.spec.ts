import { test, expect } from "@playwright/test";
import fs from "fs"; import path from "path";
const ZIP = path.resolve(process.cwd(), "../samples/DemoBoard.zip");
test("every view loads with no console/CSP/page errors; datasheet upload works", async ({ page, request }) => {
  const errs: string[] = [];
  page.on("pageerror", (e) => errs.push("pageerror: " + e.message));
  page.on("console", (m) => { if (m.type() === "error") errs.push("console: " + m.text()); });
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  const pid = (await up.json()).project.id;
  const jid = (await (await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Deep" } })).json()).job_id;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60000 }).toBe("completed");
  await page.goto("/"); await page.locator(`[data-open-project="${pid}"]`).click();
  const views = await page.locator("[data-nav]").evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.nav!));
  console.log("VIEWS:", views.join(","));
  for (const v of views) {
    const el = page.locator(`[data-nav="${v}"]`);
    if (!(await el.isEnabled())) { console.log("disabled:", v); continue; }
    await el.click(); await page.waitForTimeout(500);
    await page.screenshot({ path: `/tmp/claude-0/shots/${v}.png` });
  }
  if (views.includes("datasheets")) {
    await page.locator('[data-nav="datasheets"]').click();
    await page.locator("#dsfile").setInputFiles("/tmp/claude-0/ds.pdf");
    await expect(page.locator(".card", { hasText: "ds.pdf" }).first()).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: "/tmp/claude-0/shots/datasheets-after.png" });
  }
  console.log("ERRORS:", JSON.stringify(errs, null, 1));
  expect(errs).toEqual([]);
});
