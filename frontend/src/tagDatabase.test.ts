import { describe, expect, it } from "vitest";
import { databaseSummary, isDatabaseBusy } from "./tagDatabase";
import type { TagDatabaseStatus } from "./types";

const ready: TagDatabaseStatus = {
  available: true,
  ready: true,
  counts: { tags: 210000, aliases: 1, other_names: 2 },
  sync: { state: "idle", stage: null, saved: 0, error: null },
  translation: { state: "running", error: null, done: 1200, total: 25000, failed: 3 },
};

describe("databaseSummary", () => {
  it("shows the fixed snapshot in the standalone edition", () => {
    const status: TagDatabaseStatus = { ...ready, standalone: true, last_synced_at: "2026-12-10T05:30:00+00:00" };
    expect(databaseSummary(status)).toBe("離線版 · 210,000 個 Tag · 資料日期 2026-12-10");
  });

  it("says nothing when the server has no Tag Database", () => {
    expect(databaseSummary({ available: false, ready: false })).toBeNull();
  });

  it("shows download progress first", () => {
    const status: TagDatabaseStatus = { ...ready, ready: false, sync: { state: "running", stage: "Tag 別名", saved: 1500, error: null } };
    expect(databaseSummary(status)).toBe("正在下載本機 Tag 資料庫：Tag 別名（已存 1,500 筆）");
    expect(isDatabaseBusy(status)).toBe(true);
  });

  it("explains that search stays online until the first download completes", () => {
    const status: TagDatabaseStatus = { ...ready, ready: false, sync: { state: "failed", stage: null, saved: 0, error: "下載中斷。" } };
    expect(databaseSummary(status)).toBe("下載中斷。 搜尋暫時連線 Danbooru。");
  });

  it("reports translation progress once offline", () => {
    expect(databaseSummary(ready)).toBe("離線模式 · 210,000 個 Tag · 背景翻譯中 1,200/25,000");
    expect(isDatabaseBusy({ ...ready, translation: { ...ready.translation!, state: "idle" } })).toBe(false);
  });
});
