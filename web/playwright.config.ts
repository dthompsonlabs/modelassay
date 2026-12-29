import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 4591);
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 4,
  reporter: process.env.CI ? "github" : "line",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } },
    { name: "phone", use: { ...devices["Pixel 7"] }, grep: /@every-size/ },
  ],
  webServer: {
    command: `uv run modelassay --no-browser --port ${PORT}`,
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    env: { MODELASSAY_DATA_DIR: `test-results/data-${process.pid}`, MODELASSAY_LMSTUDIO_URL: "http://127.0.0.1:9/v1", MODELASSAY_OLLAMA_URL: "http://127.0.0.1:9/v1" },
  },
});
