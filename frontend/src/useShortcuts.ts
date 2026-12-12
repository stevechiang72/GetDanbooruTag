import { useEffect } from "react";

type Options = {
  /** 設定視窗開著時不動清單。 */
  paused: boolean;
  focusSearch: () => void;
  undo: () => void;
  redo: () => void;
};

/**
 * 「/」：不在打字時，隨時跳到搜尋框。Ctrl+Z 復原、Ctrl+Y 或 Ctrl+Shift+Z 重做。
 * 正在輸入文字時兩者都留給輸入框。
 */
export function useShortcuts({ paused, focusSearch, undo, redo }: Options) {
  // 刻意不給依賴陣列：每次繪製都換上最新的 undo／redo 與狀態，避免舊的函式留在監聽器裡。
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (paused) return;
      // 只讓給真的在打字的欄位；點過的核取方塊、單選鈕、下拉選單沒有自己的復原，Ctrl+Z 照樣復原清單。
      const target = event.target as HTMLElement | null;
      const typing =
        target instanceof HTMLTextAreaElement ||
        target?.isContentEditable ||
        (target instanceof HTMLInputElement && !["checkbox", "radio", "file", "button", "submit", "range", "color"].includes(target.type));
      // 權重欄沒有打到一半的內容時（data-list-shortcuts）把 Ctrl+Z／Ctrl+Y 讓給清單（WeightControl.tsx）。
      const listShortcuts = target?.dataset.listShortcuts !== undefined && (event.ctrlKey || event.metaKey);
      if (typing && !listShortcuts) return;
      if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        focusSearch();
        return;
      }
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) {
        event.preventDefault();
        undo();
      } else if (key === "y" || (key === "z" && event.shiftKey)) {
        event.preventDefault();
        redo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
}
