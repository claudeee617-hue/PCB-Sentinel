
import { test, expect, APIRequestContext, Page } from "@playwright/test";
import fs from "fs";
import path from "path";
const ZIP = process.env.PCB_SENTINEL_DEMO_ZIP || path.resolve(process.cwd(), "../samples/DemoBoard.zip");
async function importAndRun(request: APIRequestContext) {
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  expect(up.ok()).toBeTruthy();
  const pid = (await up.json()).project.id as string;
  const r = await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Deep" } });
  expect(r.ok()).toBeTruthy();
  const jid = (await r.json()).job_id as string;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60_000 }).toBe("completed");
  return pid;
}
async function openView(page: Page, pid: string, view: string, errors: string[]) {
  page.on("pageerror", (e: Error) => errors.push(e.message));
  await page.goto("/");
  await page.locator(`[data-open-project="${pid}"]`).click();
  await expect(page.locator(`[data-nav="${view}"]`)).toBeEnabled();
  await page.locator(`[data-nav="${view}"]`).click();
}

test("net explorer: select a net, highlight it on the board, clear it", async ({ page, request }) => {
  const pid = await importAndRun(request); const errors: string[] = [];
  await openView(page, pid, "nets", errors);
  await expect(page.getByRole("heading", { name: "Net explorer" })).toBeVisible();
  await page.locator('[data-net="GND"]').click();
  await expect(page.locator(".net-detail h2").first()).toHaveText("GND");
  await page.locator("[data-net-board]").first().click();
  await expect(page.getByRole("heading", { name: /PCB viewer/ })).toBeVisible();
  await expect(page.locator(".chip.on", { hasText: "net: GND" })).toBeVisible();
  await page.locator("#clearnet").click();
  await expect(page.locator("#clearnet")).toHaveCount(0);
  expect(errors).toEqual([]);
});
