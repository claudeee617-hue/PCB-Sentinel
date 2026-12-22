import { test, expect } from "@playwright/test";
import fs from "fs";
import path from "path";

const ZIP = process.env.PCB_SENTINEL_DEMO_ZIP || path.resolve(process.cwd(), "../samples/DemoBoard.zip");

test("sidebar is grouped into sections", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".nav-group").first()).toBeVisible();
  const groups = await page.locator(".nav-group").allInnerTexts();
  expect(groups.map((g) => g.trim().toLowerCase())).toEqual(["workspace", "inspect", "manufacturing", "simulate", "review & release"]);
});

test("specialist cards keep their titles after loading", async ({ page, request }) => {
  const up = await request.post("/api/projects/import", { multipart: { file: { name: "DemoBoard.zip", mimeType: "application/zip", buffer: fs.readFileSync(ZIP) } } });
  const pid = (await up.json()).project.id as string;
  const r = await request.post(`/api/projects/${pid}/jobs`, { data: { profile: "Deep" } });
  const jid = (await r.json()).job_id as string;
  await expect.poll(async () => (await (await request.get(`/api/jobs/${jid}`)).json()).job.status, { timeout: 60_000 }).toBe("completed");
  await page.goto("/");
  await page.locator(`[data-open-project="${pid}"]`).first().click();
  await expect(page.locator('[data-nav="specialists"]')).toBeEnabled();
  await page.locator('[data-nav="specialists"]').click();
  await expect(page.getByRole("heading", { name: "Net classification (F01)" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Net criticality index (F02)" })).toBeVisible();
});
