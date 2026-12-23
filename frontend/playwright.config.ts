import { defineConfig } from "@playwright/test";

const python = process.env.PYTHON ?? "python";

export default defineConfig({
  testDir: "e2e",
  workers: 1, // the tests share one memory and reset it
  use: { baseURL: "http://127.0.0.1:3100" },
  webServer: [
    {
      command: `${python} -m uvicorn app.main:app --port 8100`,
      cwd: "../backend",
      url: "http://127.0.0.1:8100/health",
      env: { AFTERMATH_DB: ":memory:", AFTERMATH_TODAY: "2026-06-07", AFTERMATH_ALLOW_RESET: "true" },
    },
    {
      command: "npx next start --hostname 127.0.0.1 --port 3100",
      url: "http://127.0.0.1:3100",
      env: { BACKEND_URL: "http://127.0.0.1:8100" },
    },
  ],
});
