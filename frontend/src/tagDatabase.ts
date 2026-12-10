import type { TagDatabaseStatus } from "./types";

/** 背景有工作在跑時要較常更新狀態。 */
export function isDatabaseBusy(status: TagDatabaseStatus | null): boolean {
  return status?.sync?.state === "running" || status?.translation?.state === "running";
}

/** 頁首顯示的一行狀態；沒有本機資料庫功能時不顯示。 */
export function databaseSummary(status: TagDatabaseStatus | null): string | null {
  if (!status?.available) return null;
  if (status.standalone) {
    const date = status.last_synced_at ? ` · 資料日期 ${status.last_synced_at.slice(0, 10)}` : "";
    return `離線版 · ${(status.counts?.tags ?? 0).toLocaleString()} 個 Tag${date}`;
  }
  const sync = status.sync;
  const translation = status.translation;
  if (sync?.state === "running") {
    return `正在下載本機 Tag 資料庫：${sync.stage ?? "準備中"}（已存 ${sync.saved.toLocaleString()} 筆）`;
  }
  if (!status.ready) {
    return sync?.state === "failed"
      ? `${sync.error ?? "下載失敗"} 搜尋暫時連線 Danbooru。`
      : "本機 Tag 資料庫尚未建立，搜尋暫時連線 Danbooru。";
  }
  const tags = (status.counts?.tags ?? 0).toLocaleString();
  const progress = translation ? `${translation.done.toLocaleString()}/${translation.total.toLocaleString()}` : "";
  if (translation?.state === "running") return `離線模式 · ${tags} 個 Tag · 背景翻譯中 ${progress}`;
  if (translation?.state === "failed") return `離線模式 · ${translation.error ?? "背景翻譯已暫停"}`;
  if (translation?.state === "paused") return `離線模式 · ${tags} 個 Tag · 翻譯已暫停（${progress}）`;
  return `離線模式 · ${tags} 個 Tag · 中文 ${progress}`;
}
