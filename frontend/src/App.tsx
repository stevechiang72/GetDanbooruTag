import { useEffect, useRef, useState } from "react";
import { createSerialQueue, isAbort, replaceAbort, request } from "./api";
import { CandidateList } from "./CandidateList";
import { SettingsModal } from "./SettingsModal";
import { TagListPanel } from "./TagListPanel";
import { groupLabel } from "./groups";
import { databaseSummary, isDatabaseBusy } from "./tagDatabase";
import { PROVIDER_NAMES } from "./types";
import type { Candidate, Provider, Settings, TagDatabaseStatus, TagGroup } from "./types";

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
  provider: Provider;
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
  const [mode, setMode] = useState<"search" | "describe" | "browse">("search");
  const [groups, setGroups] = useState<TagGroup[]>([]);
  const [browseGroup, setBrowseGroup] = useState("");
  // 每換一批候補就加一，候補清單以它重新掛載，分類篩選回到「全部」。
  const [resultsVersion, setResultsVersion] = useState(0);
  const [database, setDatabase] = useState<TagDatabaseStatus | null>(null);
  // 本機 Tag 資料庫就緒後搜尋完全離線；相關 Tag 需要 Danbooru 的即時統計，所以不提供。
  const offline = Boolean(database?.ready);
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
  const [enqueueLocalization] = useState(createSerialQueue);

  // 背景下載或翻譯時每 3 秒更新一次狀態，平時每 30 秒（伺服器會自己在資料過舊時開始更新）。
  useEffect(() => {
    let cancelled = false;
    const load = () =>
      request<TagDatabaseStatus>("/api/tag-database")
        .then(status => !cancelled && setDatabase(status))
        .catch(() => undefined);
    void load();
    const timer = window.setInterval(load, isDatabaseBusy(database) ? 3000 : 30000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isDatabaseBusy(database)]);

  useEffect(() => {
    reloadActiveList().catch(() => setMessage("無法讀取 Tag 清單。"));
    request<Settings>("/api/settings").then(setSettings).catch(() => setMessage("無法讀取設定。"));
    request<{ groups: TagGroup[] }>("/api/tag-groups")
      .then(data => setGroups(data.groups))
      .catch(() => setMessage("無法讀取 Tag 分類。"));
  }, []);

  async function attempt(action: () => Promise<void>) {
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "操作失敗");
    }
  }

  const providerName = () => PROVIDER_NAMES[settings?.inference_provider ?? "strata"];

  /** 中文資料另外補上：進度顯示在面板標題旁，不佔用上方的狀態訊息，只有失敗才會提示。 */
  async function fillMissingChinese(
    pending: string[],
    update: React.Dispatch<React.SetStateAction<Candidate[]>>,
    isCurrent: () => boolean,
  ) {
    if (!pending.length) return;
    setLocalizing(count => count + 1);
    try {
      // 一次只送一個（本機模型一次只能推論一件）；輪到時結果已被新的搜尋取代就不送，免得新搜尋排在舊的後面。
      const localizationData = await enqueueLocalization(
        () =>
          request<LocalizationsPayload>("/api/localizations", {
            method: "POST",
            body: JSON.stringify({ tags: pending, refresh: false }),
          }),
        isCurrent,
      );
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
    setBrowseGroup("");
    try {
      const data = await request<SearchPayload>("/api/search", {
        method: "POST",
        body: JSON.stringify({ query: submittedQuery }),
        signal,
      });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      setResultsVersion(version => version + 1);
      if (!data.candidates.length) {
        setMessage("沒有直接結果；可確認 AI 設定後再搜尋。");
        return;
      }
      setMessage(`找到 ${data.candidates.length} 個候補。`);
      if (!offline) void loadRelated(data.candidates[0].name, "cosine");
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
    setBrowseGroup("");
    try {
      const data = await request<SearchPayload>("/api/describe", {
        method: "POST",
        body: JSON.stringify({ text }),
        signal,
      });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      setResultsVersion(version => version + 1);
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

  /** 分類瀏覽：列出某個分類內建的常用 Tag（已向 Danbooru 確認存在），不用先想關鍵字。 */
  async function browse(group: string) {
    const sequence = ++searchSequence.current;
    relatedSequence.current += 1;
    similarSequence.current += 1;
    relatedAbort.current?.abort();
    similarAbort.current?.abort();
    const signal = replaceAbort(searchAbort);
    const label = groupLabel(group, groups);
    setBusy(true);
    setBrowseGroup(group);
    setMessage(`正在讀取「${label}」的常用 Tag…`);
    setSimilar([]);
    setRelated([]);
    setSimilarBase("");
    setRelatedBase("");
    try {
      const data = await request<SearchPayload>(`/api/tag-groups/${encodeURIComponent(group)}/tags`, { signal });
      if (sequence !== searchSequence.current) return;
      setCandidates(data.candidates);
      setResultsVersion(version => version + 1);
      setMessage(
        `「${label}」常用 Tag ${data.candidates.length} 個。${offline ? "也可以用搜尋找更多同類 Tag。" : "按「相關」可以找到更多同類 Tag。"}`,
      );
      void fillMissingChinese(data.localization_pending, setCandidates, () => sequence === searchSequence.current);
    } catch (error) {
      if (sequence === searchSequence.current && !isAbort(error)) {
        setMessage(error instanceof Error ? error.message : "讀取分類失敗");
      }
    } finally {
      if (sequence === searchSequence.current) setBusy(false);
    }
  }

  async function generateSimilar(tag: string) {
    const sequence = ++similarSequence.current;
    const signal = replaceAbort(similarAbort);
    setSimilarBase(tag);
    setMessage(`正在找與 ${tag} 相似的 Tag…`);
    try {
      const data = await request<SearchPayload>("/api/similar-tags", {
        method: "POST",
        body: JSON.stringify({ tag }),
        signal,
      });
      if (sequence !== similarSequence.current) return;
      setSimilar(data.candidates);
      setMessage(
        data.candidates.length
          ? `找到 ${data.candidates.length} 個與 ${tag} 相似的 Tag。`
          : `本機 Tag 資料庫裡沒有與 ${tag} 相似的 Tag。`,
      );
      void fillMissingChinese(data.localization_pending, setSimilar, () => sequence === similarSequence.current);
    } catch (error) {
      if (sequence === similarSequence.current && !isAbort(error)) {
        setMessage(error instanceof Error ? error.message : "找不到相似 Tag");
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

  const cards = (items: Candidate[], onRelated: (tag: string) => void, resetKey: string) => (
    <CandidateList
      key={resetKey}
      items={items}
      canRelate={!offline}
      groups={groups}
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
          {databaseSummary(database) && (
            <p className="database-summary">
              <button type="button" className="link" onClick={() => setShowSettings(true)}>
                {databaseSummary(database)}
              </button>
            </p>
          )}
        </div>
        <button className="settings" onClick={() => setShowSettings(true)}>
          設定
        </button>
      </header>
      <div className="modes" role="tablist" aria-label="找 Tag 的方式">
        {(
          [
            ["search", "搜尋 Tag"],
            ["browse", "分類瀏覽"],
            ["describe", "描述場景（AI）"],
          ] as const
        ).map(([key, label]) => (
          <button
            type="button"
            role="tab"
            key={key}
            id={`mode-${key}`}
            aria-selected={mode === key}
            onClick={() => setMode(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <section className={mode === "browse" ? "browse" : "search"} role="tabpanel" aria-labelledby={`mode-${mode}`}>
        {mode === "browse" ? (
          <div className="browse-groups" role="group" aria-label="選擇分類">
            {groups
              .filter(group => group.browsable)
              .map(group => (
                <button
                  type="button"
                  key={group.key}
                  aria-pressed={browseGroup === group.key}
                  disabled={busy && browseGroup === group.key}
                  onClick={() => browse(group.key)}
                >
                  {group.label}
                </button>
              ))}
          </div>
        ) : mode === "search" ? (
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
      <p className="message" role="status">
        {message}
      </p>
      <div className="layout">
        <section className="results">
          <div className="panel">
            <div className="panel-title">
              <h2>
                {browseGroup ? `常用 Tag · ${groupLabel(browseGroup, groups)}` : "候補 Tag"}{" "}
                {localizing > 0 && <small className="base">補上中文資料中…</small>}
              </h2>
              {candidates[0] && !browseGroup && (
                <button onClick={() => rememberMapping(candidates[0].name)}>記住首選對應</button>
              )}
            </div>
            <p>{candidates.length
                ? "每張卡片左下是它的分類；結果多時可用上方的分類按鈕篩選。滑鼠指向中文名稱可看說明。"
                : mode === "browse"
                  ? "選一個分類，直接從常用 Tag 裡挑，按「＋ 加入」放進右側的 Tag 清單。"
                  : "搜尋結果會出現在這裡，按「＋ 加入」放進右側的 Tag 清單。"}</p>
            {cards(candidates, tag => loadRelated(tag, relatedOrder), `results-${resultsVersion}`)}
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
              <p>Danbooru 的統計關聯：常一起出現，不一定是同類。</p>
              {cards(related, tag => loadRelated(tag, relatedOrder), `related-${relatedBase}-${relatedOrder}`)}
            </div>
          )}
          {similarBase && (
            <div className="panel">
              <div className="panel-title">
                <h2>
                  相似 Tag <small className="base">與 {similarBase} 同類</small>
                </h2>
              </div>
              <p>
                由本機 Tag 資料庫依 Danbooru 的 Tag 群組頁、上下層關係與名稱比對找出，不使用 AI；每個候補後面註明依據。
              </p>
              {cards(similar, tag => loadRelated(tag, relatedOrder), `similar-${similarBase}`)}
            </div>
          )}
        </section>
        <TagListPanel
          groups={groups}
          tags={tags}
          negativeTags={negativeTags}
          weights={weights}
          onWeights={setWeights}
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
          database={database}
          onDatabase={setDatabase}
          setMessage={setMessage}
        />
      )}
    </main>
  );
}
