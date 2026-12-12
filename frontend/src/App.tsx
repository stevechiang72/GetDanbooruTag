import { useEffect, useMemo, useRef, useState } from "react";
import { createSerialQueue, isAbort, readPref, replaceAbort, request, writePref } from "./api";
import { BrowserNav, type Place } from "./BrowserNav";
import { INDEX_FROM_SECTIONS, canCollapse, previewTags } from "./sectionPreview";
import { SettingsModal } from "./SettingsModal";
import { ChipGrid } from "./TagChip";
import { TagListPanel } from "./TagListPanel";
import { TrayResizer } from "./TrayResizer";
import { TagExamples } from "./TagExamples";
import { TRAY_WIDTH_PREF, clampTrayWidth, parseTrayWidth } from "./trayWidth";
import { filterByGroup, groupCounts, groupHue, groupLabel, groupTags } from "./groups";
import { changed, emptyHistory, record, redo, undo, type History } from "./history";
import { stepActive } from "./keyNav";
import { mergeTrigger } from "./trigger";
import { moveBefore } from "./listOrder";
import { databaseSummary, isDatabaseBusy } from "./tagDatabase";
import { PROVIDER_NAMES } from "./types";
import type {
  ActiveList,
  Candidate,
  ChipSection,
  MyTags,
  Provider,
  Section,
  Settings,
  Shelf,
  TagDatabaseStatus,
  TagGroup,
  TriggerResult,
} from "./types";

type SearchPayload = {
  candidates: Candidate[];
  localization_pending: string[];
};

type PagePayload = { id: string; label: string; sections: ChipSection[]; localization_pending: string[] };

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

/** 中間顯示搜尋類結果時的內容；null 表示顯示左側選到的分類。 */
type Results = { kind: "suggest" | "search" | "describe"; query: string; items: Candidate[] };

/** 最下方「接著可以選」：剛選的 Tag 的相似 Tag（本機）或常一起出現的 Tag（Danbooru，連線時）。 */
type NextPicks = { base: string; kind: "similar" | "related"; items: Candidate[]; loading: boolean };

const LOCALIZATION_CHUNK = 20;
const SUGGEST_DELAY = 180;

function mergeLocalizations<T extends Candidate>(items: T[], localized: LocalizationsPayload["localizations"]): T[] {
  if (!localized.length) return items;
  const byName = new Map(localized.map(item => [item.name, item]));
  return items.map(item => {
    const translation = byName.get(item.name);
    return translation ? { ...item, ...translation } : item;
  });
}

function chunks<T>(items: T[], size: number): T[][] {
  const result: T[][] = [];
  for (let start = 0; start < items.length; start += size) result.push(items.slice(start, start + size));
  return result;
}

export function App() {
  const [groups, setGroups] = useState<TagGroup[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [database, setDatabase] = useState<TagDatabaseStatus | null>(null);
  const [shelves, setShelves] = useState<Shelf[]>([]);
  const [shelvesReady, setShelvesReady] = useState(false);
  const [list, setList] = useState<ActiveList>({ tags: [], negative_tags: [], weights: {}, trigger: "", trigger_links: {} });
  // 最新的清單（含還沒重新繪製的變更）：連點時每一步都從上一步的結果算起，復原紀錄也從這裡取「改之前」。
  const listRef = useRef<ActiveList>(list);
  // 復原／重做（Ctrl+Z、Ctrl+Y）：只記作用中清單；換清單或從伺服器重新讀取時清空。
  const [history, setHistory] = useState<History>(emptyHistory);
  const historyRef = useRef<History>(emptyHistory);
  const [mode, setMode] = useState<Section>(() => (readPref("pickMode") === "negative" ? "negative" : "positive"));
  // 右側欄寬度（拖曳左邊緣調整，存在這個瀏覽器）；null 是版面預設寬度。
  const [restored, setRestored] = useState(0);
  // 滑鼠停在 Tag 上顯示範例縮圖（ADR 0022）；存在這個瀏覽器，預設開啟，離線版沒有。
  const [showExamples, setShowExamples] = useState(() => readPref("tagExamples") !== "off");
  const [trayWidth, setTrayWidth] = useState<number | null>(() => parseTrayWidth(readPref(TRAY_WIDTH_PREF)));
  const [place, setPlace] = useState<Place | null>(null);
  const [content, setContent] = useState<ChipSection[]>([]);
  const [loadingPlace, setLoadingPlace] = useState(false);
  const [query, setQuery] = useState("");
  const [queryMode, setQueryMode] = useState<"search" | "describe">("search");
  const [results, setResults] = useState<Results | null>(null);
  // 在搜尋框用 ↑↓ 選到的結果（以名稱記住）；Enter 加入它，沒有選到時 Enter 做完整搜尋。
  const [activeResult, setActiveResult] = useState<string | null>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const [resultFilter, setResultFilter] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [suggestOff, setSuggestOff] = useState(false);
  const [next, setNext] = useState<NextPicks | null>(null);
  const [info, setInfo] = useState<Record<string, Candidate>>({});
  const [message, setMessage] = useState("");
  // 顯示在訊息列、旁邊附「復原」按鈕的訊息（清空之後）；清單再改過就不再顯示按鈕。
  const [undoMessage, setUndoMessage] = useState("");
  const [showSettings, setShowSettings] = useState(false);
  /** 分類頁裡已經按過「顯示全部」的段落（頁面 id 與段落），點選 Tag 或換頁回來都維持展開。 */
  const [expandedSections, setExpandedSections] = useState<ReadonlySet<string>>(() => new Set());
  // 最近用過與收藏（ADR 0016）；editingFavorites 是「我的收藏」頁的整理模式（點一下取消或加回收藏）。
  const [myTags, setMyTags] = useState<MyTags>({ recent: [], favorites: [], recent_limit: 0 });
  const [editingFavorites, setEditingFavorites] = useState(false);
  const [localizing, setLocalizing] = useState(0);
  const placeSequence = useRef(0);
  const resultSequence = useRef(0);
  const nextSequence = useRef(0);
  const listSequence = useRef(0);
  const suggestTimer = useRef<number | undefined>(undefined);
  const placeAbort = useRef<AbortController | null>(null);
  const resultAbort = useRef<AbortController | null>(null);
  const nextAbort = useRef<AbortController | null>(null);
  const [enqueueLocalization] = useState(createSerialQueue);
  const [enqueueList] = useState(createSerialQueue);
  const [enqueueFavorite] = useState(createSerialQueue);
  const favoriteSequence = useRef(0);
  // 本機 Tag 資料庫就緒後完全離線；「常一起出現」是 Danbooru 的即時統計，離線時不提供。
  const offline = Boolean(database?.ready);
  // 離線版（ADR 0015）：沒有 AI，資料庫固定。
  const standalone = database?.standalone === true;

  // 背景下載或翻譯時每 3 秒更新一次狀態，平時每 30 秒。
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

  // 資料庫就緒（或更新完成）後重新讀取書架，Tag 群組頁才會出現；即時建議也重新開放。
  useEffect(() => {
    request<{ ready: boolean; shelves: Shelf[] }>("/api/tag-browser")
      .then(data => {
        setShelves(data.shelves);
        setShelvesReady(data.ready);
      })
      .catch(() => setMessage("無法讀取 Tag 分類。"));
    setSuggestOff(false);
  }, [database?.ready, database?.similar_ready, database?.last_synced_at]);

  useEffect(() => {
    reloadActiveList().catch(() => setMessage("無法讀取 Tag 清單。"));
    request<MyTags>("/api/my-tags").then(setMyTags).catch(() => setMessage("無法讀取最近用過與收藏。"));
    request<Settings>("/api/settings").then(setSettings).catch(() => setMessage("無法讀取設定。"));
    request<{ groups: TagGroup[] }>("/api/tag-groups")
      .then(data => setGroups(data.groups))
      .catch(() => setMessage("無法讀取 Tag 分類。"));
  }, []);

  // 一開始就打開「常用 Tag 總覽」：不用輸入任何字就能開始點選。
  useEffect(() => {
    if (groups.length && place === null) void openPlace({ kind: "home" });
  }, [groups]);

  // 邊打字邊列出本機資料庫的結果（不連 Danbooru、不用 AI）；按 Enter 才做完整搜尋。
  useEffect(() => {
    const text = query.trim();
    if (queryMode !== "search" || !text) {
      if (!text) {
        resultSequence.current += 1;
        resultAbort.current?.abort();
        setResults(null);
        setSearching(false);
      }
      return;
    }
    if (suggestOff) return;
    suggestTimer.current = window.setTimeout(() => void suggest(text), SUGGEST_DELAY);
    return () => window.clearTimeout(suggestTimer.current);
  }, [query, queryMode, suggestOff]);

  async function attempt(action: () => Promise<void>) {
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "操作失敗");
    }
  }

  function remember(items: Candidate[]) {
    if (!items.length) return;
    setInfo(current => {
      const updated = { ...current };
      for (const item of items) updated[item.name] = { ...updated[item.name], ...item };
      return updated;
    });
  }

  /** 沒有中文的 Tag 另外補上（每次最多 20 個，依序排隊）；isCurrent 為 false 時就不送也不套用。 */
  async function fillMissingChinese(
    pending: string[],
    isCurrent: () => boolean,
    apply: (localized: LocalizationsPayload["localizations"]) => void,
  ) {
    if (database?.standalone) return;
    for (const batch of chunks([...new Set(pending)], LOCALIZATION_CHUNK)) {
      setLocalizing(count => count + 1);
      try {
        const data = await enqueueLocalization(
          () =>
            request<LocalizationsPayload>("/api/localizations", {
              method: "POST",
              body: JSON.stringify({ tags: batch, refresh: false }),
            }),
          isCurrent,
        );
        if (!data || !isCurrent()) return;
        apply(data.localizations);
        setInfo(current => {
          const updated = { ...current };
          for (const item of data.localizations) updated[item.name] = { ...updated[item.name], ...item } as Candidate;
          return updated;
        });
        if (data.localization_warning) {
          setMessage(`${data.localization_warning}；英文 Tag 仍可正常使用。`);
          return;
        }
      } catch {
        if (isCurrent()) setMessage("中文資料暫時無法產生；英文 Tag 仍可正常使用。");
        return;
      } finally {
        setLocalizing(count => count - 1);
      }
    }
  }

  async function openPlace(target: Place) {
    const sequence = ++placeSequence.current;
    const signal = replaceAbort(placeAbort);
    setPlace(target);
    setResults(null);
    setQuery("");
    setLoadingPlace(true);
    setContent([]);
    setEditingFavorites(false);
    const isCurrent = () => sequence === placeSequence.current;
    try {
      let sections: ChipSection[];
      let pending: string[];
      if (target.kind === "recent" || target.kind === "favorites") {
        // 打開時的內容就固定下來：之後點選或收藏不會讓這一頁的 Tag 換位置，重新打開才更新。
        const data = await request<SearchPayload>(`/api/my-tags/${target.kind}/tags`, { signal });
        const byName = new Map(data.candidates.map(item => [item.name, item]));
        sections =
          target.kind === "recent"
            ? data.candidates.length
              ? [{ title: "", candidates: data.candidates }]
              : []
            : groupTags(
                data.candidates.map(item => item.name),
                tag => byName.get(tag)?.group,
                groups,
              ).map(({ key, tags }) => ({
                title: groupLabel(key ?? undefined, groups),
                candidates: tags.map(tag => byName.get(tag)!),
              }));
        pending = data.localization_pending;
      } else if (target.kind === "page") {
        const data = await request<PagePayload>(`/api/tag-browser/pages/${encodeURIComponent(target.id)}`, { signal });
        sections = data.sections;
        pending = data.localization_pending;
      } else {
        const keys =
          target.kind === "curated" ? [target.group] : groups.filter(group => group.browsable).map(group => group.key);
        const loaded = await Promise.all(
          keys.map(key =>
            request<SearchPayload>(`/api/tag-groups/${encodeURIComponent(key)}/tags`, { signal }).then(data => ({
              key,
              data,
            })),
          ),
        );
        sections = loaded.map(({ key, data }) => ({
          title: target.kind === "curated" ? "" : groupLabel(key, groups),
          candidates: data.candidates,
        }));
        pending = loaded.flatMap(({ data }) => data.localization_pending);
      }
      if (!isCurrent()) return;
      setContent(sections);
      remember(sections.flatMap(section => section.candidates));
      void fillMissingChinese(pending, isCurrent, localized =>
        setContent(current =>
          current.map(section => ({ ...section, candidates: mergeLocalizations(section.candidates, localized) })),
        ),
      );
    } catch (error) {
      if (isCurrent() && !isAbort(error)) setMessage(error instanceof Error ? error.message : "讀取分類失敗");
    } finally {
      if (isCurrent()) setLoadingPlace(false);
    }
  }

  /** 新的一次結果請求取代前一次（包括還在跑的完整搜尋），所以「搜尋中」一併結束。 */
  function startResults(): { sequence: number; signal: AbortSignal; isCurrent: () => boolean } {
    const sequence = ++resultSequence.current;
    const signal = replaceAbort(resultAbort);
    setSearching(false);
    return { sequence, signal, isCurrent: () => sequence === resultSequence.current };
  }

  function showResults(kind: Results["kind"], text: string, data: SearchPayload, isCurrent: () => boolean) {
    setResults({ kind, query: text, items: data.candidates });
    setResultFilter(null);
    remember(data.candidates);
    void fillMissingChinese(data.localization_pending, isCurrent, localized =>
      setResults(current => (current ? { ...current, items: mergeLocalizations(current.items, localized) } : current)),
    );
  }

  async function suggest(text: string) {
    const { signal, isCurrent } = startResults();
    try {
      const data = await request<{ available: boolean; candidates: Candidate[] }>(
        `/api/suggest?${new URLSearchParams({ q: text })}`,
        { signal },
      );
      if (!isCurrent()) return;
      if (!data.available) {
        // 資料庫還沒就緒：不邊打邊查，按 Enter 才搜尋（會連 Danbooru）。
        setSuggestOff(true);
        return;
      }
      setResults({ kind: "suggest", query: text, items: data.candidates });
      setResultFilter(null);
      remember(data.candidates);
    } catch (error) {
      if (isCurrent() && !isAbort(error)) setSuggestOff(true);
    }
  }

  async function search() {
    const text = query.trim();
    if (!text) return;
    // 打完字立刻按 Enter 時，還沒送出的即時建議不能蓋掉完整搜尋。
    window.clearTimeout(suggestTimer.current);
    if (queryMode === "describe") return describeScene(text);
    const { signal, isCurrent } = startResults();
    setSearching(true);
    try {
      const data = await request<SearchPayload>("/api/search", {
        method: "POST",
        body: JSON.stringify({ query: text }),
        signal,
      });
      if (!isCurrent()) return;
      showResults("search", text, data, isCurrent);
      if (!data.candidates.length) {
        setMessage(
          standalone
            ? `找不到「${text}」；可以換個說法，或從左側分類找。`
            : `找不到「${text}」；可以換個說法，或確認 AI 設定後再搜尋。`,
        );
      }
    } catch (error) {
      if (isCurrent() && !isAbort(error)) setMessage(error instanceof Error ? error.message : "搜尋失敗");
    } finally {
      if (isCurrent()) setSearching(false);
    }
  }

  async function describeScene(text: string) {
    const { signal, isCurrent } = startResults();
    setSearching(true);
    setMessage(`使用 ${PROVIDER_NAMES[settings?.inference_provider ?? "strata"]} 從描述產生 Tag…`);
    try {
      const data = await request<SearchPayload>("/api/describe", {
        method: "POST",
        body: JSON.stringify({ text }),
        signal,
      });
      if (!isCurrent()) return;
      showResults("describe", text, data, isCurrent);
      setMessage(
        data.candidates.length
          ? `AI 產生了 ${data.candidates.length} 個 Tag（都是 Danbooru 上存在的 Tag），點選需要的就好。`
          : "AI 沒有產生可確認的 Tag；可以換個說法再試。",
      );
    } catch (error) {
      if (isCurrent() && !isAbort(error)) setMessage(error instanceof Error ? error.message : "AI 服務失敗");
    } finally {
      if (isCurrent()) setSearching(false);
    }
  }

  function clearQuery() {
    setQuery("");
    resultSequence.current += 1;
    resultAbort.current?.abort();
    setResults(null);
    setSearching(false);
  }

  /** 選了 Tag 後自動打開時只顯示已有的中文，不為它呼叫 AI；使用者自己按「≈」或切換種類時才補中文。 */
  async function showNext(tag: string, kind?: NextPicks["kind"], fillChinese = true) {
    const chosen = kind ?? (database?.similar_ready ? "similar" : offline ? null : "related");
    if (!chosen) return;
    const sequence = ++nextSequence.current;
    const signal = replaceAbort(nextAbort);
    const isCurrent = () => sequence === nextSequence.current;
    setNext({ base: tag, kind: chosen, items: [], loading: true });
    try {
      const data = await request<SearchPayload>(chosen === "similar" ? "/api/similar-tags" : "/api/related-tags", {
        method: "POST",
        body: JSON.stringify({ tag }),
        signal,
      });
      if (!isCurrent()) return;
      setNext({ base: tag, kind: chosen, items: data.candidates, loading: false });
      remember(data.candidates);
      if (!fillChinese) return;
      void fillMissingChinese(data.localization_pending, isCurrent, localized =>
        setNext(current => (current ? { ...current, items: mergeLocalizations(current.items, localized) } : current)),
      );
    } catch (error) {
      if (!isCurrent() || isAbort(error)) return;
      setNext(null);
      setMessage(error instanceof Error ? error.message : "找不到接著可以選的 Tag");
    }
  }

  /** 換上新的清單：ref 立刻更新，畫面跟著重新繪製。 */
  function showList(next: ActiveList) {
    listRef.current = next;
    setList(next);
  }

  function setHistoryState(next: History) {
    historyRef.current = next;
    setHistory(next);
  }

  /** 記下一步（before 是改之前的清單）；key 相同的連續操作在短時間內併成一步。 */
  function recordStep(before: ActiveList, label: string, key?: string) {
    if (!changed(before, listRef.current)) return;
    setHistoryState(record(historyRef.current, before, label, Date.now(), key));
    setUndoMessage("");
  }

  /**
   * 從伺服器重新讀取作用中清單。label 有值時（匯入）把讀取前的清單記成可復原的一步；
   * 沒有時（換清單、還原備份、出錯）清空復原紀錄，因為那些紀錄屬於另一份清單或已不可信。
   */
  async function reloadActiveList(label?: string) {
    const before = listRef.current;
    const state = await request<ActiveList>("/api/tag-list/state");
    listSequence.current += 1;
    showList(state);
    if (label) recordStep(before, label);
    else {
      setHistoryState(emptyHistory);
      setUndoMessage("");
    }
  }

  /** 畫面已先改好後送出清單變更：依序送出，只採用最後一個請求的結果；失敗就改回伺服器上的清單。 */
  function sendList(call: () => Promise<ActiveList>) {
    const sequence = ++listSequence.current;
    void attempt(async () => {
      try {
        const state = await enqueueList(call);
        if (state && sequence === listSequence.current) showList(state);
      } catch (error) {
        await reloadActiveList().catch(() => undefined);
        throw error;
      }
    });
  }

  /**
   * 一次換掉整份清單（清空、復原、重做、改權重）：畫面先變，請求和其他清單變更一樣依序送出。
   * 給 rebase 時（改權重、清空），送出那一刻才依當時最新的清單算出內容，
   * 所以排在前面、還沒回來的變更（例如觸發詞連動選起的 Tag）不會被這次蓋掉。
   */
  function replaceList(next: ActiveList, rebase?: (current: ActiveList) => ActiveList) {
    showList(next);
    sendList(() => {
      const body = rebase ? rebase(listRef.current) : next;
      return request<ActiveList>("/api/tag-list/state", { method: "PUT", body: JSON.stringify(body) });
    });
  }

  const nameOf = (tag: string) => info[tag]?.chinese_name?.trim() || tag;

  /** 調整已選 Tag 的順序（同一區內）：移到 before 前面，null 是移到最後。 */
  function moveTag(tag: string, before: string | null) {
    const previous = listRef.current;
    showList({
      ...previous,
      tags: moveBefore(previous.tags, tag, before),
      negative_tags: moveBefore(previous.negative_tags, tag, before),
    });
    recordStep(previous, `調整「${nameOf(tag)}」的順序`);
    sendList(() =>
      request<ActiveList>("/api/tag-list/items/move", { method: "POST", body: JSON.stringify({ tag, before }) }),
    );
  }

  /** 設定一個 Tag 的權重（null 或 1 是還原）；連按＋／－會併成一步復原。 */
  function setWeight(tag: string, weight: number | null) {
    const previous = listRef.current;
    const withWeight = (current: ActiveList) => {
      const weights = { ...current.weights };
      if (weight === null || weight === 1) delete weights[tag];
      else weights[tag] = weight;
      return { ...current, weights };
    };
    replaceList(withWeight(previous), withWeight);
    recordStep(previous, `調整「${nameOf(tag)}」的權重`, `weight:${tag}`);
  }

  function clearList() {
    const previous = listRef.current;
    const count = previous.tags.length + previous.negative_tags.length;
    if (!count) return;
    const text = `已清空 ${count} 個 Tag，可以重新開始選了。`;
    setNext(null);
    // 觸發詞和前綴一樣屬於這份清單的設定，清空 Tag 時留著。
    const cleared = (current: ActiveList) => ({ ...current, tags: [], negative_tags: [], weights: {} });
    replaceList(cleared(previous), cleared);
    recordStep(previous, `清空 ${count} 個 Tag`);
    setMessage(text);
    setUndoMessage(text);
  }

  /**
   * 存 LoRA 觸發詞（ADR 0018）：文字先顯示，伺服器再把裡面是 Tag 的詞連動選起來或取消。
   * 和其他清單變更排同一個佇列，也記成可以復原的一步（連續修改併成一步）。
   */
  function setTrigger(text: string) {
    const previous = listRef.current;
    const clean = text.trim();
    if (clean === previous.trigger) return;
    showList({ ...previous, trigger: clean });
    recordStep(previous, "修改觸發詞", "trigger");
    const sequence = ++listSequence.current;
    void attempt(async () => {
      let result: TriggerResult | undefined;
      try {
        result = await enqueueList(async () => {
          const response = await request<TriggerResult>("/api/tag-list/trigger", {
            method: "PUT",
            body: JSON.stringify({ text: clean }),
          });
          const { unmatched: _unmatched, linking_failed: _failed, ...saved } = response;
          // 在佇列裡就更新，排在後面的變更（改權重、清空）送出時才看得到連動選起的 Tag。
          // 等回應時又改了別的，就只把觸發詞造成的變化併進去。
          showList(
            sequence === listSequence.current ? saved : mergeTrigger(listRef.current, previous.trigger_links, saved),
          );
          return response;
        });
      } catch (error) {
        await reloadActiveList().catch(() => undefined);
        throw error;
      }
      if (!result) return;
      const { unmatched, linking_failed, ...state } = result;
      if (linking_failed) {
        setMessage("觸發詞已儲存，但現在查不到 Tag 資料庫，這次沒有連動選取；之後再改一次觸發詞就會重新比對。");
        return;
      }
      const added = state.tags.filter(tag => !previous.tags.includes(tag));
      const removed = previous.tags.filter(tag => !state.tags.includes(tag));
      const parts = [
        added.length ? `自動選起 ${added.map(nameOf).join("、")}` : "",
        removed.length ? `取消 ${removed.map(nameOf).join("、")}` : "",
      ].filter(Boolean);
      const verbatim = unmatched.length ? `「${unmatched.join("、")}」不是資料庫裡的 Tag，會照原樣輸出。` : "";
      const text = `觸發詞已更新${parts.length ? "：" + parts.join("；") : ""}。${verbatim}`;
      setMessage(text);
      if (added.length || removed.length) setUndoMessage(text);
    });
  }

  function undoStep() {
    const step = undo(historyRef.current, listRef.current, Date.now());
    if (!step) return;
    setHistoryState(step.history);
    setUndoMessage("");
    replaceList(step.list);
    setMessage(`已復原：${step.label}。按 Ctrl+Y 可以重做。`);
  }

  function redoStep() {
    const step = redo(historyRef.current, listRef.current, Date.now());
    if (!step) return;
    setHistoryState(step.history);
    setUndoMessage("");
    replaceList(step.list);
    setMessage(`已重做：${step.label}。`);
  }

  // 換了一組結果（新的查詢、種類或分類篩選）就從頭選；只是補上中文時不動。
  useEffect(() => setActiveResult(null), [results?.kind, results?.query, resultFilter]);

  // 選到的 Tag 捲到看得見的地方。
  useEffect(() => {
    if (!activeResult) return;
    const index = visibleResults.findIndex(item => item.name === activeResult);
    if (index >= 0) document.getElementById(`search-results-${index}`)?.scrollIntoView({ block: "nearest" });
  }, [activeResult]);

  /** 搜尋框的鍵盤操作：↑↓ 在結果中選、Enter 加入（Shift+Enter 加入負面）、Esc 先取消選取再清空。 */
  function onSearchKey(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return; // 中文輸入法選字時的 Enter、方向鍵留給輸入法
    const names = results ? visibleResults.map(item => item.name) : [];
    if ((event.key === "ArrowDown" || event.key === "ArrowUp") && names.length) {
      event.preventDefault();
      setActiveResult(current => stepActive(names, current, event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter" && activeResult && names.includes(activeResult)) {
      event.preventDefault();
      const item = visibleResults.find(candidate => candidate.name === activeResult)!;
      toggle(item, event.shiftKey ? "negative" : undefined);
      // 選起整段文字：直接打字就是下一次搜尋，想再從這組結果挑就繼續按 ↑↓。
      event.currentTarget.select();
    } else if (event.key === "Escape") {
      if (activeResult) {
        event.preventDefault();
        setActiveResult(null);
      } else clearQuery();
    }
  }

  // 「/」：不在打字時，隨時跳到搜尋框。Ctrl+Z 復原、Ctrl+Y 或 Ctrl+Shift+Z 重做。
  // 正在輸入文字時兩者都留給輸入框；設定視窗開著時不動清單。
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (showSettings) return;
      // 只讓給真的在打字的欄位；點過的核取方塊、單選鈕、下拉選單沒有自己的復原，Ctrl+Z 照樣復原清單。
      const target = event.target as HTMLElement | null;
      const typing =
        target instanceof HTMLTextAreaElement ||
        target?.isContentEditable ||
        (target instanceof HTMLInputElement && !["checkbox", "radio", "file", "button", "submit", "range", "color"].includes(target.type));
      // 權重欄沒有打到一半的內容時（data-list-shortcuts）把 Ctrl+Z／Ctrl+Y 讓給清單（WeightControl.tsx）。
      const listShortcuts = target?.dataset.listShortcuts !== undefined && (event.ctrlKey || event.metaKey);
      if (typing && !listShortcuts) return;
      if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        searchInput.current?.focus();
        searchInput.current?.select();
        return;
      }
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) {
        event.preventDefault();
        undoStep();
      } else if (key === "y" || (key === "z" && event.shiftKey)) {
        event.preventDefault();
        redoStep();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const stateOf = (tag: string): Section | null =>
    list.tags.includes(tag) ? "positive" : list.negative_tags.includes(tag) ? "negative" : null;

  /** 加入或移除一個 Tag：畫面先變，請求依序送出（伺服器一次完成，連點也不會互相覆蓋）。 */
  function changeList(tag: string, action: "remove" | Section) {
    const previous = listRef.current;
    const tags = previous.tags.filter(item => item !== tag);
    const negative = previous.negative_tags.filter(item => item !== tag);
    const weights = { ...previous.weights };
    if (action === "remove") delete weights[tag];
    if (action === "positive") tags.push(tag);
    if (action === "negative") negative.push(tag);
    showList({ ...previous, tags, negative_tags: negative, weights });
    recordStep(
      previous,
      action === "remove" ? `移除「${nameOf(tag)}」` : `加入${action === "negative" ? "負面" : ""}「${nameOf(tag)}」`,
    );
    // 伺服器在加入時記下「最近用過」；左側的數量跟著更新，已打開的「最近用過」頁不動。
    if (action !== "remove") {
      setMyTags(current => ({
        ...current,
        recent: [tag, ...current.recent.filter(item => item !== tag)].slice(0, current.recent_limit || undefined),
      }));
    }
    sendList(() =>
      action === "remove"
        ? request<ActiveList>("/api/tag-list/items/remove", { method: "POST", body: JSON.stringify({ tag }) })
        : request<ActiveList>("/api/tag-list/items", { method: "POST", body: JSON.stringify({ tag, section: action }) }),
    );
  }

  function toggle(item: Candidate, section?: Section) {
    const target = section ?? mode;
    remember([item]);
    if (stateOf(item.name) === target) {
      changeList(item.name, "remove");
      return;
    }
    changeList(item.name, target);
    if (target === "positive") void showNext(item.name, undefined, false);
  }

  /** 收藏或取消收藏：畫面先變，請求依序送出，只採用最後一個的結果；失敗時改回伺服器上的收藏。 */
  function setFavorite(tag: string, favorite: boolean) {
    const sequence = ++favoriteSequence.current;
    setMyTags(current => ({
      ...current,
      favorites: favorite
        ? [tag, ...current.favorites.filter(item => item !== tag)]
        : current.favorites.filter(item => item !== tag),
    }));
    void attempt(async () => {
      try {
        const state = await enqueueFavorite(() =>
          request<MyTags>("/api/my-tags/favorites", { method: "PUT", body: JSON.stringify({ tag, favorite }) }),
        );
        // 只取收藏：「最近用過」由清單請求另外更新，這個回應裡的可能還沒包含剛點的 Tag。
        if (state && sequence === favoriteSequence.current) setMyTags(current => ({ ...current, favorites: state.favorites }));
      } catch (error) {
        await request<MyTags>("/api/my-tags").then(setMyTags).catch(() => undefined);
        throw error;
      }
    });
  }

  function clearRecent() {
    void attempt(async () => {
      setMyTags(await request<MyTags>("/api/my-tags/recent", { method: "DELETE" }));
      if (place?.kind === "recent" && !results) setContent([]);
      setMessage("已清除最近用過的紀錄；收藏不受影響。");
    });
  }

  function chooseMode(value: Section) {
    setMode(value);
    writePref("pickMode", value);
  }

  function rememberMapping(text: string, tag: string) {
    return attempt(async () => {
      await request("/api/mappings", { method: "PUT", body: JSON.stringify({ query: text, tag }) });
      setMessage(`已記住「${text}」對應 ${tag}，下次搜尋會排在最前面。`);
    });
  }

  const shelfOf = (target: Place | null) =>
    target?.kind === "curated"
      ? shelves.find(shelf => shelf.curated.includes(target.group))
      : target?.kind === "page"
        ? shelves.find(shelf => shelf.pages.some(page => page.id === target.id))
        : undefined;

  const placeTitle = (() => {
    if (!place || place.kind === "home") return "常用 Tag 總覽";
    if (place.kind === "recent") return "最近用過";
    if (place.kind === "favorites") return "★ 我的收藏";
    const shelf = shelfOf(place)?.label ?? "";
    if (place.kind === "curated") {
      const many = (shelfOf(place)?.curated.length ?? 0) > 1;
      return `${shelf} › 常用${many ? `・${groupLabel(place.group, groups)}` : ""}`;
    }
    return `${shelf} › ${place.label}`;
  })();

  const visibleResults = useMemo(
    () => (results ? filterByGroup(results.items, resultFilter) : []),
    [results, resultFilter],
  );
  const resultCounts = results ? groupCounts(results.items, groups) : [];
  const activeFilter = results && visibleResults !== results.items ? resultFilter : null;
  const labelOf = (tag: string) => info[tag]?.chinese_name?.trim() || undefined;
  const favoriteSet = useMemo(() => new Set(myTags.favorites), [myTags.favorites]);
  const showingMine = !results && (place?.kind === "recent" || place?.kind === "favorites");
  const organizing = !results && place?.kind === "favorites" && editingFavorites;
  // 只有 Danbooru 的 Tag 群組頁會很長；常用、最近、收藏與搜尋結果都全列。
  const previewing = !results && place?.kind === "page";
  // 段落很多的頁面（常常一段只有一兩個 Tag）：每段排成一列，左邊段落名稱、右邊 Tag，頁首可以直接跳段。
  const manySections = previewing && content.length >= INDEX_FROM_SECTIONS;

  return (
    <div className="app">
      <header className="topbar">
        <h1 className="brand">
          Danbooru <span>Tag Explorer</span>
        </h1>
        <form
          className="searchbox"
          role="search"
          onSubmit={event => {
            event.preventDefault();
            void search();
          }}
        >
          {!standalone && (
          <div className="query-mode" role="radiogroup" aria-label="輸入方式">
            {(
              [
                ["search", "找 Tag"],
                ["describe", "描述畫面（AI）"],
              ] as const
            ).map(([key, label]) => (
              <label key={key}>
                <input
                  type="radio"
                  name="query-mode"
                  value={key}
                  checked={queryMode === key}
                  onChange={() => setQueryMode(key)}
                />
                {label}
              </label>
            ))}
          </div>
          )}
          <input
            ref={searchInput}
            type="search"
            role="combobox"
            aria-expanded={Boolean(results?.items.length)}
            aria-controls="search-results"
            aria-autocomplete="list"
            aria-activedescendant={
              activeResult && visibleResults.some(item => item.name === activeResult)
                ? `search-results-${visibleResults.findIndex(item => item.name === activeResult)}`
                : undefined
            }
            aria-keyshortcuts="/"
            value={query}
            maxLength={queryMode === "describe" ? 500 : 100}
            aria-label={queryMode === "describe" ? "描述畫面" : "找 Tag"}
            placeholder={
              queryMode === "describe"
                ? "用一句話描述畫面，按 Enter 讓 AI 拆成 Tag：教室裡微笑的藍髮女學生"
                : "輸入中文或英文，邊打邊找：雙馬尾、制服、smile…（按 / 隨時回到這裡）"
            }
            onChange={event => setQuery(event.target.value)}
            onKeyDown={onSearchKey}
          />
          <button type="submit" className="primary" disabled={searching || !query.trim()}>
            {searching ? "搜尋中…" : queryMode === "describe" ? "產生" : "搜尋"}
          </button>
        </form>
        {databaseSummary(database) && (
          <button type="button" className="link database-summary" onClick={() => setShowSettings(true)}>
            {databaseSummary(database)}
          </button>
        )}
        <button type="button" className="settings" onClick={() => setShowSettings(true)}>
          設定
        </button>
      </header>
      <div
        className="workspace"
        style={trayWidth ? ({ "--tray-width": `${trayWidth}px` } as React.CSSProperties) : undefined}
      >
        <BrowserNav
          shelves={shelves}
          groups={groups}
          ready={shelvesReady}
          place={results ? null : place}
          counts={{ recent: myTags.recent.length, favorites: myTags.favorites.length }}
          onPick={target => void openPlace(target)}
        />
        <main className="stage">
          <div className="stage-head">
            <div>
              <h2>
                {results
                  ? results.kind === "describe"
                    ? "AI 依描述產生的 Tag"
                    : `「${results.query}」${results.kind === "suggest" ? "的即時結果" : "的搜尋結果"}`
                  : placeTitle}
                {(localizing > 0 || loadingPlace) && <small className="base">{loadingPlace ? "讀取中…" : "補上中文中…"}</small>}
              </h2>
              <p className="hint">
                {organizing
                  ? "整理收藏：點一下取消收藏（變暗），再點一下加回來。重新打開這一頁後，取消的 Tag 就不再出現。"
                  : results?.kind === "suggest"
                  ? standalone
                    ? "邊打字邊找的結果。↑↓ 選擇、Enter 加入（Shift+Enter 加入負面）；沒有選擇時按 Enter 再搜尋一次全部 Tag。"
                    : "本機資料庫的結果。↑↓ 選擇、Enter 加入（Shift+Enter 加入負面）；沒有選擇時按 Enter 做完整搜尋（找不到時會用 AI 推測）。"
                  : results
                    ? "↑↓ 選擇、Enter 加入（Shift+Enter 加入負面）；也可以直接點選。"
                  : mode === "positive"
                    ? "點一下加入，再點一下移除；右鍵直接加入負面。滑鼠停在 Tag 上可看說明。"
                    : "目前點選會加入「負面」（不想出現的內容）；右側可切回正向。"}
              </p>
            </div>
            {showingMine && (
              <div className="stage-actions">
                {place?.kind === "favorites" ? (
                  <button
                    type="button"
                    className="ghost"
                    aria-pressed={editingFavorites}
                    disabled={!editingFavorites && !content.length}
                    onClick={() => setEditingFavorites(value => !value)}
                  >
                    {editingFavorites ? "完成整理" : "整理收藏"}
                  </button>
                ) : (
                  <button type="button" className="ghost" disabled={!myTags.recent.length} onClick={clearRecent}>
                    清除紀錄
                  </button>
                )}
              </div>
            )}
            {results && (
              <div className="stage-actions">
                {results.kind === "search" && results.items[0] && (
                  <button
                    type="button"
                    className="ghost"
                    title={`下次搜尋「${results.query}」時，${results.items[0].name} 會排在最前面`}
                    onClick={() => rememberMapping(results.query, results.items[0].name)}
                  >
                    記住首選對應
                  </button>
                )}
                <button type="button" className="ghost" onClick={clearQuery}>
                  回到分類
                </button>
              </div>
            )}
          </div>
          {message && (
            <p className="message" role="status">
              {message}
              {undoMessage === message && history.undo.length > 0 && (
                <button type="button" className="undo" onClick={undoStep}>
                  復原
                </button>
              )}
              <button type="button" className="dismiss" aria-label="關閉訊息" onClick={() => setMessage("")}>
                ×
              </button>
            </p>
          )}
          {results ? (
            <section className="chip-section">
              {resultCounts.length > 1 && (
                <div className="group-filter" role="group" aria-label="依分類篩選">
                  <button type="button" aria-pressed={activeFilter === null} onClick={() => setResultFilter(null)}>
                    全部 <small>{results.items.length}</small>
                  </button>
                  {resultCounts.map(([key, count]) => (
                    <button
                      type="button"
                      key={key}
                      aria-pressed={activeFilter === key}
                      style={{ "--hue": groupHue(key, groups) } as React.CSSProperties}
                      onClick={() => setResultFilter(activeFilter === key ? null : key)}
                    >
                      {groupLabel(key, groups)} <small>{count}</small>
                    </button>
                  ))}
                </div>
              )}
              {results.items.length ? (
                <ChipGrid
                  items={visibleResults}
                  groups={groups}
                  stateOf={stateOf}
                  onToggle={toggle}
                  id="search-results"
                  activeName={activeResult}
                  favorites={favoriteSet}
                  onFavorite={setFavorite}
                />
              ) : (
                <p className="empty">
                  {results.kind === "suggest" ? "本機資料庫裡沒有符合的 Tag；按 Enter 做完整搜尋。" : "沒有結果。"}
                </p>
              )}
            </section>
          ) : showingMine && !loadingPlace && !content.length ? (
            <p className="empty">
              {place?.kind === "recent"
                ? "還沒有用過的 Tag。點選任何 Tag 後，它就會出現在這裡（最多保留最近 " +
                  (myTags.recent_limit || 40) +
                  " 個）。"
                : "還沒有收藏。把滑鼠移到任何 Tag 上，按角落的 ☆ 就能收藏；之後在這裡點一下就能加入。"}
            </p>
          ) : (
            <div className={manySections ? "page-sections many" : "page-sections"}>
            {manySections && (
              <label className="section-jump">
                跳到段落
                <select
                  value=""
                  onChange={event => {
                    document.getElementById(event.target.value)?.scrollIntoView({ block: "start" });
                  }}
                >
                  <option value="" disabled>
                    {content.length} 段，選一段直接跳過去
                  </option>
                  {content.map((section, index) =>
                    section.title ? (
                      <option key={`${section.title}-${index}`} value={`page-section-${index}`}>
                        {section.title}（{section.candidates.length}）
                      </option>
                    ) : null,
                  )}
                </select>
              </label>
            )}
            {content.map((section, index) => (
              <section className="chip-section" id={`page-section-${index}`} key={`${section.title}-${index}`}>
                {section.title && <h3>{section.title}</h3>}
                {organizing ? (
                  <ChipGrid
                    items={section.candidates}
                    groups={groups}
                    stateOf={tag => (favoriteSet.has(tag) ? "positive" : null)}
                    onToggle={(item, section) => section === undefined && setFavorite(item.name, !favoriteSet.has(item.name))}
                    action={state => (state ? "已收藏：點一下取消收藏" : "已取消收藏：點一下加回來")}
                  />
                ) : (
                  <PreviewedSection
                    items={section.candidates}
                    sectionKey={place?.kind === "page" ? `${place.id}|${index}:${section.title}` : null}
                    expanded={expandedSections}
                    onExpanded={setExpandedSections}
                    previewing={previewing}
                    render={items => (
                      <ChipGrid
                        items={items}
                        groups={groups}
                        stateOf={stateOf}
                        onToggle={toggle}
                        favorites={favoriteSet}
                        onFavorite={setFavorite}
                      />
                    )}
                    picked={tag => stateOf(tag) !== null}
                    sections={content.length}
                  />
                )}
              </section>
            ))}
            </div>
          )}
          {next && (
            <section className="next-picks" aria-label="接著可以選">
              <div className="next-head">
                <strong>接著可以選</strong>
                <span>
                  {next.kind === "similar" ? "與" : "常與"} {labelOf(next.base) ?? next.base}{" "}
                  {next.kind === "similar" ? "相似（本機，不用 AI）" : "一起出現（Danbooru 統計）"}
                </span>
                <div className="next-kinds" role="group" aria-label="種類">
                  <button
                    type="button"
                    aria-pressed={next.kind === "similar"}
                    disabled={!database?.similar_ready}
                    title={database?.similar_ready ? undefined : "本機 Tag 資料庫下載完成後才能使用"}
                    onClick={() => void showNext(next.base, "similar")}
                  >
                    相似
                  </button>
                  {!offline && (
                    <button
                      type="button"
                      aria-pressed={next.kind === "related"}
                      onClick={() => void showNext(next.base, "related")}
                    >
                      常一起出現
                    </button>
                  )}
                </div>
                <button type="button" className="dismiss" aria-label="關閉「接著可以選」" onClick={() => setNext(null)}>
                  ×
                </button>
              </div>
              {next.loading ? (
                <p className="hint">尋找中…</p>
              ) : next.items.length ? (
                <ChipGrid
                  items={next.items}
                  groups={groups}
                  stateOf={stateOf}
                  onToggle={toggle}
                  favorites={favoriteSet}
                  onFavorite={setFavorite}
                />
              ) : (
                <p className="hint">沒有找到；換一個 Tag 試試。</p>
              )}
            </section>
          )}
        </main>
        <TrayResizer
          width={trayWidth}
          onResize={(wanted, done) => {
            const left = document.querySelector(".shelves")?.getBoundingClientRect().width ?? 0;
            const width = clampTrayWidth(wanted, document.documentElement.clientWidth, left);
            setTrayWidth(width);
            if (done) writePref(TRAY_WIDTH_PREF, String(width));
          }}
          onReset={() => {
            setTrayWidth(null);
            writePref(TRAY_WIDTH_PREF, "");
          }}
        />
        <TagListPanel
          key={restored}
          groups={groups}
          tags={list.tags}
          negativeTags={list.negative_tags}
          weights={list.weights}
          mode={mode}
          onMode={chooseMode}
          labelOf={labelOf}
          groupOf={tag => info[tag]?.group}
          onRemove={tag => changeList(tag, "remove")}
          onClear={clearList}
          onMove={moveTag}
          onShowNext={tag => void showNext(tag)}
          canShowNext={Boolean(database?.similar_ready) || !offline}
          favorites={favoriteSet}
          onFavorite={setFavorite}
          onWeight={setWeight}
          trigger={list.trigger}
          triggerLinks={list.trigger_links}
          onTrigger={setTrigger}
          canUndo={history.undo.at(-1)?.label ?? null}
          canRedo={history.redo.at(-1)?.label ?? null}
          onUndo={undoStep}
          onRedo={redoStep}
          reload={reloadActiveList}
          afterListChanges={enqueueList}
          setMessage={setMessage}
          attempt={attempt}
        />
      </div>
      <TagExamples enabled={showExamples && database !== null && !standalone} />
      {showSettings && settings && (
        <SettingsModal
          settings={settings}
          onClose={() => setShowSettings(false)}
          onSettings={setSettings}
          onRestored={() =>
            Promise.all([reloadActiveList(), request<MyTags>("/api/my-tags").then(setMyTags)]).then(() => {
              // 右側欄重新讀取清單列表、Prompt 預設與 LoRA 預設（還原可能新增了這些）。
              setRestored(count => count + 1);
            })
          }
          database={database}
          onDatabase={setDatabase}
          examples={showExamples}
          onExamples={value => {
            setShowExamples(value);
            writePref("tagExamples", value ? "on" : "off");
          }}
          setMessage={setMessage}
        />
      )}
    </div>
  );
}

type PreviewedSectionProps = {
  items: Candidate[];
  sectionKey: string | null;
  expanded: ReadonlySet<string>;
  onExpanded: (next: ReadonlySet<string>) => void;
  previewing: boolean;
  render: (items: Candidate[]) => React.ReactNode;
  picked: (tag: string) => boolean;
  /** 這頁有幾段：段落越多，每段一開始列得越少。 */
  sections: number;
};

/** 一段 Tag：太多時先列最常用的，後面接「顯示全部」；展開後可以再收起。 */
function PreviewedSection({ items, sectionKey, expanded, onExpanded, previewing, render, picked, sections }: PreviewedSectionProps) {
  if (!previewing || sectionKey === null || !canCollapse(items.length, sections)) return <>{render(items)}</>;
  const open = expanded.has(sectionKey);
  const { shown, hidden } = previewTags(items, picked, open, sections);
  const toggle = () => {
    const next = new Set(expanded);
    if (open) next.delete(sectionKey);
    else next.add(sectionKey);
    onExpanded(next);
  };
  return (
    <>
      {render(shown)}
      <button type="button" className="link show-all" aria-expanded={open} onClick={toggle}>
        {open ? "收起，只列常用的" : `顯示全部 ${items.length} 個（還有 ${hidden} 個）`}
      </button>
    </>
  );
}
