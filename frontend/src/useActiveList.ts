import { useRef, useState } from "react";
import { createSerialQueue, request } from "./api";
import { changed, emptyHistory, record, redo, undo, type History } from "./history";
import { moveBefore } from "./listOrder";
import { dropLinkedTerm, mergeTrigger } from "./trigger";
import type { ActiveList, Section, TriggerResult } from "./types";

type Options = {
  setMessage: (text: string) => void;
  attempt: (action: () => Promise<void>) => Promise<void>;
  /** 顯示用的名稱（有中文就用中文），寫進復原紀錄與訊息。 */
  nameOf: (tag: string) => string;
  /** 清空 Tag 時順手收起「接著可以選」。 */
  onClear: () => void;
  /** 加入一個 Tag 時（伺服器同時記下「最近用過」）。 */
  onAdded: (tag: string) => void;
};

/**
 * 作用中的清單：畫面先改，請求依序送出（只採用最後一個回應）；
 * 每一步都記下來，Ctrl+Z／Ctrl+Y 復原與重做（ADR 0017）。
 */
export function useActiveList({ setMessage, attempt, nameOf, onClear, onAdded }: Options) {
  const [list, setList] = useState<ActiveList>({ tags: [], negative_tags: [], weights: {}, trigger: "", trigger_links: {} });
  // 最新的清單（含還沒重新繪製的變更）：連點時每一步都從上一步的結果算起，復原紀錄也從這裡取「改之前」。
  const listRef = useRef<ActiveList>(list);
  // 復原／重做：只記作用中清單；換清單或從伺服器重新讀取時清空。
  const [history, setHistory] = useState<History>(emptyHistory);
  const historyRef = useRef<History>(emptyHistory);
  // 顯示在訊息列、旁邊附「復原」按鈕的訊息（清空之後）；清單再改過就不再顯示按鈕。
  const [undoMessage, setUndoMessage] = useState("");
  const listSequence = useRef(0);
  const [enqueueList] = useState(createSerialQueue);

  /** 換上新的清單：ref 立刻更新，畫面跟著重新繪製。 */
  function showList(next: ActiveList) {
    listRef.current = next;
    setList(next);
  }

  function setHistoryState(next: History) {
    historyRef.current = next;
    setHistory(next);
  }

  /** 記下一步（before 是改之前的清單）；key 相同的連續操作在短時間內併成一步。 */
  function recordStep(before: ActiveList, label: string, key?: string) {
    if (!changed(before, listRef.current)) return;
    setHistoryState(record(historyRef.current, before, label, Date.now(), key));
    setUndoMessage("");
  }

  /**
   * 從伺服器重新讀取作用中清單。label 有值時（匯入）把讀取前的清單記成可復原的一步；
   * 沒有時（換清單、還原備份、出錯）清空復原紀錄，因為那些紀錄屬於另一份清單或已不可信。
   */
  async function reloadActiveList(label?: string) {
    const before = listRef.current;
    const state = await request<ActiveList>("/api/tag-list/state");
    listSequence.current += 1;
    showList(state);
    if (label) recordStep(before, label);
    else {
      setHistoryState(emptyHistory);
      setUndoMessage("");
    }
  }

  /** 畫面已先改好後送出清單變更：依序送出，只採用最後一個請求的結果；失敗就改回伺服器上的清單。 */
  function sendList(call: () => Promise<ActiveList>) {
    const sequence = ++listSequence.current;
    void attempt(async () => {
      try {
        const state = await enqueueList(call);
        if (state && sequence === listSequence.current) showList(state);
      } catch (error) {
        await reloadActiveList().catch(() => undefined);
        throw error;
      }
    });
  }

  /**
   * 一次換掉整份清單（清空、復原、重做、改權重）：畫面先變，請求和其他清單變更一樣依序送出。
   * 給 rebase 時（改權重、清空），送出那一刻才依當時最新的清單算出內容，
   * 所以排在前面、還沒回來的變更（例如觸發詞連動選起的 Tag）不會被這次蓋掉。
   */
  function replaceList(next: ActiveList, rebase?: (current: ActiveList) => ActiveList) {
    showList(next);
    sendList(() => {
      const body = rebase ? rebase(listRef.current) : next;
      return request<ActiveList>("/api/tag-list/state", { method: "PUT", body: JSON.stringify(body) });
    });
  }

  /** 調整已選 Tag 的順序（同一區內）：移到 before 前面，null 是移到最後。 */
  function moveTag(tag: string, before: string | null) {
    const previous = listRef.current;
    showList({
      ...previous,
      tags: moveBefore(previous.tags, tag, before),
      negative_tags: moveBefore(previous.negative_tags, tag, before),
    });
    recordStep(previous, `調整「${nameOf(tag)}」的順序`);
    sendList(() =>
      request<ActiveList>("/api/tag-list/items/move", { method: "POST", body: JSON.stringify({ tag, before }) }),
    );
  }

  /** 設定一個 Tag 的權重（null 或 1 是還原）；連按＋／－會併成一步復原。 */
  function setWeight(tag: string, weight: number | null) {
    const previous = listRef.current;
    const withWeight = (current: ActiveList) => {
      const weights = { ...current.weights };
      if (weight === null || weight === 1) delete weights[tag];
      else weights[tag] = weight;
      return { ...current, weights };
    };
    replaceList(withWeight(previous), withWeight);
    recordStep(previous, `調整「${nameOf(tag)}」的權重`, `weight:${tag}`);
  }

  function clearList() {
    const previous = listRef.current;
    const count = previous.tags.length + previous.negative_tags.length;
    if (!count) return;
    const text = `已清空 ${count} 個 Tag，可以重新開始選了。`;
    onClear();
    // 觸發詞和前綴一樣屬於這份清單的設定，清空 Tag 時留著。
    const cleared = (current: ActiveList) => ({ ...current, tags: [], negative_tags: [], weights: {} });
    replaceList(cleared(previous), cleared);
    recordStep(previous, `清空 ${count} 個 Tag`);
    setMessage(text);
    setUndoMessage(text);
  }

  /**
   * 存 LoRA 觸發詞（ADR 0018）：文字先顯示，伺服器再把裡面是 Tag 的詞連動選起來或取消。
   * 和其他清單變更排同一個佇列，也記成可以復原的一步（連續修改併成一步）。
   */
  function setTrigger(text: string) {
    const previous = listRef.current;
    const clean = text.trim();
    if (clean === previous.trigger) return;
    showList({ ...previous, trigger: clean });
    recordStep(previous, "修改觸發詞", "trigger");
    const sequence = ++listSequence.current;
    void attempt(async () => {
      let result: TriggerResult | undefined;
      try {
        result = await enqueueList(async () => {
          const response = await request<TriggerResult>("/api/tag-list/trigger", {
            method: "PUT",
            body: JSON.stringify({ text: clean }),
          });
          const { unmatched: _unmatched, linking_failed: _failed, ...saved } = response;
          // 在佇列裡就更新，排在後面的變更（改權重、清空）送出時才看得到連動選起的 Tag。
          // 等回應時又改了別的，就只把觸發詞造成的變化併進去。
          showList(
            sequence === listSequence.current ? saved : mergeTrigger(listRef.current, previous.trigger_links, saved),
          );
          return response;
        });
      } catch (error) {
        await reloadActiveList().catch(() => undefined);
        throw error;
      }
      if (!result) return;
      const { unmatched, linking_failed, ...state } = result;
      if (linking_failed) {
        setMessage("觸發詞已儲存，但現在查不到 Tag 資料庫，這次沒有連動選取；之後再改一次觸發詞就會重新比對。");
        return;
      }
      const added = state.tags.filter(tag => !previous.tags.includes(tag));
      const removed = previous.tags.filter(tag => !state.tags.includes(tag));
      const parts = [
        added.length ? `自動選起 ${added.map(nameOf).join("、")}` : "",
        removed.length ? `取消 ${removed.map(nameOf).join("、")}` : "",
      ].filter(Boolean);
      const verbatim = unmatched.length ? `「${unmatched.join("、")}」不是資料庫裡的 Tag，會照原樣輸出。` : "";
      const text = `觸發詞已更新${parts.length ? "：" + parts.join("；") : ""}。${verbatim}`;
      setMessage(text);
      if (added.length || removed.length) setUndoMessage(text);
    });
  }

  function undoStep() {
    const step = undo(historyRef.current, listRef.current, Date.now());
    if (!step) return;
    setHistoryState(step.history);
    setUndoMessage("");
    replaceList(step.list);
    setMessage(`已復原：${step.label}。按 Ctrl+Y 可以重做。`);
  }

  function redoStep() {
    const step = redo(historyRef.current, listRef.current, Date.now());
    if (!step) return;
    setHistoryState(step.history);
    setUndoMessage("");
    replaceList(step.list);
    setMessage(`已重做：${step.label}。`);
  }

  const stateOf = (tag: string): Section | null =>
    list.tags.includes(tag) ? "positive" : list.negative_tags.includes(tag) ? "negative" : null;

  /** 加入或移除一個 Tag：畫面先變，請求依序送出（伺服器一次完成，連點也不會互相覆蓋）。 */
  function changeList(tag: string, action: "remove" | Section) {
    const previous = listRef.current;
    const tags = previous.tags.filter(item => item !== tag);
    const negative = previous.negative_tags.filter(item => item !== tag);
    const weights = { ...previous.weights };
    if (action === "remove") delete weights[tag];
    if (action === "positive") tags.push(tag);
    if (action === "negative") negative.push(tag);
    // 拿掉連動的 Tag 時，它在觸發詞裡的詞也一起拿掉；只有從正向拿掉才算，移到負面時連動維持原樣。
    const dropped = action === "remove" && previous.tags.includes(tag) ? dropLinkedTerm(previous, tag) : {};
    showList({ ...previous, tags, negative_tags: negative, weights, ...dropped });
    recordStep(
      previous,
      action === "remove" ? `移除「${nameOf(tag)}」` : `加入${action === "negative" ? "負面" : ""}「${nameOf(tag)}」`,
    );
    if (action !== "remove") onAdded(tag);
    sendList(() =>
      action === "remove"
        ? request<ActiveList>("/api/tag-list/items/remove", { method: "POST", body: JSON.stringify({ tag }) })
        : request<ActiveList>("/api/tag-list/items", { method: "POST", body: JSON.stringify({ tag, section: action }) }),
    );
  }

  return {
    list,
    history,
    undoMessage,
    enqueueList,
    stateOf,
    reloadActiveList,
    changeList,
    moveTag,
    setWeight,
    clearList,
    setTrigger,
    undoStep,
    redoStep,
  };
}
