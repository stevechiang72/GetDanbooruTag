import { useEffect, useRef, useState } from "react";
import { groupHue, groupLabel, groupTags } from "./groups";
import { anchorFor } from "./listOrder";
import type { Analysis } from "./useTrayChecks";
import type { Section, TagGroup } from "./types";
import { WeightControl } from "./WeightControl";

/** 拖曳中的 Tag 與它能放的範圍（同一區；依分類排列時再限同一類）。 */
type Dragging = { tag: string; scope: string };

type DropTarget = { tag: string; side: "before" | "after" };

type Props = {
  groups: TagGroup[];
  tags: string[];
  negativeTags: string[];
  weights: Record<string, number>;
  /** 依分類排列（和複製出的 Prompt 順序一致）。 */
  grouped: boolean;
  analysis: Analysis | null;
  /** 已知的中文名稱與分類（搜尋或瀏覽時看過的 Tag）。 */
  labelOf: (tag: string) => string | undefined;
  groupOf: (tag: string) => string | undefined;
  triggerLinks: Record<string, boolean>;
  favorites: Set<string>;
  onFavorite: (tag: string, favorite: boolean) => void;
  onWeight: (tag: string, weight: number | null) => void;
  onRemove: (tag: string) => void;
  /** 在同一區內把 tag 移到 before 前面（null 是移到最後）。 */
  onMove: (tag: string, before: string | null) => void;
  onShowNext: (tag: string) => void;
  canShowNext: boolean;
};

/** 已選的正向與負面 Tag：點名稱移除，拖曳或 Alt+←/→ 調整順序，滑鼠移上去可調權重或找相似 Tag。 */
export function PickedTags({
  groups,
  tags,
  negativeTags,
  weights,
  grouped,
  analysis,
  labelOf,
  groupOf,
  triggerLinks,
  favorites,
  onFavorite,
  onWeight,
  onRemove,
  onMove,
  onShowNext,
  canShowNext,
}: Props) {
  const [dragging, setDragging] = useState<Dragging | null>(null);
  // 拖放事件可能比重新繪製還快，判斷時讀 ref 而不是上一次繪製時的狀態。
  const draggingRef = useRef<Dragging | null>(null);
  const [dropTarget, setDropTarget] = useState<DropTarget | null>(null);
  const tagItems = useRef<HTMLDivElement>(null);
  const refocus = useRef<string | null>(null);
  const analysisByName = new Map((analysis?.tags ?? []).map(item => [item.name, item]));

  // 用鍵盤移動後焦點留在同一顆 Tag 上（重新排列 DOM 時瀏覽器會讓它失去焦點）。
  useEffect(() => {
    const tag = refocus.current;
    refocus.current = null;
    if (!tag) return;
    const target = [...(tagItems.current?.parentElement?.querySelectorAll<HTMLElement>(".pick") ?? [])].find(
      item => item.dataset.tag === tag,
    );
    target?.querySelector<HTMLButtonElement>(".pick-name")?.focus();
  }, [tags, negativeTags]);

  function endDrag() {
    draggingRef.current = null;
    setDragging(null);
    setDropTarget(null);
  }

  /** 拖到 tag 上時放在哪一邊：和一般排序清單一樣，往前拖放在前面、往後拖放在後面（排成一列或一欄都一樣）。 */
  function dropSide(tag: string, scope: string, section: string[]): DropTarget["side"] | null {
    const current = draggingRef.current;
    if (!current || current.scope !== scope || current.tag === tag) return null;
    return section.indexOf(tag) < section.indexOf(current.tag) ? "before" : "after";
  }

  /** 鍵盤排序：Alt+← 往前、Alt+→ 往後，只在畫面上同一排（同一區、同一類）裡移動。 */
  function moveByKey(event: React.KeyboardEvent, tag: string, items: string[], section: string[]) {
    if (!event.altKey || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
    event.preventDefault();
    const index = items.indexOf(tag);
    const neighbour = items[event.key === "ArrowLeft" ? index - 1 : index + 1];
    if (neighbour === undefined) return;
    refocus.current = tag;
    onMove(tag, event.key === "ArrowLeft" ? neighbour : anchorFor(section, neighbour, "after"));
  }

  const picks = (items: string[], section: string[], scope: string) => (
    <div className="picks">
      {items.map(tag => {
        // dragenter 和 dragover 都要表示「可以放這裡」：WebView2 的系統拖放可能只送 dragenter 就放下，
        // 依標準 dragenter 沒被接受時目標也不算數。
        const acceptDrop = (event: React.DragEvent) => {
          const side = dropSide(tag, scope, section);
          if (!side) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
          if (dropTarget?.tag !== tag || dropTarget.side !== side) setDropTarget({ tag, side });
        };
        const info = analysisByName.get(tag);
        const weight = weights[tag];
        const label = labelOf(tag) ?? info?.chinese_name ?? undefined;
        const warning =
          info?.status === "unknown"
            ? "查無此 Tag：可能已棄用、沒有貼文，或暫時無法連線 Danbooru。"
            : info?.status === "rare"
              ? `貼文數少於 ${analysis?.rare_threshold}，Danbooru 系模型可能不認得。`
              : "";
        const linked = tag in triggerLinks && !negativeTags.includes(tag);
        return (
          <span
            key={tag}
            className="pick"
            data-tag={tag}
            data-trigger={linked || undefined}
            data-status={info && info.status !== "ok" ? info.status : undefined}
            data-dragging={dragging?.tag === tag || undefined}
            data-drop={dropTarget?.tag === tag ? dropTarget.side : undefined}
            style={info ? ({ "--hue": groupHue(info.group, groups) } as React.CSSProperties) : undefined}
            draggable={items.length > 1}
            onDragStart={event => {
              event.dataTransfer.effectAllowed = "move";
              event.dataTransfer.setData("text/plain", tag);
              draggingRef.current = { tag, scope };
              setDragging({ tag, scope });
            }}
            onDragEnd={endDrag}
            onDragEnter={acceptDrop}
            onDragOver={acceptDrop}
            onDragLeave={event => {
              if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                setDropTarget(current => (current?.tag === tag ? null : current));
              }
            }}
            onDrop={event => {
              event.preventDefault();
              const side = dropSide(tag, scope, section);
              if (side && draggingRef.current) onMove(draggingRef.current.tag, anchorFor(section, tag, side));
              endDrag();
            }}
          >
            <button
              type="button"
              className="pick-name"
              title={[
                tag,
                warning,
                info?.post_count != null ? `${info.post_count.toLocaleString()} posts` : "",
                linked ? "由 LoRA 觸發詞連動：Prompt 裡照觸發詞原樣放在最前面，這裡不再重複；要加權就寫在觸發詞裡，例如 (blue hair:1.2)" : "",
                "點一下移除",
                items.length > 1 ? "拖曳或按 Alt+←/→ 調整順序" : "",
              ]
                .filter(Boolean)
                .join("\n")}
              aria-keyshortcuts={items.length > 1 ? "Alt+ArrowLeft Alt+ArrowRight" : undefined}
              onClick={() => onRemove(tag)}
              onKeyDown={event => moveByKey(event, tag, items, section)}
            >
              <span>{label ?? tag.replaceAll("_", " ")}</span>
              {label && <small>{tag}</small>}
              {info?.status === "unknown" && <em>查無</em>}
              {info?.status === "rare" && <em>冷門</em>}
              {linked && <i className="pick-trigger">觸發詞</i>}
              {weight !== undefined && !linked && <b className="pick-weight-badge">{weight}</b>}
            </button>
            <span className="pick-tools">
              {/* 連動的 Tag 在 Prompt 裡照觸發詞原樣輸出，這裡的權重不會生效，所以不給調；要加權就寫在觸發詞裡，例如 (blue hair:1.2)。 */}
              {!linked && (
                <>
                  <WeightControl tag={tag} weight={weight} onWeight={next => onWeight(tag, next)} />
                </>
              )}
              {canShowNext && (
                <button type="button" title="找接著可以選的 Tag" aria-label={`找與 ${tag} 相似的 Tag`} onClick={() => onShowNext(tag)}>
                  ≈
                </button>
              )}
              <button
                type="button"
                className="pick-favorite"
                title={favorites.has(tag) ? "已收藏；點一下取消" : "加入收藏（左側「我的收藏」）"}
                aria-label={`收藏 ${tag}`}
                aria-pressed={favorites.has(tag)}
                onClick={() => onFavorite(tag, !favorites.has(tag))}
              >
                {favorites.has(tag) ? "★" : "☆"}
              </button>
            </span>
          </span>
        );
      })}
    </div>
  );

  /** 依分類排列且知道分類（分析結果或點選時已知）時分組顯示，順序與分類排序複製的 Prompt 相同；否則照清單原順序。 */
  /** 開啟「依分類排列」且知道分類（分析結果或點選時已知）時分組顯示，順序與分類排序複製的 Prompt 相同；否則照清單原順序。 */
  const sectionRows = (items: string[], section: Section) => {
    const groupOfTag = (tag: string) => analysisByName.get(tag)?.group ?? groupOf(tag);
    if (!grouped || !items.some(tag => groupOfTag(tag) !== undefined)) return picks(items, items, section);
    return groupTags(items, groupOfTag, groups).map(({ key, tags: grouped }) => (
      <div className="tag-group" key={key ?? "pending"}>
        <h4 style={key ? ({ "--hue": groupHue(key, groups) } as React.CSSProperties) : undefined}>
          {key ? groupLabel(key, groups) : "分類中…"} <span>{grouped.length}</span>
        </h4>
        {picks(grouped, items, `${section}:${key ?? "pending"}`)}
      </div>
    ));
  };

  return (
    <>
      <div className="tag-items" ref={tagItems}>
        {tags.length > 1 && (
          <p className="order-hint">
            拖曳 Tag 可以調整順序，越前面的影響越大{grouped ? "（依分類排列時在同一類裡調整）" : ""}。
          </p>
        )}
        {tags.length ? (
          sectionRows(tags, "positive")
        ) : (
          <p className="hint">還沒有 Tag。在中間點一下 Tag 就會出現在這裡；點這裡的 Tag 可以移除。</p>
        )}
      </div>
      <h3 className="negative-title">
        負面 Tag <span>{negativeTags.length}</span>
      </h3>
      <div className="tag-items negative">
        {negativeTags.length ? (
          sectionRows(negativeTags, "negative")
        ) : (
          <p className="hint">不想出現的內容：在 Tag 上按右鍵（或按住 Shift 點擊、Shift+Enter），或把上方切到「負面」再點選。</p>
        )}
      </div>
    </>
  );
}
