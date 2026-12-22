import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  use: {
    baseURL: process.env.PCB_SENTINEL_BASE_URL || "http://127.0.0.1:8000",
    trace: "on-first-retry",
  },
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "firefox", use: { browserName: "firefox" } },
    // Playwright WebKit provides Safari-engine coverage; native Safari is tested on macOS in CI.
    { name: "webkit-safari-engine", use: { browserName: "webkit" } },
  ],
  reporter: [["list"]],
});
