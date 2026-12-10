import type { TagGroup } from "./types";

/** 每個分類的色相，依伺服器給的分類順序平均分配，讓相鄰分類顏色不同。 */
export function groupHue(key: string, groups: TagGroup[]): number {
  const index = groups.findIndex(group => group.key === key);
  return index < 0 ? 0 : Math.round((index * 360) / groups.length);
}

export function groupLabel(key: string | undefined, groups: TagGroup[]): string {
  return groups.find(group => group.key === key)?.label ?? "其他";
}

/** 結果中出現的分類與數量，依分類順序排列；沒有分類資料的項目算在「其他」。 */
export function groupCounts(items: Array<{ group?: string }>, groups: TagGroup[]): Array<[string, number]> {
  const counts = new Map<string, number>();
  for (const item of items) {
    const key = item.group ?? "other";
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const order = new Map(groups.map((group, index) => [group.key, index]));
  return [...counts].sort(([a], [b]) => (order.get(a) ?? groups.length) - (order.get(b) ?? groups.length));
}

/** 篩選中的分類若已不在結果裡（例如換了一批結果），就顯示全部，不會留下空白清單。 */
export function filterByGroup<T extends { group?: string }>(items: T[], filter: string | null): T[] {
  if (!filter || !items.some(item => (item.group ?? "other") === filter)) return items;
  return items.filter(item => (item.group ?? "other") === filter);
}

/**
 * 依分類分組清單中的 Tag：分類照伺服器順序（與分類排序複製的順序相同），同組內保留清單順序。
 * 還不知道分類的 Tag（剛加入、分析尚未更新）放在最後的 null 組。
 */
export function groupTags(
  tags: string[],
  groupOf: (tag: string) => string | undefined,
  groups: TagGroup[],
): Array<{ key: string | null; tags: string[] }> {
  const buckets = new Map<string | null, string[]>();
  for (const tag of tags) {
    const key = groupOf(tag) ?? null;
    buckets.set(key, [...(buckets.get(key) ?? []), tag]);
  }
  const order = new Map(groups.map((group, index) => [group.key, index]));
  const rank = (key: string | null) => (key === null ? groups.length + 1 : (order.get(key) ?? groups.length));
  return [...buckets].sort(([a], [b]) => rank(a) - rank(b)).map(([key, grouped]) => ({ key, tags: grouped }));
}
