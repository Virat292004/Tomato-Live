import { defineConfig } from "@playwright/test";
export default defineConfig({
  timeout: 100000,
  workers: 1,
  use: {
    extraHTTPHeaders: { "X-Automation": "1" },
    baseURL: process.env.TEST_BASE_URL || "http://127.0.0.1:5173",
    channel: process.platform === "win32" ? "msedge" : undefined,
    headless: true,
  },
  expect: { timeout: 12000 },
});
