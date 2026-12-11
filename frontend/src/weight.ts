/** 每個 Tag 的權重：範圍和伺服器相同（0.1～2），1 代表不加權。 */
export const WEIGHT_STEP = 0.1;
export const WEIGHT_MIN = 0.1;
export const WEIGHT_MAX = 2;

/** 權重；null 是不加權（等於 1，清單裡不記）。 */
export type Weight = number | null;

/** 解析輸入的結果：看不懂的文字是 invalid，不是權重。 */
export type ParsedWeight = { valid: true; weight: Weight } | { valid: false };

const round2 = (value: number) => Math.round(value * 100) / 100;

function clampWeight(value: number): Weight {
  const clamped = round2(Math.min(WEIGHT_MAX, Math.max(WEIGHT_MIN, value)));
  return clamped === 1 ? null : clamped;
}

/** 輸入的文字變成權重：空白或 1 是不加權，超出範圍就夾在範圍內，全形的「，」「。」也當小數點。 */
export function parseWeight(text: string): ParsedWeight {
  const trimmed = text.trim().replace("，", ".").replace("。", ".");
  if (!trimmed) return { valid: true, weight: null };
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value <= 0) return { valid: false };
  return { valid: true, weight: clampWeight(value) };
}

/** 依 0.1 一格往上或往下；回到 1 時是不加權。 */
export function stepWeight(current: number | undefined, steps: number): Weight {
  return clampWeight((current ?? 1) + steps * WEIGHT_STEP);
}

/** 滾輪捲多少算一格：一般滑鼠一格約 100px；觸控板一次滑動會送出許多小量，累積到這麼多才算一格。 */
export const WHEEL_STEP_PIXELS = 100;
const LINE_PIXELS = 40;
const PAGE_PIXELS = 800;

/**
 * 把一次滾輪事件加進累積量，回傳要調幾格（往上捲是正）與剩下的累積量。
 * deltaMode 0 是像素、1 是行、2 是頁（WheelEvent 的定義）。
 */
export function wheelSteps(pending: number, deltaY: number, deltaMode: number): { steps: number; pending: number } {
  const pixels = deltaY * (deltaMode === 1 ? LINE_PIXELS : deltaMode === 2 ? PAGE_PIXELS : 1);
  const total = pending - pixels;
  const steps = Math.trunc(total / WHEEL_STEP_PIXELS);
  return { steps, pending: total - steps * WHEEL_STEP_PIXELS };
}
