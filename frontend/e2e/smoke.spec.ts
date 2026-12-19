import { test, expect } from "@playwright/test";

test("dashboard loads and health reports v1.4.0", async ({ page }) => {
  const res = await page.goto("/");
  expect(res?.ok()).toBeTruthy();
  await expect(page).toHaveTitle(/PCB Sentinel/i);

  const health = await page.request.get("/api/health");
  expect(health.ok()).toBeTruthy();
  const body = await health.json();
  expect(body.status).toBe("ok");
  expect(body.version).toBe("1.4.0");
});
