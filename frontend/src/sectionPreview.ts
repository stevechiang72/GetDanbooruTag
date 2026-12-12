/** 大的分類頁一開始每段只列最常用的幾個 Tag，其餘按「顯示全部」再展開，畫面才不會一下子塞滿。 */

/** 一頁一開始大約列這麼多個，平均分給每一段。 */
export const PAGE_BUDGET = 96;
/** 每段至少列幾個、最多列幾個（1440 px 寬的視窗一行大約 7、8 個）。 */
export const MIN_PER_SECTION = 6;
export const MAX_PER_SECTION = 24;
/** 段落多到這個數目以上，頁首列出段落目錄，點了直接跳過去。 */
export const INDEX_FROM_SECTIONS = 8;

/** 這頁每段一開始列幾個：段落越多，每段列得越少。 */
export function previewCount(sections: number): number {
  return Math.max(MIN_PER_SECTION, Math.min(MAX_PER_SECTION, Math.floor(PAGE_BUDGET / Math.max(1, sections))));
}

/** 只會藏起這麼少時乾脆全列，免得為了兩三個 Tag 多一顆按鈕。 */
function fewHidden(count: number): number {
  return Math.max(3, Math.floor(count / 3));
}

/** 這一段需不需要「顯示全部／收起」。 */
export function canCollapse(items: number, sections: number): boolean {
  const count = previewCount(sections);
  return items > count + fewHidden(count);
}

/**
 * 一段要列出哪些 Tag。段落已經依使用次數由多到少排好，所以留前面的；
 * 已選或列為負面的 Tag 即使在後面也一定列出，才能在原本的位置看到它、再點一下移除。
 */
export function previewTags<T extends { name: string }>(
  items: T[],
  picked: (tag: string) => boolean,
  expanded: boolean,
  sections: number,
): { shown: T[]; hidden: number } {
  if (expanded || !canCollapse(items.length, sections)) return { shown: items, hidden: 0 };
  const count = previewCount(sections);
  const shown = items.filter((item, index) => index < count || picked(item.name));
  return { shown, hidden: items.length - shown.length };
}

/** 展開或收起一段：回傳新的集合，不動原本的。 */
export function toggleExpanded(expanded: ReadonlySet<string>, key: string): ReadonlySet<string> {
  const next = new Set(expanded);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  return next;
}
