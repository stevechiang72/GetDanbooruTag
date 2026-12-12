type Props = {
  /** 離線版沒有 AI，所以沒有「描述畫面」。 */
  /** 沒有 AI 可用：不顯示「描述畫面（AI）」。 */
  aiOff: boolean;
  query: string;
  onQuery: (text: string) => void;
  mode: "search" | "describe";
  onMode: (mode: "search" | "describe") => void;
  inputRef: React.RefObject<HTMLInputElement | null>;
  /** 下方列著搜尋結果時為 true（給螢幕閱讀器）。 */
  listOpen: boolean;
  /** 用 ↑↓ 選到的結果在清單裡的元素 id。 */
  activeId: string | undefined;
  searching: boolean;
  onSubmit: () => void;
  onKeyDown: (event: React.KeyboardEvent<HTMLInputElement>) => void;
};

/** 頂端的搜尋框：找 Tag，或（有 AI 時）描述畫面。 */
export function SearchBox({
  aiOff,
  query,
  onQuery,
  mode,
  onMode,
  inputRef,
  listOpen,
  activeId,
  searching,
  onSubmit,
  onKeyDown,
}: Props) {
  return (
    <form
      className="searchbox"
      role="search"
      onSubmit={event => {
        event.preventDefault();
        onSubmit();
      }}
    >
      {!aiOff && (
        <div className="query-mode" role="radiogroup" aria-label="輸入方式">
          {(
            [
              ["search", "找 Tag"],
              ["describe", "描述畫面（AI）"],
            ] as const
          ).map(([key, label]) => (
            <label key={key}>
              <input type="radio" name="query-mode" value={key} checked={mode === key} onChange={() => onMode(key)} />
              {label}
            </label>
          ))}
        </div>
      )}
      <input
        ref={inputRef}
        type="search"
        role="combobox"
        aria-expanded={listOpen}
        aria-controls="search-results"
        aria-autocomplete="list"
        aria-activedescendant={activeId}
        aria-keyshortcuts="/"
        value={query}
        maxLength={mode === "describe" ? 500 : 100}
        aria-label={mode === "describe" ? "描述畫面" : "找 Tag"}
        placeholder={
          mode === "describe"
            ? "用一句話描述畫面，按 Enter 讓 AI 拆成 Tag：教室裡微笑的藍髮女學生"
            : "輸入中文或英文，邊打邊找：雙馬尾、制服、smile…（按 / 隨時回到這裡）"
        }
        onChange={event => onQuery(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <button type="submit" className="primary" disabled={searching || !query.trim()}>
        {searching ? "搜尋中…" : mode === "describe" ? "產生" : "搜尋"}
      </button>
    </form>
  );
}
