import { test, expect } from "@playwright/test";
import fs from "fs"; import path from "path";
const ZIP = path.resolve(process.cwd(), "../samples/DemoBoard.zip");
test("datasheet view full page", async ({ page, request }) => {
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  const pid = (await up.json()).project.id;
  const jid = (await (await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Quick" } })).json()).job_id;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60000 }).toBe("completed");
  await page.goto("/"); await page.locator(`[data-open-project="${pid}"]`).click();
  await page.locator('[data-nav="datasheets"]').click();
  await page.screenshot({ path: "/tmp/claude-0/shots/ds-empty.png" });
  await page.locator("#dsfile").setInputFiles("/tmp/claude-0/ds.pdf");
  await expect(page.locator(".card", { hasText: "ds.pdf" }).first()).toBeVisible({ timeout: 15000 });
  console.log("scrollY", await page.evaluate(() => window.scrollY), "main scrollTop", await page.evaluate(() => (document.querySelector("main") as HTMLElement)?.scrollTop));
  await page.evaluate(() => { window.scrollTo(0,0); const m=document.querySelector("main") as HTMLElement; if(m) m.scrollTop=0; });
  await page.waitForTimeout(1200); await page.screenshot({ path: "/tmp/claude-0/shots/ds-top.png", fullPage: true });
});
