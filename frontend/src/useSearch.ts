import { useEffect, useMemo, useRef, useState } from "react";
import { isAbort, replaceAbort, request } from "./api";
import { mergeLocalizations, type LocalizationsPayload, type Results, type SearchPayload } from "./appTypes";
import { filterByGroup, groupCounts } from "./groups";
import { sectionFromKeys, stepActive } from "./keyNav";
import { PROVIDER_NAMES } from "./types";
import type { Candidate, Section, Settings, TagGroup } from "./types";

const SUGGEST_DELAY = 180;

type Options = {
  groups: TagGroup[];
  /** 沒有 AI 可用（離線版，或從區域網路連進來的裝置）。 */
  aiOff: boolean;
  settings: Settings | null;
  remember: (items: Candidate[]) => void;
  fillMissingChinese: (
    pending: string[],
    isCurrent: () => boolean,
    apply: (localized: LocalizationsPayload["localizations"]) => void,
  ) => Promise<void>;
  setMessage: (text: string) => void;
};

/** 搜尋框：邊打邊找、完整搜尋、描述畫面，以及搜尋框的鍵盤操作。新的請求一律取代前一個。 */
export function useSearch({ groups, aiOff, settings, remember, fillMissingChinese, setMessage }: Options) {
  const [query, setQuery] = useState("");
  const [queryMode, setQueryMode] = useState<"search" | "describe">("search");
  const [results, setResults] = useState<Results | null>(null);
  // 在搜尋框用 ↑↓ 選到的結果（以名稱記住）；Enter 加入它，沒有選到時 Enter 做完整搜尋。
  const [activeResult, setActiveResult] = useState<string | null>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const [resultFilter, setResultFilter] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [suggestOff, setSuggestOff] = useState(false);
  const resultSequence = useRef(0);
  const suggestTimer = useRef<number | undefined>(undefined);
  const resultAbort = useRef<AbortController | null>(null);

  const visibleResults = useMemo(
    () => (results ? filterByGroup(results.items, resultFilter) : []),
    [results, resultFilter],
  );
  const resultCounts = results ? groupCounts(results.items, groups) : [];
  const activeFilter = results && visibleResults !== results.items ? resultFilter : null;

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

  // 換了一組結果（新的查詢、種類或分類篩選）就從頭選；只是補上中文時不動。
  useEffect(() => setActiveResult(null), [results?.kind, results?.query, resultFilter]);

  // 選到的 Tag 捲到看得見的地方。
  useEffect(() => {
    if (!activeResult) return;
    const index = visibleResults.findIndex(item => item.name === activeResult);
    if (index >= 0) document.getElementById(`search-results-${index}`)?.scrollIntoView({ block: "nearest" });
  }, [activeResult]);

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
          aiOff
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

  /** 打開分類頁時收起搜尋結果（不取消還在跑的請求，和原本一樣）。 */
  function leaveResults() {
    setResults(null);
    setQuery("");
  }

  /** 搜尋框的鍵盤操作：↑↓ 在結果中選、Enter 加入（Shift+Enter 加入負面）、Esc 先取消選取再清空。 */
  function onKey(event: React.KeyboardEvent<HTMLInputElement>, toggle: (item: Candidate, section?: Section) => void) {
    if (event.nativeEvent.isComposing) return; // 中文輸入法選字時的 Enter、方向鍵留給輸入法
    const names = results ? visibleResults.map(item => item.name) : [];
    if ((event.key === "ArrowDown" || event.key === "ArrowUp") && names.length) {
      event.preventDefault();
      setActiveResult(current => stepActive(names, current, event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter" && activeResult && names.includes(activeResult)) {
      event.preventDefault();
      const item = visibleResults.find(candidate => candidate.name === activeResult)!;
      toggle(item, sectionFromKeys(event));
      // 選起整段文字：直接打字就是下一次搜尋，想再從這組結果挑就繼續按 ↑↓。
      event.currentTarget.select();
    } else if (event.key === "Escape") {
      if (activeResult) {
        event.preventDefault();
        setActiveResult(null);
      } else clearQuery();
    }
  }

  return {
    query,
    setQuery,
    queryMode,
    setQueryMode,
    results,
    resultFilter,
    setResultFilter,
    activeResult,
    searching,
    setSuggestOff,
    searchInput,
    visibleResults,
    resultCounts,
    activeFilter,
    search,
    clearQuery,
    leaveResults,
    onKey,
  };
}
