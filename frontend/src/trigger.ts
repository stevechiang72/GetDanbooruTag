import type { ActiveList } from "./types";

/**
 * 把觸發詞存檔的結果（ADR 0018）併進畫面上較新的清單：在等回應時使用者可能又改了別的（權重、加 Tag），
 * 所以不能整份換掉，只套用觸發詞造成的變化：新連動選起來的 Tag 加到正向最後、被取消的拿掉、連動換成新的。
 */
export function mergeTrigger(current: ActiveList, previousLinks: Record<string, boolean>, saved: ActiveList): ActiveList {
  const links = saved.trigger_links;
  const removed = new Set(
    Object.keys(previousLinks).filter(tag => previousLinks[tag] && !(tag in links) && !saved.tags.includes(tag)),
  );
  const present = new Set([...current.tags, ...current.negative_tags]);
  const added = saved.tags.filter(tag => links[tag] && !previousLinks[tag] && !present.has(tag));
  const weights = { ...current.weights };
  for (const tag of removed) delete weights[tag];
  return {
    ...current,
    tags: [...current.tags.filter(tag => !removed.has(tag)), ...added],
    negative_tags: current.negative_tags.filter(tag => !removed.has(tag)),
    weights,
    trigger: saved.trigger,
    trigger_links: links,
  };
}

/** 套用 LoRA 預設時要加上的詞：preset 裡以逗號分隔、current 還沒有的詞（照 preset 的順序）。 */
export function addedTerms(current: string, preset: string): string[] {
  const split = (text: string) => text.split(",").map(term => term.trim()).filter(Boolean);
  const present = new Set(split(current));
  return [...new Set(split(preset))].filter(term => !present.has(term));
}
