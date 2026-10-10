import { useEffect, useRef, useState } from "react";

type Candidate = {
  name: string;
  chinese_name?: string;
  description?: string;
  source: string;
  post_count?: number;
  localization_source?: "cache" | "ai_inference";
};

type SearchPayload = {
  candidates: Candidate[];
  localization_pending: string[];
  localization_warning?: string | null;
};

type LocalizationsPayload = {
  localizations: Array<{
    name: string;
    chinese_name: string;
    description: string;
    localization_source: "cache" | "ai_inference";
  }>;
  missing_tags: string[];
  provider: "ollama" | "gemini";
  localization_warning?: string | null;
};

type Settings = {
  inference_provider: "ollama" | "gemini";
  ollama_model: string;
  ollama_endpoint: string;
  gemini_model: string;
  danbooru_credentials_configured: boolean;
  gemini_credentials_configured: boolean;
};

const sourceText: Record<string, string> = {
  danbooru_direct: "Danbooru",
  danbooru_other_name: "Danbooru 別名",
  danbooru_related: "Danbooru 關聯",
  local_mapping: "本機對應",
  ai_inference: "AI 推測",
};

function chineseTooltip(item: Candidate): string {
  const note = "中文內容為 AI 推測";
  if (item.description?.trim()) {
    return `${item.description.trim()}\n（${note}）`;
  }
  return note;
}

function mergeLocalizations(items: Candidate[], localized: LocalizationsPayload["localizations"]): Candidate[] {
  const byName = new Map(localized.map(item => [item.name, item]));
  return items.map(item => {
    const translation = byName.get(item.name);
    return translation ? { ...item, ...translation } : item;
  });
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new Error("無法連線至本機服務，請確認程式仍在執行。");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "操作失敗");
  }
  return response.json() as Promise<T>;
}

function readPref(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writePref(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // 無法保存偏好時仍可使用目前的選擇。
  }
}

function readPromptOption(key: string, fallback: boolean): boolean {
  const stored = readPref(key);
  return stored === null ? fallback : stored === "true";
}

function writePromptOption(key: string, value: boolean) {
  writePref(key, String(value));
}

export function App() {
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [similar, setSimilar] = useState<Candidate[]>([]);
  const [related, setRelated] = useState<Candidate[]>([]);
  const [relatedOrder, setRelatedOrder] = useState("cosine");
  const [tags, setTags] = useState<string[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [message, setMessage] = useState("輸入中文或英文概念，開始找 Tag。");
  const [showSettings, setShowSettings] = useState(false);
  const [escapeParentheses, setEscapeParentheses] = useState(() => readPromptOption("escapeParentheses", true));
  const [promptSpaces, setPromptSpaces] = useState(() => readPromptOption("promptSpaces", false));
  const [groupByCategory, setGroupByCategory] = useState(() => readPromptOption("groupByCategory", false));
  const [promptPrefix, setPromptPrefix] = useState(() => readPref("promptPrefix") ?? "");
  const [promptSuffix, setPromptSuffix] = useState(() => readPref("promptSuffix") ?? "");
  const importInput = useRef<HTMLInputElement>(null);
  const searchSequence = useRef(0);
  const relatedSequence = useRef(0);
  const similarSequence = useRef(0);
  const localizationQueue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    request<{ tags: string[] }>("/api/tag-list").then(data => setTags(data.tags)).catch(() => setMessage("無法讀取 Tag 清單。"));
    request<Settings>("/api/settings").then(setSettings).catch(() => setMessage("無法讀取設定。"));
  }, []);

  async function attempt(action: () => Promise<void>) {
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "操作失敗");
    }
  }

  function statusMessage(base: string, warning?: string | null) {
    return warning ? `${base} ${warning}` : base;
  }

  async function fillMissingChinese(
    pending: string[],
    update: React.Dispatch<React.SetStateAction<Candidate[]>>,
    isCurrent: () => boolean,
    completeMessage: string,
  ) {
    if (!pending.length) return;
    try {
      let data: LocalizationsPayload | undefined;
      const job = localizationQueue.current.then(async () => {
        data = await request<LocalizationsPayload>("/api/localizations", {
          method: "POST",
          body: JSON.stringify({ tags: pending, refresh: false }),
        });
      });
      localizationQueue.current = job.catch(() => undefined);
      await job;
      const localizationData = data;
      if (!localizationData) return;
      if (!isCurrent()) return;
      update(current => mergeLocalizations(current, localizationData.localizations));
      setMessage(statusMessage(completeMessage, localizationData.localization_warning));
    } catch {
      if (isCurrent()) setMessage("中文資料暫時無法產生；英文 Tag 仍可正常使用。");
    }
  }

  async function search() {
    const submittedQuery = query.trim();
    if (!submittedQuery) return;
    const sequence = ++searchSequence.current;
    relatedSequence.current += 1;
    similarSequence.current += 1;
    setMessage("正在搜尋 Danbooru…");
    setSimilar([]);
    setRelated([]);
    setRelatedOrder("cosine");
    try {
      const data = await request<SearchPayload>("/api/search", {
        method: "POST",
        body: JSON.stringify({ query: submittedQuery }),
      });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      if (!data.candidates.length) {
        setMessage("沒有直接結果；可確認 AI 設定後再搜尋。");
        return;
      }
      void loadRelated(data.candidates[0].name, "cosine");
      if (data.localization_pending.length) {
        setMessage(`找到 ${data.candidates.length} 個候補，正在補上中文資料…`);
        void fillMissingChinese(
          data.localization_pending,
          setCandidates,
          () => sequence === searchSequence.current,
          `找到 ${data.candidates.length} 個候補，中文資料已更新。`,
        );
      } else {
        setMessage(`找到 ${data.candidates.length} 個候補。`);
      }
    } catch (error) {
      if (sequence === searchSequence.current) {
        setMessage(error instanceof Error ? error.message : "搜尋失敗");
      }
    }
  }

  async function generateSimilar(tag: string) {
    const sequence = ++similarSequence.current;
    setMessage(`使用 ${settings?.inference_provider === "gemini" ? "Gemini" : "本機 Ollama"} 推測相似 Tag…`);
    try {
      const data = await request<SearchPayload>("/api/similar-tags", {
        method: "POST",
        body: JSON.stringify({ tag }),
      });
      if (sequence !== similarSequence.current) return;
      setSimilar(data.candidates);
      if (data.localization_pending.length) {
        setMessage("已產生相似 Tag，正在補上中文資料…");
        void fillMissingChinese(
          data.localization_pending,
          setSimilar,
          () => sequence === similarSequence.current,
          "已產生 AI 推測結果。請確認後再加入。",
        );
      } else {
        setMessage("已產生 AI 推測結果。請確認後再加入。");
      }
    } catch (error) {
      if (sequence === similarSequence.current) {
        setMessage(error instanceof Error ? error.message : "AI 服務失敗");
      }
    }
  }

  async function loadRelated(tag: string, order = "cosine") {
    const sequence = ++relatedSequence.current;
    try {
      const data = await request<SearchPayload>("/api/related-tags", {
        method: "POST",
        body: JSON.stringify({ tag, order }),
      });
      if (sequence !== relatedSequence.current) return;
      setRelated(data.candidates);
      if (data.localization_pending.length) {
        setMessage("Related Tags 已顯示，正在補上中文資料…");
        void fillMissingChinese(
          data.localization_pending,
          setRelated,
          () => sequence === relatedSequence.current,
          "Related Tags 中文資料已更新。",
        );
      }
    } catch {
      if (sequence === relatedSequence.current) setRelated([]);
    }
  }

  function rememberMapping(tag: string) {
    if (!query.trim()) return Promise.resolve();
    return attempt(async () => {
      await request("/api/mappings", { method: "PUT", body: JSON.stringify({ query, tag }) });
      setMessage(`已記住「${query}」對應 ${tag}。`);
    });
  }

  function replaceTags(nextTags: string[]) {
    return attempt(async () => {
      const data = await request<{ tags: string[] }>("/api/tag-list", {
        method: "PUT",
        body: JSON.stringify({ tags: nextTags }),
      });
      setTags(data.tags);
    });
  }

  function addTag(tag: string) {
    if (tags.includes(tag)) return Promise.resolve();
    return replaceTags([...tags, tag]);
  }

  function copy(format: "danbooru" | "prompt") {
    return attempt(async () => {
      const params = new URLSearchParams({ format });
      if (format === "prompt") {
        params.set("escape_parentheses", String(escapeParentheses));
        params.set("spaces", String(promptSpaces));
        params.set("group", String(groupByCategory));
        params.set("prefix", promptPrefix);
        params.set("suffix", promptSuffix);
      }
      const data = await request<{ text: string; unresolved?: string[] }>(`/api/tag-list/export?${params}`);
      await navigator.clipboard.writeText(data.text);
      const unresolved = data.unresolved?.length
        ? `（${data.unresolved.length} 個 Tag 無法確認分類，已視為一般 Tag）`
        : "";
      setMessage(`已複製${format === "danbooru" ? " Danbooru" : " Prompt"} 格式。${unresolved}`);
    });
  }

  function exportTextFile() {
    return attempt(async () => {
      const data = await request<{ text: string }>("/api/tag-list/export?format=danbooru");
      const url = URL.createObjectURL(new Blob([data.text], { type: "text/plain;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "danbooru-tags.txt";
      link.click();
      URL.revokeObjectURL(url);
      setMessage("已匯出 UTF-8 Tag 清單。");
    });
  }

  function importTextFile(file?: File) {
    if (!file) return Promise.resolve();
    return attempt(async () => {
      const text = await file.text();
      const data = await request<{ tags: string[] }>("/api/tag-list/import", {
        method: "POST",
        body: JSON.stringify({ text, mode: "merge" }),
      });
      setTags(data.tags);
      setMessage("已合併匯入 Tag 清單並去除重複。");
    });
  }

  function saveSettings(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!settings) return Promise.resolve();
    const data = new FormData(event.currentTarget);
    const next = {
      ...settings,
      inference_provider: data.get("provider") as "ollama" | "gemini",
      ollama_model: String(data.get("ollama_model")),
      ollama_endpoint: String(data.get("ollama_endpoint")),
      gemini_model: String(data.get("gemini_model")),
    };
    return attempt(async () => {
      const saved = await request<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(next) });
      setSettings(saved);
      setShowSettings(false);
      setMessage("設定已儲存。API Key 不會顯示或存入瀏覽器。");
    });
  }

  function saveGeminiKey(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    return attempt(async () => {
      await request("/api/credentials/gemini", {
        method: "PUT",
        body: JSON.stringify({ api_key: String(data.get("gemini_key")) }),
      });
      setSettings(current => (current ? { ...current, gemini_credentials_configured: true } : current));
      form.reset();
      setMessage("Gemini API Key 已保存到 Windows Credential Manager。");
    });
  }

  const cards = (items: Candidate[]) =>
    items.map(item => (
      <article className="candidate" key={`${item.source}-${item.name}`}>
        <div>
          <strong>{item.name}</strong>
          {item.chinese_name && (
            <span className="cn" title={chineseTooltip(item)}>
              {item.chinese_name}
            </span>
          )}
          <small>
            {sourceText[item.source] ?? item.source}
            {item.post_count ? ` · ${item.post_count.toLocaleString()} posts` : ""}
          </small>
        </div>
        <button title="加入 Tag 清單" onClick={() => addTag(item.name)}>
          ＋
        </button>
      </article>
    ));

  return (
    <main>
      <header>
        <div>
          <p className="eyebrow">LOCAL · TEXT ONLY</p>
          <h1>Danbooru Tag Explorer</h1>
          <p>中文搜尋、可驗證候補與 Tag 清單。</p>
        </div>
        <button className="settings" onClick={() => setShowSettings(true)}>
          設定
        </button>
      </header>
      <section className="search">
        <input
          value={query}
          onChange={event => setQuery(event.target.value)}
          onKeyDown={event => event.key === "Enter" && !event.nativeEvent.isComposing && search()}
          placeholder="例如：制服、藍色頭髮、school uniform"
        />
        <button onClick={search}>搜尋</button>
      </section>
      <p className="message">{message}</p>
      <div className="layout">
        <section className="results">
          <div className="panel">
            <div className="panel-title">
              <h2>候補 Tag</h2>
              {candidates[0] && <button onClick={() => rememberMapping(candidates[0].name)}>記住首選對應</button>}
            </div>
            <p>滑鼠指向中文名稱可查看一句說明；中文內容為 AI 推測，請自行確認。</p>
            {cards(candidates)}
          </div>
          <div className="panel">
            <div className="panel-title">
              <h2>Related Tags</h2>
              {candidates[0] && (
                <select
                  value={relatedOrder}
                  onChange={event => {
                    setRelatedOrder(event.target.value);
                    void loadRelated(candidates[0].name, event.target.value);
                  }}
                >
                  <option value="cosine">Cosine</option>
                  <option value="frequency">Frequency</option>
                  <option value="jaccard">Jaccard</option>
                </select>
              )}
            </div>
            <p>Danbooru 的統計關聯結果，與 AI 語意推測不同。</p>
            {cards(related)}
          </div>
          <div className="panel">
            <div className="panel-title">
              <h2>相似 Tag</h2>
              {candidates[0] && <button onClick={() => generateSimilar(candidates[0].name)}>生成相似 Tag</button>}
            </div>
            <p>只在你按下生成時呼叫目前選擇的 AI 服務。</p>
            {cards(similar)}
          </div>
        </section>
        <aside className="taglist">
          <h2>
            Tag 清單 <span>{tags.length}</span>
          </h2>
          <div className="tag-items">
            {tags.map((tag, index) => (
              <div key={tag}>
                <code>{tag}</code>
                <button onClick={() => replaceTags(tags.filter((_, i) => i !== index))}>×</button>
              </div>
            ))}
          </div>
          <div className="prompt-options">
            <label>
              <input
                type="checkbox"
                checked={escapeParentheses}
                onChange={event => {
                  setEscapeParentheses(event.target.checked);
                  writePromptOption("escapeParentheses", event.target.checked);
                }}
              />
              跳脫括號 \( \)（ComfyUI / A1111）
            </label>
            <label>
              <input
                type="checkbox"
                checked={promptSpaces}
                onChange={event => {
                  setPromptSpaces(event.target.checked);
                  writePromptOption("promptSpaces", event.target.checked);
                }}
              />
              底線轉空格
            </label>
            <label>
              <input
                type="checkbox"
                checked={groupByCategory}
                onChange={event => {
                  setGroupByCategory(event.target.checked);
                  writePromptOption("groupByCategory", event.target.checked);
                }}
              />
              依分類排序（人數→角色→作品→畫師→一般→meta）
            </label>
            <input
              value={promptPrefix}
              placeholder="前綴，例如 masterpiece, best quality"
              onChange={event => {
                setPromptPrefix(event.target.value);
                writePref("promptPrefix", event.target.value);
              }}
            />
            <input
              value={promptSuffix}
              placeholder="後綴"
              onChange={event => {
                setPromptSuffix(event.target.value);
                writePref("promptSuffix", event.target.value);
              }}
            />
          </div>
          <div className="copies">
            <button onClick={() => copy("danbooru")}>複製 Danbooru</button>
            <button onClick={() => copy("prompt")}>複製 Prompt</button>
            <button onClick={exportTextFile}>匯出 .txt</button>
            <button onClick={() => importInput.current?.click()}>匯入並合併</button>
            <input
              ref={importInput}
              type="file"
              accept=".txt,text/plain"
              hidden
              onChange={event => importTextFile(event.target.files?.[0])}
            />
          </div>
        </aside>
      </div>
      {showSettings && settings && (
        <div className="modal">
          <form onSubmit={saveSettings}>
            <div className="modal-head">
              <h2>設定</h2>
              <button type="button" onClick={() => setShowSettings(false)}>
                ×
              </button>
            </div>
            <label>
              AI 供應商
              <select name="provider" defaultValue={settings.inference_provider}>
                <option value="ollama">本機 Ollama</option>
                <option value="gemini">Gemini</option>
              </select>
            </label>
            <label>
              Ollama 位址
              <input name="ollama_endpoint" defaultValue={settings.ollama_endpoint} />
            </label>
            <label>
              Ollama 模型
              <input name="ollama_model" defaultValue={settings.ollama_model} />
            </label>
            <label>
              Gemini 模型
              <input name="gemini_model" defaultValue={settings.gemini_model} />
            </label>
            <p>Gemini 會把本次文字查詢傳送至 Google；本機 Ollama 不會。系統不會自動切換供應商。</p>
            <button>儲存設定</button>
          </form>
          <form className="credential" onSubmit={saveGeminiKey}>
            <h3>Gemini API Key</h3>
            <p>{settings.gemini_credentials_configured ? "已設定（不會顯示原值）" : "尚未設定"}</p>
            <input name="gemini_key" type="password" placeholder="貼上新的 API Key" required />
            <button>儲存到 Windows Credential Manager</button>
          </form>
        </div>
      )}
    </main>
  );
}
