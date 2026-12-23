import { test, expect } from "@playwright/test";
import fs from "fs";
import path from "path";

const ZIP = path.resolve(process.cwd(), "../samples/DemoBoard.zip");

async function openDemo(page: any, request: any) {
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  const pid = (await up.json()).project.id;
  const jid = (await (await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Quick" } })).json()).job_id;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60000 }).toBe("completed");
  await page.goto("/");
  await page.locator(`[data-open-project="${pid}"]`).click();
  await expect(page.locator('[data-nav="results"]')).toBeEnabled();
}

test("results: a failed check on the map opens only its own findings", async ({ page, request }) => {
  await openDemo(page, request);
  await page.locator('[data-nav="results"]').click();
  const cell = page.locator(".cell.s-FAIL").first();
  const id = await cell.getAttribute("data-cell");
  await cell.click();
  await expect(page.locator("#ftext")).toHaveValue(id!);
  await expect(page.locator("#findinglist .finding").first()).toBeVisible();
});

test("tools: the card badge shows the inner result state, and Run cards start empty", async ({ page, request }) => {
  await openDemo(page, request);
  await page.locator('[data-nav="fabtools"]').click();
  const gerber = page.locator(".tk-result", { has: page.getByRole("heading", { name: /Gerber-to-PCB/ }) });
  await expect(gerber.locator(".badge").first()).not.toHaveText("OK");
  await expect(page.locator('[data-tk-slot="drill-intelligence"]')).toBeEmpty();
  await page.locator('[data-nav="collab"]').click();
  await expect(page.getByRole("heading", { name: "Audit trail (F40)" })).toBeVisible();
});

test("phone: the menu opens as a drawer and nothing overflows sideways", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openDemo(page, request);
  await expect(page.locator('[data-nav="results"]')).toBeHidden();
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.locator('[data-nav="results"]').click();
  await expect(page.locator(".verdict")).toBeVisible();
  await expect(page.locator('[data-nav="results"]')).toBeHidden();
  const over = await page.locator(".main").evaluate((m: HTMLElement) => m.scrollWidth - m.clientWidth);
  expect(over).toBeLessThanOrEqual(1);
});
