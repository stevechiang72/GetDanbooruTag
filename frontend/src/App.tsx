import { useEffect, useRef, useState } from "react";
import { request } from "./api";
import { TagListPanel } from "./TagListPanel";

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
  provider: "strata" | "gemini";
  localization_warning?: string | null;
};

type Settings = {
  inference_provider: "strata" | "gemini";
  strata_model: string;
  strata_endpoint: string;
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
  const [negativeTags, setNegativeTags] = useState<string[]>([]);
  const [weights, setWeights] = useState<Record<string, number>>({});
  const [describeText, setDescribeText] = useState("");
  const [mode, setMode] = useState<"search" | "describe">("search");
  const [relatedBase, setRelatedBase] = useState("");
  const [similarBase, setSimilarBase] = useState("");
  const searchSequence = useRef(0);
  const relatedSequence = useRef(0);
  const similarSequence = useRef(0);
  const localizationQueue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    reloadActiveList().catch(() => setMessage("無法讀取 Tag 清單。"));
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

  async function search(override?: string) {
    const submittedQuery = (override ?? query).trim();
    if (!submittedQuery) return;
    const sequence = ++searchSequence.current;
    relatedSequence.current += 1;
    similarSequence.current += 1;
    setMessage("正在搜尋 Danbooru…");
    setSimilar([]);
    setRelated([]);
    setSimilarBase("");
    setRelatedBase("");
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

  async function describeScene() {
    const text = describeText.trim();
    if (!text) return;
    const sequence = ++searchSequence.current;
    relatedSequence.current += 1;
    similarSequence.current += 1;
    setMessage(`使用 ${settings?.inference_provider === "gemini" ? "Gemini" : "本機 Strata"} 從描述生成 Tag…`);
    setSimilar([]);
    setRelated([]);
    setSimilarBase("");
    setRelatedBase("");
    try {
      const data = await request<SearchPayload>("/api/describe", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      if (!data.candidates.length) {
        setMessage("AI 沒有產生可驗證的 Tag；可以換個說法再試。");
        return;
      }
      const done = `已產生 ${data.candidates.length} 個 AI 推測的候補（皆為 Danbooru 上存在的 Tag）。請確認後再加入。`;
      if (data.localization_pending.length) {
        setMessage(`${done} 正在補上中文資料…`);
        void fillMissingChinese(data.localization_pending, setCandidates, () => sequence === searchSequence.current, done);
      } else {
        setMessage(done);
      }
    } catch (error) {
      if (sequence === searchSequence.current) {
        setMessage(error instanceof Error ? error.message : "AI 服務失敗");
      }
    }
  }

  async function generateSimilar(tag: string) {
    const sequence = ++similarSequence.current;
    setSimilarBase(tag);
    setMessage(`使用 ${settings?.inference_provider === "gemini" ? "Gemini" : "本機 Strata"} 推測相似 Tag…`);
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
    setRelatedBase(tag);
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

  async function reloadActiveList() {
    const [positive, negative, weighted] = await Promise.all([
      request<{ tags: string[] }>("/api/tag-list"),
      request<{ tags: string[] }>("/api/tag-list/negative"),
      request<{ weights: Record<string, number> }>("/api/tag-list/weights"),
    ]);
    setTags(positive.tags);
    setNegativeTags(negative.tags);
    setWeights(weighted.weights);
  }

  function addTag(tag: string, section: "positive" | "negative" = "positive") {
    const current = section === "positive" ? tags : negativeTags;
    if (current.includes(tag)) return Promise.resolve();
    return attempt(async () => {
      await request(section === "positive" ? "/api/tag-list" : "/api/tag-list/negative", {
        method: "PUT",
        body: JSON.stringify({ tags: [...current, tag] }),
      });
      await reloadActiveList();
    });
  }

  function saveSettings(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!settings) return Promise.resolve();
    const data = new FormData(event.currentTarget);
    const next = {
      ...settings,
      inference_provider: data.get("provider") as "strata" | "gemini",
      strata_model: String(data.get("strata_model")),
      strata_endpoint: String(data.get("strata_endpoint")),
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
        <div className="candidate-actions">
          {tags.includes(item.name) ? (
            <span className="added">已加入</span>
          ) : (
            <button className="primary" title="加入 Tag 清單（正向）" onClick={() => addTag(item.name)}>
              ＋ 加入
            </button>
          )}
          {negativeTags.includes(item.name) ? (
            <span className="added">已列為負面</span>
          ) : (
            <button className="negative" title="加入負面 Tag（不想出現的內容）" onClick={() => addTag(item.name, "negative")}>
              － 負面
            </button>
          )}
          <button className="ghost" title="列出 Danbooru 上常與它一起出現的 Tag" onClick={() => loadRelated(item.name, relatedOrder)}>
            相關
          </button>
          <button className="ghost" title="請 AI 推測語意相近的 Tag" onClick={() => generateSimilar(item.name)}>
            相似
          </button>
        </div>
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
      <div className="modes" role="tablist" aria-label="找 Tag 的方式">
        <button role="tab" aria-selected={mode === "search"} className={mode === "search" ? "active" : ""} onClick={() => setMode("search")}>
          搜尋 Tag
        </button>
        <button role="tab" aria-selected={mode === "describe"} className={mode === "describe" ? "active" : ""} onClick={() => setMode("describe")}>
          描述場景（AI）
        </button>
      </div>
      <section className="search">
        {mode === "search" ? (
          <>
            <input
              value={query}
              onChange={event => setQuery(event.target.value)}
              onKeyDown={event => event.key === "Enter" && !event.nativeEvent.isComposing && search()}
              placeholder="輸入一個概念：制服、藍色頭髮、school uniform"
            />
            <button className="primary" onClick={() => search()}>
              搜尋
            </button>
          </>
        ) : (
          <>
            <input
              value={describeText}
              maxLength={500}
              onChange={event => setDescribeText(event.target.value)}
              onKeyDown={event => event.key === "Enter" && !event.nativeEvent.isComposing && describeScene()}
              placeholder="用一句話描述畫面，AI 會拆成多個 Tag：教室裡微笑的藍髮女學生"
            />
            <button className="primary" onClick={describeScene}>
              生成 Tag
            </button>
          </>
        )}
      </section>
      {mode === "search" && !candidates.length && (
        <p className="examples">
          試試：
          {["制服", "藍色頭髮", "school uniform"].map(example => (
            <button
              key={example}
              className="chip"
              onClick={() => {
                setQuery(example);
                void search(example);
              }}
            >
              {example}
            </button>
          ))}
        </p>
      )}
      <p className="message">{message}</p>
      <div className="layout">
        <section className="results">
          <div className="panel">
            <div className="panel-title">
              <h2>候補 Tag</h2>
              {candidates[0] && <button onClick={() => rememberMapping(candidates[0].name)}>記住首選對應</button>}
            </div>
            <p>{candidates.length ? "滑鼠指向中文名稱可看說明；中文內容為 AI 推測，請自行確認。" : "搜尋結果會出現在這裡，按「＋ 加入」放進右側的 Tag 清單。"}</p>
            {cards(candidates)}
          </div>
          {relatedBase && (
            <div className="panel">
              <div className="panel-title">
                <h2>
                  相關 Tag <small className="base">與 {relatedBase} 常一起出現</small>
                </h2>
                <select
                  value={relatedOrder}
                  title="排序方式"
                  onChange={event => {
                    setRelatedOrder(event.target.value);
                    void loadRelated(relatedBase, event.target.value);
                  }}
                >
                  <option value="cosine">Cosine</option>
                  <option value="frequency">Frequency</option>
                  <option value="jaccard">Jaccard</option>
                </select>
              </div>
              <p>Danbooru 的統計關聯結果，與 AI 語意推測不同。</p>
              {cards(related)}
            </div>
          )}
          {similarBase && (
            <div className="panel">
              <div className="panel-title">
                <h2>
                  相似 Tag <small className="base">與 {similarBase} 語意相近</small>
                </h2>
              </div>
              <p>由目前選擇的 AI 推測，並已驗證為 Danbooru 上存在的 Tag。</p>
              {cards(similar)}
            </div>
          )}
        </section>
        <TagListPanel
          tags={tags}
          negativeTags={negativeTags}
          weights={weights}
          reload={reloadActiveList}
          setMessage={setMessage}
          attempt={attempt}
        />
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
