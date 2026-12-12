import type { Candidate, ChipSection, Provider } from "./types";

export type SearchPayload = {
  candidates: Candidate[];
  localization_pending: string[];
};

export type PagePayload = { id: string; label: string; sections: ChipSection[]; localization_pending: string[] };

export type LocalizationsPayload = {
  localizations: Array<{
    name: string;
    chinese_name: string;
    description: string;
    localization_source: "cache" | "ai_inference";
  }>;
  missing_tags: string[];
  provider: Provider;
  localization_warning?: string | null;
};

/** 中間顯示搜尋類結果時的內容；null 表示顯示左側選到的分類。 */
export type Results = { kind: "suggest" | "search" | "describe"; query: string; items: Candidate[] };

/** 最下方「接著可以選」：剛選的 Tag 的相似 Tag（本機）或常一起出現的 Tag（Danbooru，連線時）。 */
export type NextPicks = { base: string; kind: "similar" | "related"; items: Candidate[]; loading: boolean };

/** 把剛翻好的中文名稱與說明併進清單裡同名的 Tag。 */
export function mergeLocalizations<T extends Candidate>(items: T[], localized: LocalizationsPayload["localizations"]): T[] {
  if (!localized.length) return items;
  const byName = new Map(localized.map(item => [item.name, item]));
  return items.map(item => {
    const translation = byName.get(item.name);
    return translation ? { ...item, ...translation } : item;
  });
}

export function chunks<T>(items: T[], size: number): T[][] {
  const result: T[][] = [];
  for (let start = 0; start < items.length; start += size) result.push(items.slice(start, start + size));
  return result;
}
