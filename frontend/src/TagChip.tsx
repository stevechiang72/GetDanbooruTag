import { useRef } from "react";
import { groupHue } from "./groups";
import { NEGATIVE_PICK_HINT, sectionFromKeys } from "./keyNav";
import type { Candidate, Section, TagGroup } from "./types";

/** 按住這麼久算長按，之後這段時間內的點擊與選單事件不再處理。 */
const LONG_PRESS_MS = 500;
const LONG_PRESS_AFTERMATH_MS = 900;

export function compactCount(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(count >= 10_000 ? 0 : 1)}k`;
  return String(count);
}

function chipTitle(item: Candidate, state: Section | null, action?: (state: Section | null) => string): string {
  const lines = [item.name];
  if (item.description?.trim()) lines.push(item.description.trim());
  if (item.similarity_reason) lines.push(`依據：${item.similarity_reason}`);
  if (item.source === "ai_inference") lines.push("AI 推測的候補（已確認是現存的 Danbooru Tag）");
  if (item.chinese_name && item.localization_source !== "catalog") lines.push("中文為 AI 翻譯");
  lines.push(
    action
      ? action(state)
      : state === "positive"
        ? `已選：再點一下移除；${NEGATIVE_PICK_HINT}改放負面`
        : state === "negative"
          ? "已列為負面：再點一下移除"
          : `點一下加入；${NEGATIVE_PICK_HINT}加入負面`,
  );
  return lines.join("\n");
}

type ChipProps = {
  item: Candidate;
  groups: TagGroup[];
  state: Section | null;
  onToggle: (item: Candidate, section?: Section) => void;
  /** 滑鼠提示最後一行的操作說明；預設是加入／移除。 */
  action?: (state: Section | null) => string;
  id?: string;
  /** 用鍵盤（搜尋框的 ↑↓）選到的那一顆。 */
  active?: boolean;
  /** 有給時，Tag 角落多一顆 ☆／★ 可以直接收藏（ADR 0016）；聚焦在 Tag 上時按 F 也可以。 */
  favorite?: boolean;
  onFavorite?: (tag: string, favorite: boolean) => void;
};

/** 一個 Tag 就是一顆按鈕：點一下加入或移除，右鍵或 Shift+點擊（鍵盤上 Shift+Enter）直接放進負面。 */
export function TagChip({ item, groups, state, onToggle, action, id, active, favorite, onFavorite }: ChipProps) {
  // 觸控螢幕沒有右鍵與 Shift：按住不放就放進負面。計時到了就算長按，鬆手後那次點擊與（Android 會有的）選單事件都略過。
  const hold = useRef<{ timer: number | null; firedAt: number }>({ timer: null, firedAt: 0 });
  const cancelHold = () => {
    if (hold.current.timer !== null) window.clearTimeout(hold.current.timer);
    hold.current.timer = null;
  };
  const justHeld = () => Date.now() - hold.current.firedAt < LONG_PRESS_AFTERMATH_MS;
  const chip = (
    <button
      type="button"
      id={id}
      className="chip"
      data-tag={item.name}
      data-active={active || undefined}
      data-state={state ?? undefined}
      data-ai={item.source === "ai_inference" || undefined}
      aria-pressed={state !== null}
      title={chipTitle(item, state, action)}
      style={item.group ? ({ "--hue": groupHue(item.group, groups) } as React.CSSProperties) : undefined}
      onPointerDown={event => {
        if (event.pointerType === "mouse") return;
        cancelHold();
        hold.current.timer = window.setTimeout(() => {
          hold.current = { timer: null, firedAt: Date.now() };
          navigator.vibrate?.(15);
          onToggle(item, "negative");
        }, LONG_PRESS_MS);
      }}
      onPointerUp={cancelHold}
      onPointerCancel={cancelHold}
      onPointerLeave={cancelHold}
      onClick={event => {
        if (justHeld()) return;
        onToggle(item, sectionFromKeys(event));
      }}
      onContextMenu={event => {
        event.preventDefault();
        if (justHeld()) return;
        onToggle(item, "negative");
      }}
      onKeyDown={
        onFavorite
          ? event => {
              if (event.key.toLowerCase() !== "f" || event.ctrlKey || event.altKey || event.metaKey) return;
              event.preventDefault();
              onFavorite(item.name, !favorite);
            }
          : undefined
      }
    >
      <span className="chip-cn">{item.chinese_name?.trim() || item.name.replaceAll("_", " ")}</span>
      {item.chinese_name?.trim() && <span className="chip-en">{item.name}</span>}
      {state === "negative" && <span className="chip-flag">負面</span>}
      {item.source === "ai_inference" && <span className="chip-flag">AI</span>}
      {item.post_count ? <span className="chip-count">{compactCount(item.post_count)}</span> : null}
    </button>
  );
  if (!onFavorite) return chip;
  return (
    <span className="chip-wrap" data-favorite={favorite || undefined}>
      {chip}
      {/* 不放進 Tab 順序（每顆 Tag 多一站太多）；鍵盤在 Tag 上按 F。 */}
      <button
        type="button"
        className="chip-star"
        tabIndex={-1}
        title={favorite ? "已收藏；點一下取消（Tag 上按 F 也可以）" : "加入收藏（Tag 上按 F 也可以）"}
        aria-label={favorite ? `取消收藏 ${item.name}` : `收藏 ${item.name}`}
        aria-pressed={Boolean(favorite)}
        onClick={() => onFavorite(item.name, !favorite)}
      >
        {favorite ? "★" : "☆"}
      </button>
    </span>
  );
}

type GridProps = {
  items: Candidate[];
  groups: TagGroup[];
  stateOf: (tag: string) => Section | null;
  onToggle: (item: Candidate, section?: Section) => void;
  action?: (state: Section | null) => string;
  /** 給搜尋框的 aria-controls／aria-activedescendant 用：容器 id，每顆是 `${id}-${index}`。 */
  id?: string;
  activeName?: string | null;
  favorites?: Set<string>;
  onFavorite?: (tag: string, favorite: boolean) => void;
};

export function ChipGrid({ items, groups, stateOf, onToggle, action, id, activeName, favorites, onFavorite }: GridProps) {
  return (
    <div className="chips" id={id}>
      {items.map((item, index) => (
        <TagChip
          key={item.name}
          id={id ? `${id}-${index}` : undefined}
          active={activeName === item.name}
          item={item}
          groups={groups}
          state={stateOf(item.name)}
          onToggle={onToggle}
          action={action}
          favorite={favorites?.has(item.name)}
          onFavorite={onFavorite}
        />
      ))}
    </div>
  );
}
