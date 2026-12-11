/** 每個 Tag 的權重：範圍和伺服器相同（0.1～2），1 代表不加權。 */
export const WEIGHT_STEP = 0.1;
export const WEIGHT_MIN = 0.1;
export const WEIGHT_MAX = 2;

const round2 = (value: number) => Math.round(value * 100) / 100;

/** 輸入的文字變成權重：空白或 1 是不加權（null），超出範圍就夾在範圍內，看不懂的回傳 undefined。 */
export function parseWeight(text: string): number | null | undefined {
  const trimmed = text.trim().replace("，", ".").replace("。", ".");
  if (!trimmed) return null;
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value <= 0) return undefined;
  const clamped = round2(Math.min(WEIGHT_MAX, Math.max(WEIGHT_MIN, value)));
  return clamped === 1 ? null : clamped;
}

/** 依 0.1 一格往上或往下；回到 1 時是不加權（null）。 */
export function stepWeight(current: number | undefined, steps: number): number | null {
  const next = round2(Math.min(WEIGHT_MAX, Math.max(WEIGHT_MIN, (current ?? 1) + steps * WEIGHT_STEP)));
  return next === 1 ? null : next;
}
