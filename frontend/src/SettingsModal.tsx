import { useEffect, useRef, useState } from "react";
import { request } from "./api";
import { LanSection } from "./LanSection";
import type { Provider, Settings, TagDatabaseStatus } from "./types";

type KeyProvider = "gemini" | "openrouter";

const KEY_LABELS: Record<KeyProvider, { title: string; hint: string }> = {
  gemini: { title: "Gemini API Key", hint: "在 Google AI Studio 建立。" },
  openrouter: { title: "OpenRouter API Key", hint: "在 openrouter.ai 的 Keys 頁面建立（以 sk-or- 開頭）。" },
};

type RestoreSummary = {
  applied: boolean;
  /** favorite_tags：收藏（ADR 0016），只會新增、不會衝突。 */
  /** lora_presets：LoRA 預設（ADR 0021）。 */
  added: { mappings: string[]; tag_lists: string[]; prompt_presets: string[]; lora_presets?: string[]; favorite_tags?: string[] };
  conflicts: { mappings: string[]; tag_lists: string[]; prompt_presets: string[]; lora_presets?: string[] };
  unchanged: number;
};

type Props = {
  settings: Settings;
  onClose: () => void;
  onSettings: (settings: Settings) => void;
  onRestored: () => Promise<void>;
  setMessage: (message: string) => void;
  database: TagDatabaseStatus | null;
  onDatabase: (status: TagDatabaseStatus) => void;
  /** 滑鼠停在 Tag 上顯示範例縮圖（ADR 0022）。 */
  examples: boolean;
  onExamples: (value: boolean) => void;
};

function describeRestore(summary: RestoreSummary): string {
  const added = summary.added;
  const conflicts = summary.conflicts;
  const favorites = added.favorite_tags?.length ?? 0;
  const loras = added.lora_presets?.length ?? 0;
  const addedCount = added.mappings.length + added.tag_lists.length + added.prompt_presets.length + loras + favorites;
  const conflictNames = [
    ...conflicts.mappings,
    ...conflicts.tag_lists,
    ...conflicts.prompt_presets,
    ...(conflicts.lora_presets ?? []),
  ];
  const conflictCount = conflictNames.length;
  const lines = [
    `將新增：本機對應 ${added.mappings.length} 筆、Tag 清單 ${added.tag_lists.length} 組、Prompt 預設 ${added.prompt_presets.length} 個、LoRA 預設 ${loras} 個、收藏 ${favorites} 個。`,
  ];
  if (added.tag_lists.length) lines.push(`新增的清單：${added.tag_lists.join("、")}`);
  if (conflictCount) {
    const names = conflictNames;
    lines.push(`有 ${conflictCount} 筆名稱相同但內容不同，會保留目前版本：${names.slice(0, 8).join("、")}${names.length > 8 ? "…" : ""}`);
  }
  lines.push(`已有相同內容而略過：${summary.unchanged} 筆。設定與 API Key 不會被還原。`);
  if (!addedCount) lines.push("沒有可新增的資料。");
  return lines.join("\n");
}

export function SettingsModal({
  settings,
  onClose,
  onSettings,
  onRestored,
  setMessage,
  database,
  onDatabase,
  examples,
  onExamples,
}: Props) {
  const [testing, setTesting] = useState(false);
  const standalone = Boolean(database?.standalone);
  // 設定視窗蓋住整個頁面，所以結果顯示在視窗內，而不是頁面上方的狀態列。
  const [status, setStatus] = useState<{ text: string; ok: boolean } | null>(null);

  async function attempt(action: () => Promise<void>) {
    setStatus(null);
    try {
      await action();
    } catch (error) {
      setStatus({ text: error instanceof Error ? error.message : "操作失敗", ok: false });
    }
  }
  const form = useRef<HTMLFormElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog.current?.showModal();
    // 關閉後焦點回到打開它的按鈕。
    return () => opener?.focus();
  }, []);
  const restoreInput = useRef<HTMLInputElement>(null);

  function currentValues() {
    const data = new FormData(form.current ?? undefined);
    return {
      ...settings,
      inference_provider: data.get("provider") as Provider,
      strata_model: String(data.get("strata_model")),
      strata_endpoint: String(data.get("strata_endpoint")),
      gemini_model: String(data.get("gemini_model")),
      openrouter_model: String(data.get("openrouter_model")).trim(),
    };
  }

  function saveSettings(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    return attempt(async () => {
      const saved = await request<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(currentValues()) });
      onSettings(saved);
      onClose();
      setMessage("設定已儲存。API Key 不會顯示或存入瀏覽器。");
    });
  }

  function testConnection() {
    // 測試的是「已儲存」的設定，所以先存再測，避免畫面上的值與實際使用的不一致。
    setTesting(true);
    return attempt(async () => {
      const saved = await request<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(currentValues()) });
      onSettings(saved);
      const result = await request<{ ok: boolean; message: string }>("/api/settings/test", { method: "POST" });
      setStatus({ text: result.message, ok: result.ok });
    }).finally(() => setTesting(false));
  }

  function saveKey(provider: KeyProvider, event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const target = event.currentTarget;
    const data = new FormData(target);
    return attempt(async () => {
      await request(`/api/credentials/${provider}`, {
        method: "PUT",
        body: JSON.stringify({ api_key: String(data.get("api_key")).trim() }),
      });
      onSettings({ ...settings, [`${provider}_credentials_configured`]: true });
      target.reset();
      setStatus({ text: `${KEY_LABELS[provider].title} 已保存到 Windows Credential Manager。`, ok: true });
    });
  }

  function databaseAction(path: string, body?: object) {
    return attempt(async () => {
      onDatabase(
        await request<TagDatabaseStatus>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
      );
    });
  }

  function exportBackup() {
    return attempt(async () => {
      const { data } = await request<{ data: unknown }>("/api/backup");
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `danbooru-tag-explorer-backup-${new Date().toISOString().slice(0, 10)}.json`;
      link.click();
      URL.revokeObjectURL(url);
      setStatus({ text: "已匯出個人資料備份（不含 API Key 與快取）。", ok: true });
    });
  }

  function restoreBackup(file?: File) {
    if (!file) return Promise.resolve();
    return attempt(async () => {
      let data: unknown;
      try {
        data = JSON.parse(await file.text());
      } catch {
        throw new Error("這不是有效的 JSON 備份檔。");
      }
      const preview = await request<RestoreSummary>("/api/backup/restore", {
        method: "POST",
        body: JSON.stringify({ data, apply: false }),
      });
      if (!window.confirm(`${describeRestore(preview)}\n\n要合併這份備份嗎？`)) {
        setStatus({ text: "已取消還原。", ok: true });
        return;
      }
      await request<RestoreSummary>("/api/backup/restore", {
        method: "POST",
        body: JSON.stringify({ data, apply: true }),
      });
      await onRestored();
      setStatus({ text: "備份已合併到目前的資料。", ok: true });
    });
  }

  return (
    // 原生 dialog：showModal() 讓焦點留在視窗內、背後的頁面不能操作，Esc 會關閉。
    <dialog className="modal" ref={dialog} aria-label={standalone ? "設定（離線版）" : "設定"} onClose={onClose}>
      {status && (
        <p className={status.ok ? "modal-status" : "modal-status error"} role="status">
          {status.text}
        </p>
      )}
      {standalone && (
        <div className="credential backup">
          <div className="modal-head">
            <h2>設定（離線版）</h2>
            <button type="button" onClick={onClose}>
              ×
            </button>
          </div>
          <p>離線版不連網、不使用任何 AI 或 API Key；所有 Tag 與中文名稱都來自程式內附的 Tag 資料庫。</p>
        </div>
      )}
      {!standalone && (
      <form ref={form} onSubmit={saveSettings}>
        <div className="modal-head">
          <h2>設定</h2>
          <button type="button" onClick={onClose}>
            ×
          </button>
        </div>
        <label>
          AI 供應商
          <select name="provider" defaultValue={settings.inference_provider}>
            <option value="strata">本機 Strata</option>
            <option value="gemini">Gemini</option>
            <option value="openrouter">OpenRouter</option>
          </select>
        </label>
        <label>
          Strata 位址
          <input name="strata_endpoint" defaultValue={settings.strata_endpoint} />
        </label>
        <label>
          Strata 模型
          <input name="strata_model" defaultValue={settings.strata_model} />
        </label>
        <label>
          Gemini 模型
          <input name="gemini_model" defaultValue={settings.gemini_model} />
        </label>
        <label>
          OpenRouter 模型
          <input
            name="openrouter_model"
            defaultValue={settings.openrouter_model}
            placeholder="例如 google/gemini-2.5-flash"
            pattern="[A-Za-z0-9][A-Za-z0-9._\/:\-]*"
            title="OpenRouter 上的模型 ID，例如 google/gemini-2.5-flash"
            spellCheck={false}
            autoComplete="off"
          />
        </label>
        <p>
          Gemini 會把文字查詢傳送至 Google；OpenRouter 會傳送至 OpenRouter 與它轉送的模型供應商；本機 Strata
          不會傳出去。背景翻譯也使用這裡選的供應商。系統不會自動切換供應商。
        </p>
        <button>儲存設定</button>
        <button type="button" className="ghost" disabled={testing} onClick={testConnection}>
          {testing ? "測試中…" : "儲存並測試連線"}
        </button>
      </form>
      )}
      {!standalone && (
      <div className="credentials">
        {(["openrouter", "gemini"] as const).map(provider => (
          <form key={provider} className="credential" onSubmit={event => saveKey(provider, event)}>
            <h3>{KEY_LABELS[provider].title}</h3>
            <p>
              {settings[`${provider}_credentials_configured`] ? "已設定（不會顯示原值）" : "尚未設定"}。
              {KEY_LABELS[provider].hint}
            </p>
            <input name="api_key" type="password" placeholder="貼上新的 API Key" autoComplete="off" required />
            <button>儲存到 Windows Credential Manager</button>
          </form>
        ))}
      </div>
      )}
      {database?.available && (
        <div className="credential backup">
          <h3>本機 Tag 資料庫</h3>
          {standalone ? (
            <p>
              程式內附的固定資料庫（不會更新）：一般與 meta Tag 全部、角色與作品 Tag（貼文 100 以上），連同別名、其他語言名稱、
              Danbooru 的 Tag 群組頁與上下層關係。畫師與冷門角色不在資料庫中。
            </p>
          ) : (
          <p>
            從 Danbooru 一次下載一般與 meta Tag（全部）、角色與作品 Tag（貼文 100 以上），連同別名與其他語言名稱；
            完成後搜尋完全離線，相關 Tag 不提供。畫師與冷門角色不在資料庫中，會顯示為查無。
            貼文 100 以上的一般 Tag 會用目前選擇的 AI 在背景翻成中文，你自己改過的中文不會被覆蓋。
          </p>
          )}
          <dl className="database-stats">
            <dt>狀態</dt>
            <dd>
              {database.sync?.state === "running"
                ? `下載中：${database.sync.stage ?? "準備中"}（已存 ${database.sync.saved.toLocaleString()} 筆）`
                : database.ready
                  ? "已就緒（離線搜尋）"
                  : "尚未建立（搜尋暫時連線 Danbooru）"}
            </dd>
            {database.sync?.error && (
              <>
                <dt>上次更新</dt>
                <dd>{database.sync.error}</dd>
              </>
            )}
            <dt>最後更新</dt>
            <dd>
              {database.last_synced_at ? new Date(database.last_synced_at).toLocaleString() : "從未"}
              {standalone ? "（固定，不會更新）" : "（超過 7 天會自動更新）"}
            </dd>
            <dt>Tag 數</dt>
            <dd>
              {(database.counts?.tags ?? 0).toLocaleString()} 個，別名 {(database.counts?.aliases ?? 0).toLocaleString()}、其他名稱{" "}
              {(database.counts?.other_names ?? 0).toLocaleString()}
            </dd>
            {database.translation && (
              <>
                <dt>中文翻譯</dt>
                <dd>
                  {database.translation.done.toLocaleString()} / {database.translation.total.toLocaleString()}
                  {database.translation.failed ? `（${database.translation.failed} 個翻不出來）` : ""}
                  {database.translation.state === "running" && " · 翻譯中"}
                  {database.translation.state === "paused" && " · 已暫停"}
                  {database.translation.error && ` · ${database.translation.error}`}
                </dd>
              </>
            )}
          </dl>
          {!standalone && (
          <>
          <button
            type="button"
            disabled={database.sync?.state === "running"}
            onClick={() => databaseAction("/api/tag-database/sync")}
          >
            {database.sync?.state === "running" ? "更新中…" : "立即更新"}
          </button>
          {database.translation?.state === "paused" || database.translation?.state === "failed" ? (
            <button type="button" className="ghost" onClick={() => databaseAction("/api/tag-database/translation", { action: "resume" })}>
              繼續翻譯
            </button>
          ) : (
            <button type="button" className="ghost" onClick={() => databaseAction("/api/tag-database/translation", { action: "pause" })}>
              暫停翻譯
            </button>
          )}
          </>
          )}
        </div>
      )}
      {!standalone && (
        <div className="credential examples-setting">
          <h3>範例圖</h3>
          <label className="checkbox">
            <input type="checkbox" checked={examples} onChange={event => onExamples(event.target.checked)} />
            滑鼠停在 Tag 上時顯示範例縮圖
          </label>
          <p>
            從 Danbooru 取得這個 Tag 三張全年齡分級、評分高的圖的小縮圖，會把 Tag 名稱傳給 Danbooru。只有停留一會兒才會去抓，抓過的會暫存一天。
          </p>
        </div>
      )}
      {!standalone && <LanSection attempt={attempt} />}
      <div className="credential backup">
        <h3>個人資料備份</h3>
        <p>備份包含本機對應、所有 Tag 清單、Prompt 預設與設定，不含 API Key 與快取。還原只會新增，不會覆蓋現有資料。</p>
        <button type="button" onClick={exportBackup}>
          匯出備份
        </button>
        <button type="button" className="ghost" onClick={() => restoreInput.current?.click()}>
          還原備份…
        </button>
        <input
          ref={restoreInput}
          type="file"
          accept="application/json,.json"
          hidden
          onChange={event => {
            const file = event.target.files?.[0];
            event.target.value = "";
            void restoreBackup(file);
          }}
        />
      </div>
    </dialog>
  );
}
