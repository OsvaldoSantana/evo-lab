import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";

// Tests open the committed single-file preview over file://, so no web server is started.
// PLAYWRIGHT_CHROMIUM_PATH (or a preinstalled /opt/pw-browsers/chromium) overrides the download.
const preinstalled = "/opt/pw-browsers/chromium";
const executablePath =
  process.env.PLAYWRIGHT_CHROMIUM_PATH ?? (existsSync(preinstalled) ? preinstalled : undefined);

export default defineConfig({
  testDir: "e2e",
  forbidOnly: true,
  retries: 0,
  workers: 2,
  timeout: 90_000,
  reporter: "list",
  use: { trace: "off", launchOptions: executablePath ? { executablePath } : {} },
});
