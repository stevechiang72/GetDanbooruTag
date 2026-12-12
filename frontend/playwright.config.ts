import { defineConfig } from "@playwright/test";

// 介面測試：在暫存資料庫上跑離線版與完整版（tests/e2e_server.py），用已安裝的 Google Chrome，不另外下載瀏覽器。
// 完整版用寫好答案的假 AI 和假範例圖，不連 Danbooru。先 npm run build，測的是 frontend/dist。
const OFFLINE_PORT = 8799;
const FULL_PORT = 8798;

const server = (port: number, mode = "") => ({
  command: `..\\.venv\\Scripts\\python.exe ..\\tests\\e2e_server.py ${port} ${mode}`.trim(),
  url: `http://127.0.0.1:${port}/api/tag-database`,
  reuseExistingServer: false,
  timeout: 60_000,
});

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
    channel: "chrome",
    viewport: { width: 1400, height: 900 },
    locale: "zh-TW",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "offline", testMatch: "tray.e2e.ts", use: { baseURL: `http://127.0.0.1:${OFFLINE_PORT}` } },
    { name: "full", testMatch: "full.e2e.ts", use: { baseURL: `http://127.0.0.1:${FULL_PORT}` } },
  ],
  webServer: [server(OFFLINE_PORT), server(FULL_PORT, "full")],
});
