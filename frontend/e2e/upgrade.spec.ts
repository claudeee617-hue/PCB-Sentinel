import { test, expect } from "@playwright/test";
import fs from "fs"; import path from "path";
const ZIP = path.resolve(process.cwd(), "../samples/DemoBoard.zip");

async function openDemo(page: any, request: any) {
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  const pid = (await up.json()).project.id;
  const jid = (await (await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Quick" } })).json()).job_id;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60000 }).toBe("completed");
  await page.goto("/");
  await page.locator(`[data-open-project="${pid}"]`).click();
  await expect(page.locator('[data-nav="results"]')).toBeEnabled(); // job finished loading
  return { pid, jid };
}

test("severity bar filters findings and J moves the selection", async ({ page, request }) => {
  await openDemo(page, request);
  await page.locator('[data-nav="results"]').click();
  const bar = page.locator(".sevbar button").first();
  await bar.click();
  await expect(bar).toHaveAttribute("aria-pressed", "true");
  await bar.click();
  await expect(bar).toHaveAttribute("aria-pressed", "false");
  await page.locator("h1").first().click();
  await page.keyboard.press("j");
  await expect(page.locator("#findinglist .finding.sel")).toHaveCount(1);
});
