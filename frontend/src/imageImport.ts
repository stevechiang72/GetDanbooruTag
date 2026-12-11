import type { Section } from "./types";

/** 伺服器對一張 PNG 的回覆（POST /api/tag-list/import-image）。 */
export type ImageImport = {
  source: "comfyui" | "a1111";
  added: Record<Section, string[]>;
  weights: Record<string, number>;
  skipped: string[];
  tags: string[];
  negative_tags: string[];
};

/** 一張圖片的結果：成功時是伺服器回覆，失敗時是錯誤訊息（例如沒有內嵌提示詞）。 */
export type ImageOutcome = { file: string } & ({ data: ImageImport } | { error: string });

const list = (items: string[], limit = 5) => items.slice(0, limit).join("、") + (items.length > limit ? "…" : "");

/** 一次匯入一或多張圖片後的訊息：加了幾個、略過哪些詞、哪幾張讀不到。 */
export function importSummary(outcomes: ImageOutcome[]): string {
  const done = outcomes.flatMap(outcome => ("data" in outcome ? [outcome.data] : []));
  const failed = outcomes.flatMap(outcome => ("error" in outcome ? [outcome] : []));
  const positive = new Set(done.flatMap(data => data.added.positive)).size;
  const negative = new Set(done.flatMap(data => data.added.negative)).size;
  const skipped = [...new Set(done.flatMap(data => data.skipped))];
  const skippedText = skipped.length ? `，略過 ${skipped.length} 個查不到的詞（${list(skipped)}）` : "";
  if (outcomes.length === 1 && done.length === 1) {
    const source = done[0].source === "comfyui" ? " ComfyUI" : " A1111";
    return `已從${source} 圖片匯入：正向 +${positive}、負面 +${negative}${skippedText}。`;
  }
  if (outcomes.length === 1) return `「${failed[0].file}」：${failed[0].error}`;
  const failedText = failed.length
    ? `；${failed.length} 張讀不到提示詞（${list(failed.map(item => item.file), 3)}）`
    : "";
  if (!done.length) return `${outcomes.length} 張圖片都讀不到提示詞（${list(failed.map(item => item.file), 3)}）。`;
  return `已從 ${done.length} 張圖片合併匯入：正向 +${positive}、負面 +${negative}${skippedText}${failedText}。`;
}
