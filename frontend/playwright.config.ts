import { defineConfig } from "@playwright/test";

// 介面測試：在暫存資料庫上跑離線版（tests/e2e_server.py），用已安裝的 Google Chrome，不另外下載瀏覽器。
// 先 npm run build，測的是 frontend/dist。
const PORT = 8799;

export default defineConfig({
  testDir: "e2e",
  // 不叫 *.test.ts／*.spec.ts，免得 vitest 也去跑它們。
  testMatch: "**/*.e2e.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: "chrome",
    viewport: { width: 1400, height: 900 },
    locale: "zh-TW",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `..\\.venv\\Scripts\\python.exe ..\\tests\\e2e_server.py ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/tag-database`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
