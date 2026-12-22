import { test, expect } from "@playwright/test";

test("live toolchain panel refreshes status and runs the local self-test", async ({ page }) => {
  await page.goto("/");
  const trigger = page.locator("#ps-toolchain-trigger");
  await expect(trigger).toContainText("Toolchain");

  await trigger.click();
  const panel = page.locator("#ps-toolchain-popover");
  await expect(panel).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Live toolchain" })).toBeVisible();

  await page.locator("#ps-toolchain-refresh").click();
  await expect(page.locator("#ps-toolchain-results")).toContainText(/KiCad CLI|ngspice/);

  await page.locator("#ps-toolchain-selftest").click();
  await expect(page.locator("#ps-toolchain-selftest-results")).toContainText(/Self-test:/, { timeout: 30_000 });
  await expect(page.locator("#ps-toolchain-selftest-results")).toContainText(/BLOCKED|PARTIAL|PASS/);
});
