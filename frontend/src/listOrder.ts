/**
 * 已選 Tag 的排序（拖曳或 Alt+←/→）。規則與伺服器的 move_tag 相同：
 * 把 tag 移到 before 前面，before 為 null 時移到最後；tag 或 before 不在清單裡、或兩者相同時不變。
 */
export function moveBefore(items: string[], tag: string, before: string | null): string[] {
  if (!items.includes(tag) || before === tag || (before !== null && !items.includes(before))) return items;
  const rest = items.filter(item => item !== tag);
  const index = before === null ? rest.length : rest.indexOf(before);
  return [...rest.slice(0, index), tag, ...rest.slice(index)];
}

/**
 * 放到 target 的前面或後面時要傳給伺服器的 before。items 是整個區段的順序：
 * 依分類排列時畫面只顯示同一類，放在某顆「後面」就是排在它在整個區段裡的下一顆前面。
 */
export function anchorFor(items: string[], target: string, side: "before" | "after"): string | null {
  if (side === "before") return target;
  return items[items.indexOf(target) + 1] ?? null;
}
