/**
 * 搜尋結果的鍵盤選取（↑↓）：游標留在搜尋框，選到的 Tag 以名稱記住，
 * 所以補上中文或結果重新繪製時不會跳到別的 Tag。到頭或到尾會繞回另一端。
 */
export function stepActive(names: string[], current: string | null, delta: 1 | -1): string | null {
  if (!names.length) return null;
  const index = current === null ? -1 : names.indexOf(current);
  if (index < 0) return delta === 1 ? names[0] : names[names.length - 1];
  return names[(index + delta + names.length) % names.length];
}

/** 按住 Shift 點選（或 Shift+Enter）就是放進負面，和右鍵一樣；沒按 Shift 時照目前的點選模式。 */
export function sectionFromKeys(event: { shiftKey: boolean }): "negative" | undefined {
  return event.shiftKey ? "negative" : undefined;
}

/** 提示文字裡「放進負面」的各種做法，所有提示共用，改一處就好。 */
/** 長按是給沒有右鍵與 Shift 的觸控螢幕。 */
export const NEGATIVE_PICK_HINT = "右鍵、Shift+點擊或長按";

