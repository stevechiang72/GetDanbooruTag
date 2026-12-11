import { groupHue, groupLabel } from "./groups";
import type { Shelf, TagGroup } from "./types";

/** 目前在看的位置：所有常用 Tag、最近用過、我的收藏、某分類的常用 Tag，或一個 Danbooru Tag 群組頁。 */
export type Place =
  | { kind: "home" }
  | { kind: "recent" }
  | { kind: "favorites" }
  | { kind: "curated"; group: string }
  | { kind: "page"; id: string; label: string };

export function samePlace(a: Place, b: Place): boolean {
  if (a.kind !== b.kind) return false;
  if (a.kind === "curated" && b.kind === "curated") return a.group === b.group;
  if (a.kind === "page" && b.kind === "page") return a.id === b.id;
  return true;
}

type Props = {
  shelves: Shelf[];
  groups: TagGroup[];
  ready: boolean;
  place: Place | null;
  /** 最近用過與收藏的數量。 */
  counts: { recent: number; favorites: number };
  onPick: (place: Place) => void;
};

/** 左側書架：一個分類展開後列出它的常用 Tag 與 Danbooru 的 Tag 群組頁，點一下就在中間列出全部 Tag。 */
export function BrowserNav({ shelves, groups, ready, place, counts, onPick }: Props) {
  const current = (candidate: Place) => (place && samePlace(place, candidate) ? "page" : undefined);
  const home: Place = { kind: "home" };
  const recent: Place = { kind: "recent" };
  const favorites: Place = { kind: "favorites" };
  return (
    <nav className="shelves" aria-label="Tag 分類">
      <button type="button" className="shelf-home" aria-current={current(home)} onClick={() => onPick(home)}>
        常用 Tag 總覽
      </button>
      <div className="shelf-mine">
        <button type="button" className="shelf-home" aria-current={current(recent)} onClick={() => onPick(recent)}>
          最近用過 <small>{counts.recent}</small>
        </button>
        <button type="button" className="shelf-home" aria-current={current(favorites)} onClick={() => onPick(favorites)}>
          ★ 我的收藏 <small>{counts.favorites}</small>
        </button>
      </div>
      {shelves.map(shelf => {
        const open = Boolean(
          place &&
            ((place.kind === "curated" && shelf.curated.includes(place.group)) ||
              (place.kind === "page" && shelf.pages.some(page => page.id === place.id))),
        );
        return (
          <details
            key={shelf.key}
            open={open || undefined}
            style={{ "--hue": groupHue(shelf.group, groups) } as React.CSSProperties}
          >
            <summary>{shelf.label}</summary>
            <ul>
              {shelf.curated.map(group => {
                const target: Place = { kind: "curated", group };
                return (
                  <li key={`curated-${group}`}>
                    <button type="button" aria-current={current(target)} onClick={() => onPick(target)}>
                      常用{shelf.curated.length > 1 ? `・${groupLabel(group, groups)}` : ""}
                    </button>
                  </li>
                );
              })}
              {shelf.pages.map(page => {
                const target: Place = { kind: "page", id: page.id, label: page.label };
                return (
                  <li key={page.id}>
                    <button type="button" aria-current={current(target)} onClick={() => onPick(target)}>
                      {page.label} <small>{page.count}</small>
                    </button>
                  </li>
                );
              })}
            </ul>
          </details>
        );
      })}
      {!ready && (
        <p className="hint">本機 Tag 資料庫下載完成後，這裡會多出 Danbooru 的 Tag 群組（髮型、服裝、姿勢……共約八千個 Tag）。</p>
      )}
      {groups.length > 0 && (
        <details className="hue-legend">
          <summary>顏色代表的分類</summary>
          {/* Tag 的底色依分類而定；這裡把每個顏色對應的分類列出來。 */}
          <ul aria-label="分類與顏色">
            {groups.map(group => (
              <li key={group.key} style={{ "--hue": groupHue(group.key, groups) } as React.CSSProperties}>
                {group.label}
              </li>
            ))}
          </ul>
        </details>
      )}
    </nav>
  );
}
