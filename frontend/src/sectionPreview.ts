/** 大的分類頁一開始每段只列最常用的幾個 Tag，其餘按「顯示全部」再展開，畫面才不會一下子塞滿。 */

/** 一段一開始列出幾個：1440 px 寬的視窗大約三、四行。 */
export const PREVIEW_COUNT = 24;
/** 只會藏起這麼少時乾脆全列，免得為了兩三個 Tag 多一顆按鈕。 */
export const MIN_HIDDEN = 8;

/**
 * 一段要列出哪些 Tag。段落已經依使用次數由多到少排好，所以留前面的；
 * 已選或列為負面的 Tag 即使在後面也一定列出，才能在原本的位置看到它、再點一下移除。
 */
export function previewTags<T extends { name: string }>(
  items: T[],
  picked: (tag: string) => boolean,
  expanded: boolean,
): { shown: T[]; hidden: number } {
  if (expanded || items.length <= PREVIEW_COUNT + MIN_HIDDEN) return { shown: items, hidden: 0 };
  const shown = items.filter((item, index) => index < PREVIEW_COUNT || picked(item.name));
  return { shown, hidden: items.length - shown.length };
}

/** 只有這麼多時不需要「顯示全部／收起」。 */
export function canCollapse(count: number): boolean {
  return count > PREVIEW_COUNT + MIN_HIDDEN;
}
