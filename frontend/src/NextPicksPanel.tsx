import type { NextPicks } from "./appTypes";
import { ChipGrid } from "./TagChip";
import type { Candidate, Section, TagGroup } from "./types";

type Props = {
  next: NextPicks;
  groups: TagGroup[];
  /** 本機的相似 Tag 已經可以用。 */
  similarReady: boolean;
  /** 完全離線時沒有「常一起出現」（那是 Danbooru 的即時統計）。 */
  offline: boolean;
  labelOf: (tag: string) => string | undefined;
  stateOf: (tag: string) => Section | null;
  onToggle: (item: Candidate, section?: Section) => void;
  favorites: Set<string>;
  onFavorite: (tag: string, favorite: boolean) => void;
  onKind: (base: string, kind: NextPicks["kind"]) => void;
  onClose: () => void;
};

/** 最下方「接著可以選」：剛選的 Tag 的相似 Tag 或常一起出現的 Tag。 */
export function NextPicksPanel({
  next,
  groups,
  similarReady,
  offline,
  labelOf,
  stateOf,
  onToggle,
  favorites,
  onFavorite,
  onKind,
  onClose,
}: Props) {
  return (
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
            disabled={!similarReady}
            title={similarReady ? undefined : "本機 Tag 資料庫下載完成後才能使用"}
            onClick={() => onKind(next.base, "similar")}
          >
            相似
          </button>
          {!offline && (
            <button type="button" aria-pressed={next.kind === "related"} onClick={() => onKind(next.base, "related")}>
              常一起出現
            </button>
          )}
        </div>
        <button type="button" className="dismiss" aria-label="關閉「接著可以選」" onClick={onClose}>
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
          onToggle={onToggle}
          favorites={favorites}
          onFavorite={onFavorite}
        />
      ) : (
        <p className="hint">沒有找到；換一個 Tag 試試。</p>
      )}
    </section>
  );
}
