import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  use: {
    baseURL: process.env.PCB_SENTINEL_BASE_URL || "http://127.0.0.1:8000",
    trace: "on-first-retry",
  },
  reporter: [["list"]],
});
