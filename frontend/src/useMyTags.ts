import { useMemo, useRef, useState } from "react";
import { createSerialQueue, request } from "./api";
import type { MyTags } from "./types";

/** 最近用過與收藏（ADR 0016）：收藏的變更畫面先改，請求依序送出。 */
export function useMyTags(attempt: (action: () => Promise<void>) => Promise<void>) {
  const [myTags, setMyTags] = useState<MyTags>({ recent: [], favorites: [], recent_limit: 0 });
  const [enqueueFavorite] = useState(createSerialQueue);
  const favoriteSequence = useRef(0);
  const favoriteSet = useMemo(() => new Set(myTags.favorites), [myTags.favorites]);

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

  /** 伺服器在加入時記下「最近用過」；左側的數量跟著更新，已打開的「最近用過」頁不動。 */
  function markRecent(tag: string) {
    setMyTags(current => ({
      ...current,
      recent: [tag, ...current.recent.filter(item => item !== tag)].slice(0, current.recent_limit || undefined),
    }));
  }

  return { myTags, setMyTags, favoriteSet, setFavorite, markRecent };
}
