import { useRef, useState } from "react";
import { request } from "./api";
import type { Settings } from "./types";

type RestoreSummary = {
  applied: boolean;
  added: { mappings: string[]; tag_lists: string[]; prompt_presets: string[] };
  conflicts: { mappings: string[]; tag_lists: string[]; prompt_presets: string[] };
  unchanged: number;
};

type Props = {
  settings: Settings;
  onClose: () => void;
  onSettings: (settings: Settings) => void;
  onRestored: () => Promise<void>;
  setMessage: (message: string) => void;
};

function describeRestore(summary: RestoreSummary): string {
  const added = summary.added;
  const conflicts = summary.conflicts;
  const addedCount = added.mappings.length + added.tag_lists.length + added.prompt_presets.length;
  const conflictCount = conflicts.mappings.length + conflicts.tag_lists.length + conflicts.prompt_presets.length;
  const lines = [
    `將新增：本機對應 ${added.mappings.length} 筆、Tag 清單 ${added.tag_lists.length} 組、Prompt 預設 ${added.prompt_presets.length} 個。`,
  ];
  if (added.tag_lists.length) lines.push(`新增的清單：${added.tag_lists.join("、")}`);
  if (conflictCount) {
    const names = [...conflicts.mappings, ...conflicts.tag_lists, ...conflicts.prompt_presets];
    lines.push(`有 ${conflictCount} 筆名稱相同但內容不同，會保留目前版本：${names.slice(0, 8).join("、")}${names.length > 8 ? "…" : ""}`);
  }
  lines.push(`已有相同內容而略過：${summary.unchanged} 筆。設定與 API Key 不會被還原。`);
  if (!addedCount) lines.push("沒有可新增的資料。");
  return lines.join("\n");
}

export function SettingsModal({ settings, onClose, onSettings, onRestored, setMessage }: Props) {
  const [testing, setTesting] = useState(false);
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
  const restoreInput = useRef<HTMLInputElement>(null);

  function currentValues() {
    const data = new FormData(form.current ?? undefined);
    return {
      ...settings,
      inference_provider: data.get("provider") as "strata" | "gemini",
      strata_model: String(data.get("strata_model")),
      strata_endpoint: String(data.get("strata_endpoint")),
      gemini_model: String(data.get("gemini_model")),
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

  function saveGeminiKey(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const target = event.currentTarget;
    const data = new FormData(target);
    return attempt(async () => {
      await request("/api/credentials/gemini", {
        method: "PUT",
        body: JSON.stringify({ api_key: String(data.get("gemini_key")) }),
      });
      onSettings({ ...settings, gemini_credentials_configured: true });
      target.reset();
      setStatus({ text: "Gemini API Key 已保存到 Windows Credential Manager。", ok: true });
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
    <div className="modal">
      {status && (
        <p className={status.ok ? "modal-status" : "modal-status error"} role="status">
          {status.text}
        </p>
      )}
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
        <p>Gemini 會把本次文字查詢傳送至 Google；本機 Strata 不會。系統不會自動切換供應商。</p>
        <button>儲存設定</button>
        <button type="button" className="ghost" disabled={testing} onClick={testConnection}>
          {testing ? "測試中…" : "儲存並測試連線"}
        </button>
      </form>
      <form className="credential" onSubmit={saveGeminiKey}>
        <h3>Gemini API Key</h3>
        <p>{settings.gemini_credentials_configured ? "已設定（不會顯示原值）" : "尚未設定"}</p>
        <input name="gemini_key" type="password" placeholder="貼上新的 API Key" required />
        <button>儲存到 Windows Credential Manager</button>
      </form>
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
    </div>
  );
}
