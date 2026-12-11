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
