import { useEffect, useRef, useState } from "react";
import { isAbort, readPref, replaceAbort, request, writePref } from "./api";
import { BrowserNav, type Place } from "./BrowserNav";
import { NEGATIVE_PICK_HINT } from "./keyNav";
import { INDEX_FROM_SECTIONS } from "./sectionPreview";
import { NextPicksPanel } from "./NextPicksPanel";
import { PreviewedSection } from "./PreviewedSection";
import { SearchBox } from "./SearchBox";
import { SettingsModal } from "./SettingsModal";
import { ChipGrid } from "./TagChip";
import { TagListPanel } from "./TagListPanel";
import { TrayResizer } from "./TrayResizer";
import { TagExamples } from "./TagExamples";
import { TRAY_WIDTH_PREF, clampTrayWidth, parseTrayWidth } from "./trayWidth";
import { groupHue, groupLabel } from "./groups";
import { databaseSummary, isDatabaseBusy } from "./tagDatabase";
import { mergeLocalizations, type NextPicks, type SearchPayload } from "./appTypes";
import { useActiveList } from "./useActiveList";
import { useCandidateInfo } from "./useCandidateInfo";
import { useMyTags } from "./useMyTags";
import { usePlace } from "./usePlace";
import { useSearch } from "./useSearch";
import { useShortcuts } from "./useShortcuts";
import type { Candidate, MyTags, Section, Settings, Shelf, TagDatabaseStatus, TagGroup } from "./types";

/** local：false 表示這是從區域網路連進來的裝置，設定只在執行程式的電腦上開放（ADR 0024）。 */
export function App({ local = true }: { local?: boolean }) {
  const [groups, setGroups] = useState<TagGroup[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [database, setDatabase] = useState<TagDatabaseStatus | null>(null);
  const [shelves, setShelves] = useState<Shelf[]>([]);
  const [shelvesReady, setShelvesReady] = useState(false);
  const [mode, setMode] = useState<Section>(() => (readPref("pickMode") === "negative" ? "negative" : "positive"));
  const [restored, setRestored] = useState(0);
  // 滑鼠停在 Tag 上顯示範例縮圖（ADR 0022）；存在這個瀏覽器，預設開啟，離線版沒有。
  const [showExamples, setShowExamples] = useState(() => readPref("tagExamples") !== "off");
  // 窄螢幕（手機）一次只顯示一欄，底下的分頁列切換；寬螢幕三欄並排，這個值沒有作用。
  const [pane, setPane] = useState<"browse" | "tags" | "list">("tags");
  // 右側欄寬度（拖曳左邊緣調整，存在這個瀏覽器）；null 是版面預設寬度。
  const [trayWidth, setTrayWidth] = useState<number | null>(() => parseTrayWidth(readPref(TRAY_WIDTH_PREF)));
  const [next, setNext] = useState<NextPicks | null>(null);
  const [message, setMessage] = useState("");
  const [showSettings, setShowSettings] = useState(false);
  /** 分類頁裡已經按過「顯示全部」的段落（頁面 id 與段落），點選 Tag 或換頁回來都維持展開。 */
  const [expandedSections, setExpandedSections] = useState<ReadonlySet<string>>(() => new Set());
  const nextSequence = useRef(0);
  const nextAbort = useRef<AbortController | null>(null);
  // 本機 Tag 資料庫就緒後完全離線；「常一起出現」是 Danbooru 的即時統計，離線時不提供。
  const offline = Boolean(database?.ready);
  // 離線版（ADR 0015）：沒有 AI，資料庫固定。
  const standalone = database?.standalone === true;
  // 區域網路來的裝置不能用 AI（ADR 0024），介面和離線版一樣不顯示 AI 的選項。
  const aiOff = standalone || !local;

  async function attempt(action: () => Promise<void>) {
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "操作失敗");
    }
  }

  const { info, localizing, remember, fillMissingChinese, nameOf, labelOf } = useCandidateInfo(aiOff, setMessage);
  const { myTags, setMyTags, favoriteSet, setFavorite, markRecent } = useMyTags(attempt);
  const search = useSearch({ groups, aiOff, settings, remember, fillMissingChinese, setMessage });
  const { results, visibleResults, resultCounts, activeFilter, activeResult, setResultFilter, clearQuery } = search;
  const { place, content, setContent, loadingPlace, editingFavorites, setEditingFavorites, openPlace } = usePlace({
    groups,
    remember,
    fillMissingChinese,
    setMessage,
    onOpen: search.leaveResults,
  });
  const {
    list,
    history,
    undoMessage,
    enqueueList,
    stateOf,
    reloadActiveList,
    changeList,
    moveTag,
    setWeight,
    clearList,
    setTrigger,
    undoStep,
    redoStep,
  } = useActiveList({ setMessage, attempt, nameOf, onClear: () => setNext(null), onAdded: markRecent });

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
    search.setSuggestOff(false);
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

  useShortcuts({
    paused: showSettings,
    focusSearch: () => {
      search.searchInput.current?.focus();
      search.searchInput.current?.select();
    },
    undo: undoStep,
    redo: redoStep,
  });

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
  const showingMine = !results && (place?.kind === "recent" || place?.kind === "favorites");
  const organizing = !results && place?.kind === "favorites" && editingFavorites;
  // 只有 Danbooru 的 Tag 群組頁會很長；常用、最近、收藏與搜尋結果都全列。
  const previewing = !results && place?.kind === "page";
  // 段落很多的頁面（常常一段只有一兩個 Tag）：每段排成一列，左邊段落名稱、右邊 Tag，頁首可以直接跳段。
  const manySections = previewing && content.length >= INDEX_FROM_SECTIONS;
  // 搜尋或描述出了結果就切到中間欄（手機一次只看一欄）。
  useEffect(() => {
    if (results) setPane("tags");
  }, [results]);
  const activeIndex = visibleResults.findIndex(item => item.name === activeResult);

  return (
    <div className="app">
      <header className="topbar">
        <h1 className="brand">
          Danbooru <span>Tag Explorer</span>
        </h1>
        <SearchBox
          aiOff={aiOff}
          query={search.query}
          onQuery={search.setQuery}
          mode={search.queryMode}
          onMode={search.setQueryMode}
          inputRef={search.searchInput}
          listOpen={Boolean(results?.items.length)}
          activeId={activeIndex >= 0 ? `search-results-${activeIndex}` : undefined}
          searching={search.searching}
          onSubmit={() => void search.search()}
          onKeyDown={event => search.onKey(event, toggle)}
        />
        {local && databaseSummary(database) && (
          <button type="button" className="link database-summary" onClick={() => setShowSettings(true)}>
            {databaseSummary(database)}
          </button>
        )}
        {local && (
          <button type="button" className="settings" onClick={() => setShowSettings(true)}>
            設定
          </button>
        )}
      </header>
      <div
        className="workspace"
        data-pane={pane}
        style={trayWidth ? ({ "--tray-width": `${trayWidth}px` } as React.CSSProperties) : undefined}
      >
        <BrowserNav
          shelves={shelves}
          groups={groups}
          ready={shelvesReady}
          place={results ? null : place}
          counts={{ recent: myTags.recent.length, favorites: myTags.favorites.length }}
          onPick={target => {
            void openPlace(target);
            setPane("tags");
          }}
        />
        <main className="stage">
          {/* 手機沒有右鍵與 Shift：在 Tag 欄就能切換點選加入到哪裡（寬螢幕在右側欄切換，這裡不顯示）。 */}
          <div className="mobile-mode" role="group" aria-label="點選 Tag 加入到">
            {(
              [
                ["positive", "加入正向"],
                ["negative", "加入負面"],
              ] as const
            ).map(([key, label]) => (
              <button key={key} type="button" aria-pressed={mode === key} onClick={() => chooseMode(key)}>
                {label}
              </button>
            ))}
          </div>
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
                  ? aiOff
                    ? "邊打字邊找的結果。↑↓ 選擇、Enter 加入（Shift+Enter 加入負面）；沒有選擇時按 Enter 再搜尋一次全部 Tag。"
                    : "本機資料庫的結果。↑↓ 選擇、Enter 加入（Shift+Enter 加入負面）；沒有選擇時按 Enter 做完整搜尋（找不到時會用 AI 推測）。"
                  : results
                    ? "↑↓ 選擇、Enter 加入（Shift+Enter 加入負面）；也可以直接點選。"
                  : mode === "positive"
                    ? `點一下加入，再點一下移除；${NEGATIVE_PICK_HINT}直接加入負面。滑鼠停在 Tag 上可看說明。`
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
            <NextPicksPanel
              next={next}
              groups={groups}
              similarReady={Boolean(database?.similar_ready)}
              offline={offline}
              labelOf={labelOf}
              stateOf={stateOf}
              onToggle={toggle}
              favorites={favoriteSet}
              onFavorite={setFavorite}
              onKind={(base, kind) => void showNext(base, kind)}
              onClose={() => setNext(null)}
            />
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
      <nav className="pane-tabs" aria-label="切換畫面">
        {(
          [
            ["browse", "分類"],
            ["tags", "Tag"],
            ["list", `已選 ${list.tags.length + list.negative_tags.length}`],
          ] as const
        ).map(([key, label]) => (
          <button key={key} type="button" aria-pressed={pane === key} onClick={() => setPane(key)}>
            {label}
          </button>
        ))}
      </nav>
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
