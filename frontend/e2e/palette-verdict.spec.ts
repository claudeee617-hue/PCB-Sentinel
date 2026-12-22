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

test("command palette: open with Ctrl+K, filter, jump with Enter, Esc restores focus", async ({ page, request }) => {
  await openDemo(page, request);
  await page.keyboard.press("Control+k");
  const dlg = page.getByRole("dialog", { name: /jump to a view/i });
  await expect(dlg).toBeVisible();
  await expect(page.locator("#pal-input")).toBeFocused();
  await page.keyboard.type("3d");
  await expect(page.locator(".pal-item.active .pal-label")).toHaveText("3D viewer");
  await page.keyboard.press("Enter");
  await expect(dlg).toBeHidden();
  await expect(page.locator('[data-nav="viewer3d"]')).toHaveClass(/active/);
  // opens again, finds nothing, shows guidance, Esc closes
  await page.keyboard.press("Control+k");
  await page.keyboard.type("zzzzqq");
  await expect(page.locator(".pal-empty")).toContainText("Nothing matches");
  await page.keyboard.press("Escape");
  await expect(dlg).toBeHidden();
  // "/" opens it outside inputs, and the topbar button works too
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("/");
  await expect(dlg).toBeVisible();
  await page.keyboard.press("Escape");
  await page.locator("[data-open-palette]").click();
  await expect(dlg).toBeVisible();
  await page.keyboard.press("Escape");
});

test("command palette: views that need a run are marked and cannot be opened without one", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Control+k");
  await page.keyboard.type("reports");
  await expect(page.locator(".pal-item.off").first()).toContainText("needs a verification run");
  await page.keyboard.press("Enter");
  await expect(page.locator('[data-nav="import"]')).toHaveClass(/active/); // nothing navigated
});

test("results: verdict hero shows the gate, a clean-check ring and working actions", async ({ page, request }) => {
  await openDemo(page, request);
  await page.locator('[data-nav="results"]').click();
  const hero = page.getByRole("region", { name: "Release gate" });
  await expect(hero).toBeVisible();
  await expect(hero.locator(".verdict-gate")).not.toBeEmpty();
  await expect(hero.getByRole("img", { name: /checks ran clean/ })).toBeVisible();
  await hero.getByRole("button", { name: "Review findings" }).click();
  await expect(page.locator("#findings-card")).toBeFocused();
  await hero.getByRole("button", { name: "Open reports" }).click();
  await expect(page.locator('[data-nav="reports"]')).toHaveClass(/active/);
});
