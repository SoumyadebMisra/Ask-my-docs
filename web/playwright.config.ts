import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  use: {
    ...devices[process.env.WORKSPACE_TEST_BROWSER === "firefox" ? "Desktop Firefox" : "Desktop Chrome"], baseURL: "http://127.0.0.1:8060", trace: "retain-on-failure" },
  webServer: {
    command: "PYTHONPATH=..:../tests ../.venv/bin/python -m uvicorn workspace_browser_fixture:app --host 127.0.0.1 --port 8060",
    url: "http://127.0.0.1:8060/api/health",
  },
});
