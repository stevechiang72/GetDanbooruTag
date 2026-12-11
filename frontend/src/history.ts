/**
 * 作用中清單的復原／重做紀錄（Ctrl+Z、Ctrl+Y）：每一步記下「改之前」的整份清單（兩區、順序與權重），
 * 復原時把那份清單整個送回伺服器。純函式，不改動傳入的紀錄。
 */
import type { ActiveList } from "./types";

export type HistoryEntry = {
  /** 這一步之前（復原用）或之後（重做用）的整份清單。 */
  list: ActiveList;
  /** 顯示給使用者的說明，例如「加入 smile」。 */
  label: string;
  /** 同一個 key 在 MERGE_WINDOW 內連續發生時併成一步（例如連按權重＋）。 */
  key?: string;
  at: number;
};

export type History = { undo: HistoryEntry[]; redo: HistoryEntry[] };

export const HISTORY_LIMIT = 50;
export const MERGE_WINDOW = 1500;

export const emptyHistory: History = { undo: [], redo: [] };

function sameList(a: ActiveList, b: ActiveList): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** 記下一步：before 是改之前的清單。新的一步會清掉可以重做的紀錄。 */
export function record(history: History, before: ActiveList, label: string, now: number, key?: string): History {
  const last = history.undo.at(-1);
  if (key && last?.key === key && now - last.at < MERGE_WINDOW) {
    // 併進上一步：保留最早的「改之前」，只更新時間，所以一次復原就回到連按之前。
    return { undo: [...history.undo.slice(0, -1), { ...last, at: now }], redo: [] };
  }
  const undo = [...history.undo, { list: before, label, key, at: now }].slice(-HISTORY_LIMIT);
  return { undo, redo: [] };
}

/** 復原一步：回傳要換上的清單與新的紀錄；沒有可復原的就回傳 null。目前的清單移到重做紀錄。 */
export function undo(history: History, current: ActiveList, now: number): { list: ActiveList; label: string; history: History } | null {
  const entry = history.undo.at(-1);
  if (!entry) return null;
  return {
    list: entry.list,
    label: entry.label,
    history: { undo: history.undo.slice(0, -1), redo: [...history.redo, { list: current, label: entry.label, at: now }] },
  };
}

/** 重做一步：與 undo 相反。 */
export function redo(history: History, current: ActiveList, now: number): { list: ActiveList; label: string; history: History } | null {
  const entry = history.redo.at(-1);
  if (!entry) return null;
  return {
    list: entry.list,
    label: entry.label,
    history: { undo: [...history.undo, { list: current, label: entry.label, at: now }], redo: history.redo.slice(0, -1) },
  };
}

/** 一步如果沒有改到清單（例如移到原位置），就不必記。 */
export function changed(before: ActiveList, after: ActiveList): boolean {
  return !sameList(before, after);
}
