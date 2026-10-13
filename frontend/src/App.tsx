import { useEffect, useRef, useState } from "react";
import { isAbort, replaceAbort, request } from "./api";
import { CandidateList } from "./CandidateList";
import { SettingsModal } from "./SettingsModal";
import { TagListPanel } from "./TagListPanel";
import type { Candidate, Settings } from "./types";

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

type ActiveList = {
  tags: string[];
  negative_tags: string[];
  weights: Record<string, number>;
};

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
  const [busy, setBusy] = useState(false);
  const [localizing, setLocalizing] = useState(0);
  const searchSequence = useRef(0);
  const relatedSequence = useRef(0);
  const similarSequence = useRef(0);
  const searchAbort = useRef<AbortController | null>(null);
  const relatedAbort = useRef<AbortController | null>(null);
  const similarAbort = useRef<AbortController | null>(null);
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

  const providerName = () => (settings?.inference_provider === "gemini" ? "Gemini" : "本機 Strata");

  /** 中文資料另外補上：進度顯示在面板標題旁，不佔用上方的狀態訊息，只有失敗才會提示。 */
  async function fillMissingChinese(
    pending: string[],
    update: React.Dispatch<React.SetStateAction<Candidate[]>>,
    isCurrent: () => boolean,
  ) {
    if (!pending.length) return;
    setLocalizing(count => count + 1);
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
      if (!localizationData || !isCurrent()) return;
      update(current => mergeLocalizations(current, localizationData.localizations));
      if (localizationData.localization_warning) {
        setMessage(`${localizationData.localization_warning}；英文 Tag 仍可正常使用。`);
      }
    } catch {
      if (isCurrent()) setMessage("中文資料暫時無法產生；英文 Tag 仍可正常使用。");
    } finally {
      setLocalizing(count => count - 1);
    }
  }

  async function search(override?: string) {
    const submittedQuery = (override ?? query).trim();
    if (!submittedQuery) return;
    const sequence = ++searchSequence.current;
    relatedSequence.current += 1;
    similarSequence.current += 1;
    relatedAbort.current?.abort();
    similarAbort.current?.abort();
    const signal = replaceAbort(searchAbort);
    setBusy(true);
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
        signal,
      });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      if (!data.candidates.length) {
        setMessage("沒有直接結果；可確認 AI 設定後再搜尋。");
        return;
      }
      setMessage(`找到 ${data.candidates.length} 個候補。`);
      void loadRelated(data.candidates[0].name, "cosine");
      void fillMissingChinese(data.localization_pending, setCandidates, () => sequence === searchSequence.current);
    } catch (error) {
      if (sequence === searchSequence.current && !isAbort(error)) {
        setMessage(error instanceof Error ? error.message : "搜尋失敗");
      }
    } finally {
      if (sequence === searchSequence.current) setBusy(false);
    }
  }

  async function describeScene() {
    const text = describeText.trim();
    if (!text) return;
    const sequence = ++searchSequence.current;
    relatedSequence.current += 1;
    similarSequence.current += 1;
    relatedAbort.current?.abort();
    similarAbort.current?.abort();
    const signal = replaceAbort(searchAbort);
    setBusy(true);
    setMessage(`使用 ${providerName()} 從描述生成 Tag…`);
    setSimilar([]);
    setRelated([]);
    setSimilarBase("");
    setRelatedBase("");
    try {
      const data = await request<SearchPayload>("/api/describe", {
        method: "POST",
        body: JSON.stringify({ text }),
        signal,
      });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      if (!data.candidates.length) {
        setMessage("AI 沒有產生可驗證的 Tag；可以換個說法再試。");
        return;
      }
      setMessage(`已產生 ${data.candidates.length} 個 AI 推測的候補（皆為 Danbooru 上存在的 Tag）。請確認後再加入。`);
      void fillMissingChinese(data.localization_pending, setCandidates, () => sequence === searchSequence.current);
    } catch (error) {
      if (sequence === searchSequence.current && !isAbort(error)) {
        setMessage(error instanceof Error ? error.message : "AI 服務失敗");
      }
    } finally {
      if (sequence === searchSequence.current) setBusy(false);
    }
  }

  async function generateSimilar(tag: string) {
    const sequence = ++similarSequence.current;
    const signal = replaceAbort(similarAbort);
    setSimilarBase(tag);
    setMessage(`使用 ${providerName()} 推測相似 Tag…`);
    try {
      const data = await request<SearchPayload>("/api/similar-tags", {
        method: "POST",
        body: JSON.stringify({ tag }),
        signal,
      });
      if (sequence !== similarSequence.current) return;
      setSimilar(data.candidates);
      setMessage("已產生 AI 推測結果。請確認後再加入。");
      void fillMissingChinese(data.localization_pending, setSimilar, () => sequence === similarSequence.current);
    } catch (error) {
      if (sequence === similarSequence.current && !isAbort(error)) {
        setMessage(error instanceof Error ? error.message : "AI 服務失敗");
      }
    }
  }

  async function loadRelated(tag: string, order = "cosine") {
    const sequence = ++relatedSequence.current;
    const signal = replaceAbort(relatedAbort);
    setRelatedBase(tag);
    try {
      const data = await request<SearchPayload>("/api/related-tags", {
        method: "POST",
        body: JSON.stringify({ tag, order }),
        signal,
      });
      if (sequence !== relatedSequence.current) return;
      setRelated(data.candidates);
      void fillMissingChinese(data.localization_pending, setRelated, () => sequence === relatedSequence.current);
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
    if ((section === "positive" ? tags : negativeTags).includes(tag)) return Promise.resolve();
    return attempt(async () => {
      // 由伺服器一次完成「加入並去重」，連續點擊或多個分頁也不會互相覆蓋。
      const state = await request<ActiveList>("/api/tag-list/items", {
        method: "POST",
        body: JSON.stringify({ tag, section }),
      });
      setTags(state.tags);
      setNegativeTags(state.negative_tags);
      setWeights(state.weights);
    });
  }

  const cards = (items: Candidate[], onRelated: (tag: string) => void) => (
    <CandidateList
      items={items}
      tags={tags}
      negativeTags={negativeTags}
      onAdd={addTag}
      onRelated={onRelated}
      onSimilar={generateSimilar}
    />
  );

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
            <button className="primary" disabled={busy} onClick={() => search()}>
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
            <button className="primary" disabled={busy} onClick={describeScene}>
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
              <h2>
                候補 Tag {localizing > 0 && <small className="base">補上中文資料中…</small>}
              </h2>
              {candidates[0] && <button onClick={() => rememberMapping(candidates[0].name)}>記住首選對應</button>}
            </div>
            <p>{candidates.length ? "滑鼠指向中文名稱可看說明；中文內容為 AI 推測，請自行確認。" : "搜尋結果會出現在這裡，按「＋ 加入」放進右側的 Tag 清單。"}</p>
            {cards(candidates, tag => loadRelated(tag, relatedOrder))}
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
              {cards(related, tag => loadRelated(tag, relatedOrder))}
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
              {cards(similar, tag => loadRelated(tag, relatedOrder))}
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
        <SettingsModal
          settings={settings}
          onClose={() => setShowSettings(false)}
          onSettings={setSettings}
          onRestored={reloadActiveList}
          setMessage={setMessage}
        />
      )}
    </main>
  );
}
