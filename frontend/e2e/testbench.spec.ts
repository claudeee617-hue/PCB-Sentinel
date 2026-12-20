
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

test("SPICE testbench builder: safe decks, selection works", async ({ page, request }) => {
  const pid = await importAndRun(request); const errors: string[] = [];
  await openView(page, pid, "testbench", errors);
  await expect(page.getByRole("heading", { name: "SPICE testbench builder" })).toBeVisible();
  await expect(page.locator("pre.tbnet")).toBeVisible();
  const items = page.locator("[data-tb]");
  const n = await items.count();
  expect(n).toBeGreaterThan(0);
  if (n > 1) {
    const second = await items.nth(1).getAttribute("data-tb");
    await items.nth(1).click();
    await expect(page.locator(".tb-item.on")).toHaveAttribute("data-tb", second!);
  }
  const text = (await page.locator("pre.tbnet").innerText()).toLowerCase();
  expect(text).toContain(".end");
  expect(text).not.toContain(".control");
  expect(text).not.toContain(".include");
  expect(errors).toEqual([]);
});
