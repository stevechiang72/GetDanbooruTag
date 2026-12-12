import { useRef, useState } from "react";
import type { Place } from "./BrowserNav";
import { isAbort, replaceAbort, request } from "./api";
import { mergeLocalizations, type LocalizationsPayload, type PagePayload, type SearchPayload } from "./appTypes";
import { groupLabel, groupTags } from "./groups";
import type { Candidate, ChipSection, TagGroup } from "./types";

type Options = {
  groups: TagGroup[];
  remember: (items: Candidate[]) => void;
  fillMissingChinese: (
    pending: string[],
    isCurrent: () => boolean,
    apply: (localized: LocalizationsPayload["localizations"]) => void,
  ) => Promise<void>;
  setMessage: (text: string) => void;
  /** 打開分類頁時先收起搜尋結果。 */
  onOpen: () => void;
};

/** 中間欄正在看的分類頁（常用、最近、收藏、Tag 群組頁）；新打開的頁取代還沒讀完的前一頁。 */
export function usePlace({ groups, remember, fillMissingChinese, setMessage, onOpen }: Options) {
  const [place, setPlace] = useState<Place | null>(null);
  const [content, setContent] = useState<ChipSection[]>([]);
  const [loadingPlace, setLoadingPlace] = useState(false);
  // 「我的收藏」頁的整理模式（點一下取消或加回收藏）。
  const [editingFavorites, setEditingFavorites] = useState(false);
  const placeSequence = useRef(0);
  const placeAbort = useRef<AbortController | null>(null);

  async function openPlace(target: Place) {
    const sequence = ++placeSequence.current;
    const signal = replaceAbort(placeAbort);
    setPlace(target);
    onOpen();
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

  return { place, content, setContent, loadingPlace, editingFavorites, setEditingFavorites, openPlace };
}
