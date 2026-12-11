/** 右側欄最窄與最寬：太窄放不下按鈕，太寬會把中間的 Tag 擠得太小。 */
export const TRAY_MIN = 280;
export const TRAY_MAX = 760;
/** 中間至少要留這麼寬（左側欄另計）。 */
const MIDDLE_MIN = 420;
const PREF = "trayWidth";

/** 把想要的寬度限制在可用範圍內；視窗很窄時寧可讓右側欄維持最窄。 */
export function clampTrayWidth(width: number, viewport: number, leftColumn: number): number {
  const roomy = Math.max(TRAY_MIN, Math.min(TRAY_MAX, viewport - leftColumn - MIDDLE_MIN));
  return Math.round(Math.min(roomy, Math.max(TRAY_MIN, width)));
}

/** 讀回上次拉的寬度；沒拉過或內容無效時是 null（用版面預設寬度）。 */
export function parseTrayWidth(stored: string | null): number | null {
  if (!stored) return null;
  const width = Number(stored);
  return Number.isFinite(width) && width > 0 ? width : null;
}

export { PREF as TRAY_WIDTH_PREF };
