/**
 * 複製文字。瀏覽器只在安全連線（HTTPS 或 localhost）提供 navigator.clipboard，
 * 所以手機用 http://192.168.x.x 連進來時要改走舊方法；兩種都不行時回傳 false，由畫面改成讓使用者手動複製。
 */
export async function copyText(text: string): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // 被拒絕（例如沒有使用者操作）時再試舊方法。
    }
  }
  return legacyCopy(text);
}

function legacyCopy(text: string): boolean {
  const field = document.createElement("textarea");
  field.value = text;
  field.setAttribute("readonly", "");
  field.style.cssText = "position:fixed;inset-block-start:0;inset-inline-start:0;opacity:0;";
  document.body.append(field);
  field.select();
  field.setSelectionRange(0, text.length);
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    field.remove();
  }
}
