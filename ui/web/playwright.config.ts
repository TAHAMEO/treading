import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

const port = 8799;
// Every worker re-reads this file, so the folder is chosen once and passed on.
process.env.MM_E2E_DATA ??= mkdtempSync(join(tmpdir(), "marketmind-e2e-"));

export default defineConfig({
  testDir: "tests",
  timeout: 30_000,
  workers: 3,
  fullyParallel: true,
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1440, height: 900 }, launchOptions: { executablePath: process.env.MM_CHROMIUM } },
  webServer: {
    command: `uv run marketmind --offline --no-window --port ${port} --data ${process.env.MM_E2E_DATA}`,
    cwd: "../..",
    url: `http://127.0.0.1:${port}/api/overview`,
    timeout: 40_000,
  },
});
