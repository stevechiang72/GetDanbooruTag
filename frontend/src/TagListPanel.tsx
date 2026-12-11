import { useEffect, useRef, useState } from "react";
import { readPref, request, writePref } from "./api";
import { groupHue, groupLabel, groupTags } from "./groups";
import { anchorFor } from "./listOrder";
import { compactCount } from "./TagChip";
import { copyName } from "./listName";
import { addedTerms } from "./trigger";
import { importSummary, type ImageImport, type ImageOutcome } from "./imageImport";
import type { Section, TagGroup } from "./types";

type TagListInfo = { id: number; name: string; count: number };

type TagLists = { lists: TagListInfo[]; active_id: number };

/** 拖曳中的 Tag 與它能放的範圍（同一區；依分類排列時再限同一類）。 */
type Dragging = { tag: string; scope: string };

type DropTarget = { tag: string; side: "before" | "after" };

type NameEditor = { mode: "create" | "rename" | "duplicate" | "preset" | "lora"; name: string };

/** 常用 LoRA 的觸發詞（ADR 0021）。 */
type LoraPreset = { name: string; text: string };

type TagAnalysis = {
  name: string;
  section: Section;
  category: string | null;
  group: string;
  post_count: number | null;
  status: "ok" | "rare" | "unknown";
  chinese_name?: string | null;
};

type Analysis = {
  tags: TagAnalysis[];
  conflicts: Array<{ tags: string[]; reason: string }>;
  rare_threshold: number;
};

type PromptOptions = {
  escapeParentheses: boolean;
  spaces: boolean;
  group: boolean;
  groupWeight: string;
  prefix: string;
  suffix: string;
  negativePrefix: string;
  negativeSuffix: string;
};

type Preset = {
  name: string;
  options: {
    escape_parentheses: boolean;
    spaces: boolean;
    group: boolean;
    group_weight: number | null;
    prefix: string;
    suffix: string;
    negative_prefix: string;
    negative_suffix: string;
  };
};

type Props = {
  groups: TagGroup[];
  tags: string[];
  negativeTags: string[];
  weights: Record<string, number>;
  /** 中間的 Tag 被點選時加入哪一區。 */
  mode: Section;
  onMode: (mode: Section) => void;
  /** 已知的中文名稱（搜尋或瀏覽時看過的 Tag）。 */
  labelOf: (tag: string) => string | undefined;
  /** 已知的分類（在中間點選時就知道），分析結果回來前先用它分組，Tag 才不會先落在「分類中…」再跳走。 */
  groupOf: (tag: string) => string | undefined;
  onRemove: (tag: string) => void;
  /** 清空正向與負面 Tag 重新開始（可以從訊息列復原）。 */
  onClear: () => void;
  /** 在同一區內把 tag 移到 before 前面（null 是移到最後）。 */
  onMove: (tag: string, before: string | null) => void;
  onShowNext: (tag: string) => void;
  canShowNext: boolean;
  /** 收藏的 Tag（ADR 0016）與切換收藏。 */
  favorites: Set<string>;
  onFavorite: (tag: string, favorite: boolean) => void;
  /** 設定一個 Tag 的權重（null 是還原為 1）；和其他清單變更一起依序送出，也能復原。 */
  onWeight: (tag: string, weight: number | null) => void;
  /** LoRA 觸發詞（ADR 0018）、它連動的 Tag，以及儲存（停止輸入、Enter 或離開欄位時）。 */
  trigger: string;
  triggerLinks: Record<string, boolean>;
  onTrigger: (text: string) => void;
  /** 下一步可以復原／重做的說明；沒有時是 null。 */
  canUndo: string | null;
  canRedo: string | null;
  onUndo: () => void;
  onRedo: () => void;
  /** 從伺服器重新讀取作用中清單；給 label 時（匯入）讀取前的清單記成可復原的一步。 */
  reload: (label?: string) => Promise<void>;
  /** 等前面送出的清單變更都完成才執行（預覽要反映伺服器上已存好的清單）；isCurrent 為 false 時略過。 */
  afterListChanges: <T>(task: () => Promise<T>, isCurrent: () => boolean) => Promise<T | undefined>;
  setMessage: (message: string) => void;
  attempt: (action: () => Promise<void>) => Promise<void>;
};

const WEIGHT_STEP = 0.1;
const WEIGHT_MIN = 0.1;
const WEIGHT_MAX = 2;
const TRIGGER_DELAY = 800;

const defaultOptions: PromptOptions = {
  escapeParentheses: true,
  spaces: false,
  // 新使用者預設依分類排列；清單顯示與複製出的 Prompt 順序一致。
  group: true,
  groupWeight: "",
  prefix: "",
  suffix: "",
  negativePrefix: "",
  negativeSuffix: "",
};

function loadOptions(): PromptOptions {
  const stored = readPref("promptOptions");
  if (stored) {
    try {
      return { ...defaultOptions, ...JSON.parse(stored) };
    } catch {
      // 內容損毀時改用舊版設定或預設值。
    }
  }
  // 舊版把每個選項分開存放。
  const flag = (key: string, fallback: boolean) => {
    const value = readPref(key);
    return value === null ? fallback : value === "true";
  };
  return {
    ...defaultOptions,
    escapeParentheses: flag("escapeParentheses", true),
    spaces: flag("promptSpaces", false),
    group: flag("groupByCategory", true),
    prefix: readPref("promptPrefix") ?? "",
    suffix: readPref("promptSuffix") ?? "",
  };
}

function parseGroupWeight(text: string): number | null {
  const value = Number(text);
  return text.trim() && Number.isFinite(value) && value >= WEIGHT_MIN && value <= WEIGHT_MAX ? value : null;
}

function toPresetOptions(options: PromptOptions): Preset["options"] {
  return {
    escape_parentheses: options.escapeParentheses,
    spaces: options.spaces,
    group: options.group,
    group_weight: parseGroupWeight(options.groupWeight),
    prefix: options.prefix,
    suffix: options.suffix,
    negative_prefix: options.negativePrefix,
    negative_suffix: options.negativeSuffix,
  };
}

function fromPresetOptions(options: Preset["options"]): PromptOptions {
  return {
    escapeParentheses: options.escape_parentheses,
    spaces: options.spaces,
    group: options.group,
    groupWeight: options.group_weight === null ? "" : String(options.group_weight),
    prefix: options.prefix,
    suffix: options.suffix,
    negativePrefix: options.negative_prefix,
    negativeSuffix: options.negative_suffix,
  };
}

export function TagListPanel({
  groups,
  tags,
  negativeTags,
  weights,
  mode,
  onMode,
  labelOf,
  groupOf,
  onRemove,
  onClear,
  onMove,
  onShowNext,
  canShowNext,
  favorites,
  onFavorite,
  onWeight,
  trigger,
  triggerLinks,
  onTrigger,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  reload,
  afterListChanges,
  setMessage,
  attempt,
}: Props) {
  const [tagLists, setTagLists] = useState<TagLists | null>(null);
  const [nameEditor, setNameEditor] = useState<NameEditor | null>(null);
  const [mergeIds, setMergeIds] = useState<number[]>([]);
  const [options, setOptions] = useState<PromptOptions>(loadOptions);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [presetName, setPresetName] = useState("");
  const [loraPresets, setLoraPresets] = useState<LoraPreset[]>([]);
  const [loraName, setLoraName] = useState("");
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const importInput = useRef<HTMLInputElement>(null);
  const imageInput = useRef<HTMLInputElement>(null);
  // 觸發詞欄位的草稿：停止輸入一會兒、按 Enter 或離開欄位時才存，打到一半的字不會先被拿去比對。
  const [triggerDraft, setTriggerDraft] = useState(trigger);
  const triggerInput = useRef<HTMLInputElement>(null);
  const triggerTimer = useRef<number | undefined>(undefined);
  const analysisSequence = useRef(0);
  const [dragging, setDragging] = useState<Dragging | null>(null);
  // 拖放事件可能比重新繪製還快，判斷時讀 ref 而不是上一次繪製時的狀態。
  const draggingRef = useRef<Dragging | null>(null);
  const [dropTarget, setDropTarget] = useState<DropTarget | null>(null);
  // 正把檔案拖到右側欄上（顯示可以放下匯入的提示）。
  const [fileOver, setFileOver] = useState(false);
  const tagItems = useRef<HTMLDivElement>(null);
  // 即時預覽複製出的 Prompt（與「複製」用同一個伺服器輸出，所以權重、跳脫、分類排序都一樣）。
  const [preview, setPreview] = useState<{ positive: string; negative: string } | null>(null);
  const previewSequence = useRef(0);
  const refocus = useRef<string | null>(null);

  // 用鍵盤移動後焦點留在同一顆 Tag 上（重新排列 DOM 時瀏覽器會讓它失去焦點）。
  useEffect(() => {
    const tag = refocus.current;
    refocus.current = null;
    if (!tag) return;
    const target = [...(tagItems.current?.parentElement?.querySelectorAll<HTMLElement>(".pick") ?? [])].find(
      item => item.dataset.tag === tag,
    );
    target?.querySelector<HTMLButtonElement>(".pick-name")?.focus();
  }, [tags, negativeTags]);

  // 檔案沒放準（落在右側欄外）時什麼都不做，免得瀏覽器直接打開圖片、離開這個頁面。
  useEffect(() => {
    const ignoreFiles = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
    };
    const clear = () => setFileOver(false);
    window.addEventListener("dragover", ignoreFiles);
    window.addEventListener("drop", ignoreFiles);
    window.addEventListener("drop", clear);
    window.addEventListener("dragend", clear);
    return () => {
      window.removeEventListener("dragover", ignoreFiles);
      window.removeEventListener("drop", ignoreFiles);
      window.removeEventListener("drop", clear);
      window.removeEventListener("dragend", clear);
    };
  }, []);

  useEffect(() => {
    request<TagLists>("/api/tag-lists").then(setTagLists).catch(() => setMessage("無法讀取 Tag 清單列表。"));
    request<{ presets: Preset[] }>("/api/prompt-presets")
      .then(data => setPresets(data.presets))
      .catch(() => setMessage("無法讀取 Prompt 預設。"));
    request<{ presets: LoraPreset[] }>("/api/lora-presets")
      .then(data => setLoraPresets(data.presets))
      .catch(() => setMessage("無法讀取 LoRA 預設。"));
  }, []);

  useEffect(() => {
    if (!tags.length && !negativeTags.length) {
      analysisSequence.current += 1;
      setAnalysis(null);
      return;
    }
    const sequence = ++analysisSequence.current;
    let retryTimer: number | undefined;
    const load = (canRetry: boolean) =>
      request<Analysis>("/api/tag-list/analysis")
        .then(data => {
          if (sequence === analysisSequence.current) setAnalysis(data);
        })
        .catch(() => {
          if (sequence !== analysisSequence.current) return;
          // 連不上 Danbooru 時伺服器回 502（不再把它當成「查無」）；稍後再試一次，仍失敗才清掉提示。
          if (canRetry) retryTimer = window.setTimeout(() => void load(false), 4000);
          else setAnalysis(null);
        });
    const timer = window.setTimeout(() => void load(true), 500);
    return () => {
      window.clearTimeout(timer);
      window.clearTimeout(retryTimer);
    };
    // 內容沒變（只調整權重或順序）時不必再查一次 Danbooru，所以用排序後的內容而非陣列本身當依賴。
  }, [[...tags].sort().join("|"), [...negativeTags].sort().join("|")]);

  // 觸發詞從外面改了（換清單、復原、重做）而且沒有正在輸入時，欄位跟著更新。
  useEffect(() => {
    if (document.activeElement !== triggerInput.current) setTriggerDraft(trigger);
  }, [trigger]);
  useEffect(() => () => window.clearTimeout(triggerTimer.current), []);

  function commitTrigger() {
    window.clearTimeout(triggerTimer.current);
    onTrigger(triggerInput.current?.value ?? triggerDraft);
  }

  /** 套用選到的 LoRA 預設：加在觸發詞後面（可以疊好幾個 LoRA），觸發詞裡已經有的詞不重複加。 */
  function applyLora() {
    const preset = loraPresets.find(item => item.name === loraName);
    if (!preset) return;
    const current = (triggerInput.current?.value ?? triggerDraft).trim().replace(/,\s*$/, "");
    const missing = addedTerms(current, preset.text);
    if (!missing.length) {
      setMessage(`觸發詞裡已經有「${preset.name}」的內容。`);
      return;
    }
    const next = [current, ...missing].filter(Boolean).join(", ");
    setTriggerDraft(next);
    window.clearTimeout(triggerTimer.current);
    onTrigger(next);
    setMessage(`已套用 LoRA 預設「${preset.name}」（Ctrl+Z 可以復原）。`);
  }

  function deleteLora() {
    if (!loraName) return Promise.resolve();
    return attempt(async () => {
      const data = await request<{ presets: LoraPreset[] }>(`/api/lora-presets/${encodeURIComponent(loraName)}`, {
        method: "DELETE",
      });
      setLoraPresets(data.presets);
      setMessage(`已刪除 LoRA 預設「${loraName}」。`);
      setLoraName("");
    });
  }

  function scheduleTrigger() {
    window.clearTimeout(triggerTimer.current);
    triggerTimer.current = window.setTimeout(commitTrigger, TRIGGER_DELAY);
  }

  // 清單或輸出選項變了就在 300ms 後重新產生預覽；排在清單變更之後，所以不會顯示還沒存好的舊內容。
  useEffect(() => {
    const sequence = ++previewSequence.current;
    if (!tags.length && !negativeTags.length && !trigger) {
      setPreview(null);
      return;
    }
    const isCurrent = () => sequence === previewSequence.current;
    const exportOf = (section: Section) =>
      request<{ text: string }>(`/api/tag-list/export?${promptParams(section)}`).then(data => data.text);
    const timer = window.setTimeout(() => {
      afterListChanges(
        () =>
          Promise.all([
            tags.length || trigger ? exportOf("positive") : "",
            negativeTags.length ? exportOf("negative") : "",
          ]),
        isCurrent,
      )
        .then(texts => {
          if (texts && isCurrent()) setPreview({ positive: texts[0], negative: texts[1] });
        })
        .catch(() => {
          if (isCurrent()) setPreview(null);
        });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [tags, negativeTags, weights, options, trigger, triggerLinks]);

  const analysisByName = new Map((analysis?.tags ?? []).map(item => [item.name, item]));
  // 分析結果比清單晚到：已經移除的 Tag 不再列出，剩不到兩個的衝突也就不算了。
  const conflicts = (analysis?.conflicts ?? [])
    .map(conflict => ({ ...conflict, tags: conflict.tags.filter(tag => tags.includes(tag)) }))
    .filter(conflict => conflict.tags.length > 1);
  const activeList = tagLists?.lists.find(item => item.id === tagLists.active_id);

  function changeOptions(patch: Partial<PromptOptions>) {
    const next = { ...options, ...patch };
    setOptions(next);
    writePref("promptOptions", JSON.stringify(next));
  }

  function adjustWeight(tag: string, delta: number) {
    const current = weights[tag] ?? 1;
    onWeight(tag, Math.min(WEIGHT_MAX, Math.max(WEIGHT_MIN, Math.round((current + delta) * 10) / 10)));
  }

  function resetWeight(tag: string) {
    onWeight(tag, null);
  }

  /** 複製與預覽共用的 Prompt 輸出參數。 */
  function promptParams(section: Section): URLSearchParams {
    const params = new URLSearchParams({ format: "prompt", section });
    params.set("escape_parentheses", String(options.escapeParentheses));
    params.set("spaces", String(options.spaces));
    params.set("group", String(options.group));
    const groupWeight = section === "positive" ? parseGroupWeight(options.groupWeight) : null;
    if (groupWeight !== null) params.set("group_weight", String(groupWeight));
    params.set("prefix", section === "positive" ? options.prefix : options.negativePrefix);
    params.set("suffix", section === "positive" ? options.suffix : options.negativeSuffix);
    return params;
  }

  function copy(format: "danbooru" | "prompt", section: Section = "positive", includeIds?: number[]) {
    return attempt(async () => {
      const params = format === "prompt" ? promptParams(section) : new URLSearchParams({ format });
      if (includeIds) params.set("include", includeIds.join(","));
      const path = includeIds ? "/api/tag-lists/export" : "/api/tag-list/export";
      // 等送出中的清單變更（例如剛離開觸發詞欄位時的儲存）完成，複製到的才是最新內容。
      const data = await afterListChanges(
        () => request<{ text: string; unresolved?: string[] }>(`${path}?${params}`),
        () => true,
      );
      if (!data) return;
      await navigator.clipboard.writeText(data.text);
      const unresolved = data.unresolved?.length
        ? `（${data.unresolved.length} 個 Tag 無法向 Danbooru 確認分類，已依名稱判斷）`
        : "";
      const scope = includeIds ? `合併 ${includeIds.length} 組清單的` : "";
      const label = format === "danbooru" ? " Danbooru" : section === "negative" ? "負面 Prompt" : " Prompt";
      setMessage(`已複製${scope}${label} 格式。${unresolved}`);
    });
  }

  function exportTextFile() {
    return attempt(async () => {
      const data = await request<{ text: string }>("/api/tag-list/export?format=danbooru");
      const url = URL.createObjectURL(new Blob([data.text], { type: "text/plain;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "danbooru-tags.txt";
      link.click();
      URL.revokeObjectURL(url);
      setMessage("已匯出 UTF-8 Tag 清單。");
    });
  }

  function importTextFile(file?: File) {
    if (!file) return Promise.resolve();
    return attempt(async () => {
      const text = await file.text();
      await request("/api/tag-list/import", { method: "POST", body: JSON.stringify({ text, mode: "merge" }) });
      await reload(`匯入「${file.name}」`);
      setMessage("已合併匯入 Tag 清單並去除重複（Ctrl+Z 可以復原）。");
    });
  }

  /** 匯入一或多張 PNG 內嵌的提示詞，依序合併進作用中清單；整批算一步，Ctrl+Z 一次復原。 */
  function importImages(files: File[]) {
    const pngs = files.filter(file => file.type === "image/png" || file.name.toLowerCase().endsWith(".png"));
    if (!pngs.length) {
      if (files.length) setMessage("只能匯入 PNG 圖片。");
      return Promise.resolve();
    }
    return attempt(async () => {
      // 先讓送出中的清單變更存好，匯入才不會和它們交錯。
      const outcomes = await afterListChanges(async () => {
        const results: ImageOutcome[] = [];
        for (const file of pngs) {
          try {
            const data = await request<ImageImport>("/api/tag-list/import-image", {
              method: "POST",
              headers: { "Content-Type": "image/png" },
              body: await file.arrayBuffer(),
            });
            results.push({ file: file.name, data });
          } catch (error) {
            results.push({ file: file.name, error: error instanceof Error ? error.message : "讀取失敗" });
          }
        }
        return results;
      }, () => true);
      if (!outcomes) return;
      const imported = outcomes.filter(outcome => "data" in outcome);
      if (imported.length) {
        await reload(imported.length === 1 ? `從圖片匯入「${imported[0].file}」` : `從 ${imported.length} 張圖片匯入`);
      }
      setMessage(importSummary(outcomes));
    });
  }

  function switchList(listId: number) {
    return attempt(async () => {
      // 先讓送出中的清單變更存進原本的清單，再切換。
      const switched = await afterListChanges(
        () => request<TagLists>(`/api/tag-lists/${listId}/activate`, { method: "POST" }),
        () => true,
      );
      if (switched) setTagLists(switched);
      await reload();
      setNameEditor(null);
    });
  }

  function submitNameEditor(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!nameEditor || !tagLists) return Promise.resolve();
    const name = nameEditor.name.trim();
    if (nameEditor.mode === "preset") {
      return attempt(async () => {
        const data = await request<{ presets: Preset[] }>(`/api/prompt-presets/${encodeURIComponent(name)}`, {
          method: "PUT",
          body: JSON.stringify(toPresetOptions(options)),
        });
        setPresets(data.presets);
        setPresetName(name);
        setNameEditor(null);
        setMessage(`已儲存 Prompt 預設「${name}」。`);
      });
    }
    if (nameEditor.mode === "lora") {
      const text = (triggerInput.current?.value ?? triggerDraft).trim();
      return attempt(async () => {
        const data = await request<{ presets: LoraPreset[] }>(`/api/lora-presets/${encodeURIComponent(name)}`, {
          method: "PUT",
          body: JSON.stringify({ text }),
        });
        setLoraPresets(data.presets);
        setLoraName(name);
        setNameEditor(null);
        setMessage(`已把目前的觸發詞存成 LoRA 預設「${name}」。`);
      });
    }
    if (nameEditor.mode === "duplicate") {
      const sourceId = tagLists.active_id;
      return attempt(async () => {
        // 先讓送出中的變更（含觸發詞）存進原本的清單，再另存。
        const lists = await afterListChanges(
          () => request<TagLists>(`/api/tag-lists/${sourceId}/duplicate`, { method: "POST", body: JSON.stringify({ name }) }),
          () => true,
        );
        if (!lists) return;
        setTagLists(lists);
        setNameEditor(null);
        await reload();
        setMessage(`已另存成「${name}」並切換過去，原本的清單不變。`);
      });
    }
    const creating = nameEditor.mode === "create";
    return attempt(async () => {
      const lists = await request<TagLists>(creating ? "/api/tag-lists" : `/api/tag-lists/${tagLists.active_id}`, {
        method: creating ? "POST" : "PUT",
        body: JSON.stringify({ name }),
      });
      setTagLists(lists);
      setNameEditor(null);
      if (creating) await reload();
      setMessage(creating ? `已建立並切換到「${name}」。` : `已改名為「${name}」。`);
    });
  }

  function deleteActiveList() {
    if (!tagLists) return Promise.resolve();
    if (tags.length && !window.confirm(`刪除「${activeList?.name}」及其 ${tags.length} 個 Tag？此動作無法復原。`)) {
      return Promise.resolve();
    }
    return attempt(async () => {
      const lists = await request<TagLists>(`/api/tag-lists/${tagLists.active_id}`, { method: "DELETE" });
      setTagLists(lists);
      await reload();
      setNameEditor(null);
      setMergeIds(ids => ids.filter(id => lists.lists.some(item => item.id === id)));
      setMessage(`已刪除「${activeList?.name}」。`);
    });
  }

  function choosePreset(name: string) {
    setPresetName(name);
    const preset = presets.find(item => item.name === name);
    if (preset) changeOptions(fromPresetOptions(preset.options));
  }

  function deletePreset() {
    if (!presetName) return Promise.resolve();
    return attempt(async () => {
      const data = await request<{ presets: Preset[] }>(`/api/prompt-presets/${encodeURIComponent(presetName)}`, {
        method: "DELETE",
      });
      setPresets(data.presets);
      setMessage(`已刪除 Prompt 預設「${presetName}」。`);
      setPresetName("");
    });
  }

  function endDrag() {
    draggingRef.current = null;
    setDragging(null);
    setDropTarget(null);
  }

  /** 拖到 tag 上時放在哪一邊：和一般排序清單一樣，往前拖放在前面、往後拖放在後面（排成一列或一欄都一樣）。 */
  function dropSide(tag: string, scope: string, section: string[]): DropTarget["side"] | null {
    const current = draggingRef.current;
    if (!current || current.scope !== scope || current.tag === tag) return null;
    return section.indexOf(tag) < section.indexOf(current.tag) ? "before" : "after";
  }

  /** 鍵盤排序：Alt+← 往前、Alt+→ 往後，只在畫面上同一排（同一區、同一類）裡移動。 */
  function moveByKey(event: React.KeyboardEvent, tag: string, items: string[], section: string[]) {
    if (!event.altKey || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
    event.preventDefault();
    const index = items.indexOf(tag);
    const neighbour = items[event.key === "ArrowLeft" ? index - 1 : index + 1];
    if (neighbour === undefined) return;
    refocus.current = tag;
    onMove(tag, event.key === "ArrowLeft" ? neighbour : anchorFor(section, neighbour, "after"));
  }

  /** 已選的 Tag 也是一顆顆按鈕：點名稱移除，拖曳調整順序，滑鼠移上去可調權重或找相似 Tag。 */
  const picks = (items: string[], section: string[], scope: string) => (
    <div className="picks">
      {items.map(tag => {
        // dragenter 和 dragover 都要表示「可以放這裡」：WebView2 的系統拖放可能只送 dragenter 就放下，
        // 依標準 dragenter 沒被接受時目標也不算數。
        const acceptDrop = (event: React.DragEvent) => {
          const side = dropSide(tag, scope, section);
          if (!side) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
          if (dropTarget?.tag !== tag || dropTarget.side !== side) setDropTarget({ tag, side });
        };
        const info = analysisByName.get(tag);
        const weight = weights[tag];
        const label = labelOf(tag) ?? info?.chinese_name ?? undefined;
        const warning =
          info?.status === "unknown"
            ? "查無此 Tag：可能已棄用、沒有貼文，或暫時無法連線 Danbooru。"
            : info?.status === "rare"
              ? `貼文數少於 ${analysis?.rare_threshold}，Danbooru 系模型可能不認得。`
              : "";
        const linked = tag in triggerLinks && !negativeTags.includes(tag);
        return (
          <span
            key={tag}
            className="pick"
            data-tag={tag}
            data-trigger={linked || undefined}
            data-status={info && info.status !== "ok" ? info.status : undefined}
            data-dragging={dragging?.tag === tag || undefined}
            data-drop={dropTarget?.tag === tag ? dropTarget.side : undefined}
            style={info ? ({ "--hue": groupHue(info.group, groups) } as React.CSSProperties) : undefined}
            draggable={items.length > 1}
            onDragStart={event => {
              event.dataTransfer.effectAllowed = "move";
              event.dataTransfer.setData("text/plain", tag);
              draggingRef.current = { tag, scope };
              setDragging({ tag, scope });
            }}
            onDragEnd={endDrag}
            onDragEnter={acceptDrop}
            onDragOver={acceptDrop}
            onDragLeave={event => {
              if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                setDropTarget(current => (current?.tag === tag ? null : current));
              }
            }}
            onDrop={event => {
              event.preventDefault();
              const side = dropSide(tag, scope, section);
              if (side && draggingRef.current) onMove(draggingRef.current.tag, anchorFor(section, tag, side));
              endDrag();
            }}
          >
            <button
              type="button"
              className="pick-name"
              title={[
                tag,
                warning,
                info?.post_count != null ? `${info.post_count.toLocaleString()} posts` : "",
                linked ? "由 LoRA 觸發詞連動：Prompt 裡照觸發詞原樣放在最前面，這裡不再重複；要加權就寫在觸發詞裡，例如 (blue hair:1.2)" : "",
                "點一下移除",
                items.length > 1 ? "拖曳或按 Alt+←/→ 調整順序" : "",
              ]
                .filter(Boolean)
                .join("\n")}
              aria-keyshortcuts={items.length > 1 ? "Alt+ArrowLeft Alt+ArrowRight" : undefined}
              onClick={() => onRemove(tag)}
              onKeyDown={event => moveByKey(event, tag, items, section)}
            >
              <span>{label ?? tag.replaceAll("_", " ")}</span>
              {label && <small>{tag}</small>}
              {info?.status === "unknown" && <em>查無</em>}
              {info?.status === "rare" && <em>冷門</em>}
              {linked && <i className="pick-trigger">觸發詞</i>}
              {weight !== undefined && !linked && <b className="pick-weight-badge">{weight}</b>}
            </button>
            <span className="pick-tools">
              {/* 連動的 Tag 在 Prompt 裡照觸發詞原樣輸出，這裡的權重不會生效，所以不給調；要加權就寫在觸發詞裡，例如 (blue hair:1.2)。 */}
              {!linked && (
                <>
                  <button type="button" title="降低權重" aria-label={`降低 ${tag} 的權重`} onClick={() => adjustWeight(tag, -WEIGHT_STEP)}>
                    −
                  </button>
                  <button
                    type="button"
                    className="pick-weight"
                    title="權重；點一下還原為 1"
                    aria-label={`${tag} 的權重 ${weight ?? 1}，點一下還原`}
                    onClick={() => weight !== undefined && resetWeight(tag)}
                  >
                    {weight ?? 1}
                  </button>
                  <button type="button" title="提高權重" aria-label={`提高 ${tag} 的權重`} onClick={() => adjustWeight(tag, WEIGHT_STEP)}>
                    ＋
                  </button>
                </>
              )}
              {canShowNext && (
                <button type="button" title="找接著可以選的 Tag" aria-label={`找與 ${tag} 相似的 Tag`} onClick={() => onShowNext(tag)}>
                  ≈
                </button>
              )}
              <button
                type="button"
                className="pick-favorite"
                title={favorites.has(tag) ? "已收藏；點一下取消" : "加入收藏（左側「我的收藏」）"}
                aria-label={`收藏 ${tag}`}
                aria-pressed={favorites.has(tag)}
                onClick={() => onFavorite(tag, !favorites.has(tag))}
              >
                {favorites.has(tag) ? "★" : "☆"}
              </button>
            </span>
          </span>
        );
      })}
    </div>
  );

  /** 開啟「依分類排列」且知道分類（分析結果或點選時已知）時分組顯示，順序與分類排序複製的 Prompt 相同；否則照清單原順序。 */
  const sectionRows = (items: string[], section: Section) => {
    const groupOfTag = (tag: string) => analysisByName.get(tag)?.group ?? groupOf(tag);
    if (!options.group || !items.some(tag => groupOfTag(tag) !== undefined)) return picks(items, items, section);
    return groupTags(items, groupOfTag, groups).map(({ key, tags: grouped }) => (
      <div className="tag-group" key={key ?? "pending"}>
        <h4 style={key ? ({ "--hue": groupHue(key, groups) } as React.CSSProperties) : undefined}>
          {key ? groupLabel(key, groups) : "分類中…"} <span>{grouped.length}</span>
        </h4>
        {picks(grouped, items, `${section}:${key ?? "pending"}`)}
      </div>
    ));
  };

  const optionCheckbox = (key: "escapeParentheses" | "spaces", label: string) => (
    <label>
      <input type="checkbox" checked={options[key]} onChange={event => changeOptions({ [key]: event.target.checked })} />
      {label}
    </label>
  );

  const nameForm = nameEditor && (
    <form className="name-editor" onSubmit={submitNameEditor}>
      <input
        autoFocus
        value={nameEditor.name}
        maxLength={60}
        aria-label={nameEditor.mode === "preset" || nameEditor.mode === "lora" ? "預設名稱" : "清單名稱"}
        placeholder={
          nameEditor.mode === "create"
            ? "新清單名稱，例如：角色 A"
            : nameEditor.mode === "preset"
              ? "預設名稱，例如：ComfyUI"
              : nameEditor.mode === "duplicate"
                ? "新的一組清單的名稱"
                : nameEditor.mode === "lora"
                  ? "LoRA 預設名稱，例如：角色 A"
                  : "清單名稱"
        }
        onChange={event => setNameEditor({ ...nameEditor, name: event.target.value })}
      />
      <button type="submit" disabled={!nameEditor.name.trim()}>
        確定
      </button>
      <button type="button" onClick={() => setNameEditor(null)}>
        取消
      </button>
    </form>
  );

  return (
    <aside
      className="taglist"
      aria-label="已選的 Tag"
      data-file-over={fileOver || undefined}
      // 從檔案總管把 PNG 拖進來就匯入（Tag 之間的拖曳排序不帶檔案，不受影響）。
      // WebView2 可能只送 dragenter 就放下：dragenter 也要表示「可以放這裡」，drop 才會發生。
      onDragEnter={event => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
        setFileOver(true);
      }}
      onDragOver={event => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
      }}
      onDragLeave={event => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setFileOver(false);
      }}
      onDrop={event => {
        if (!event.dataTransfer.files.length) return;
        event.preventDefault();
        setFileOver(false);
        void importImages([...event.dataTransfer.files]);
      }}
    >
      <div className="tray-head">
        <h2>
          已選 <span>{tags.length}</span>
        </h2>
        <span className="history-buttons">
          <button
            type="button"
            className="ghost"
            disabled={!canUndo}
            aria-keyshortcuts="Control+Z"
            title={canUndo ? `復原：${canUndo}（Ctrl+Z）` : "沒有可以復原的操作"}
            aria-label={canUndo ? `復原：${canUndo}` : "復原"}
            onClick={onUndo}
          >
            ↶
          </button>
          <button
            type="button"
            className="ghost"
            disabled={!canRedo}
            aria-keyshortcuts="Control+Y"
            title={canRedo ? `重做：${canRedo}（Ctrl+Y）` : "沒有可以重做的操作"}
            aria-label={canRedo ? `重做：${canRedo}` : "重做"}
            onClick={onRedo}
          >
            ↷
          </button>
        </span>
        <button
          type="button"
          className="ghost clear-list"
          disabled={!tags.length && !negativeTags.length}
          title="清空正向與負面 Tag，重新開始選（Ctrl+Z 可以復原）"
          onClick={onClear}
        >
          清空重選
        </button>
        {tagLists && (
          <select
            value={tagLists.active_id}
            aria-label="作用中的 Tag 清單"
            onChange={event => switchList(Number(event.target.value))}
          >
            {tagLists.lists.map(item => (
              <option key={item.id} value={item.id}>
                {item.name} ({item.id === tagLists.active_id ? tags.length : item.count})
              </option>
            ))}
          </select>
        )}
      </div>
      <fieldset className="pick-mode">
        <legend>點選 Tag 時加入到</legend>
        <label>
          <input type="radio" name="pick-mode" checked={mode === "positive"} onChange={() => onMode("positive")} />
          正向
        </label>
        <label>
          <input type="radio" name="pick-mode" checked={mode === "negative"} onChange={() => onMode("negative")} />
          負面（不想出現）
        </label>
      </fieldset>
      {conflicts.length > 0 && (
        <ul className="conflicts" aria-label="可能衝突的 Tag">
          {conflicts.map(conflict => (
            <li key={conflict.tags.join("|")}>
              <code>{conflict.tags.join(" + ")}</code>
              {conflict.reason}
              {/* 一鍵修正：移除其中一個（和點已選的 Tag 一樣，可以用 Ctrl+Z 復原）。 */}
              <span className="conflict-fixes">
                {conflict.tags.map(tag => (
                  <button key={tag} type="button" title={`從清單移除 ${tag}（Ctrl+Z 可以復原）`} onClick={() => onRemove(tag)}>
                    移除 {labelOf(tag) ?? analysisByName.get(tag)?.chinese_name ?? tag}
                  </button>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="trigger-words">
        <label htmlFor="trigger-words">
          LoRA 觸發詞 <small>照原樣放在 Prompt 最前面；裡面是 Tag 的詞會自動選起來</small>
        </label>
        <input
          id="trigger-words"
          ref={triggerInput}
          value={triggerDraft}
          maxLength={2000}
          spellCheck={false}
          autoComplete="off"
          placeholder="例如：sks, <lora:my_char:0.8>, blue hair"
          onChange={event => {
            setTriggerDraft(event.target.value);
            if (!(event.nativeEvent as InputEvent).isComposing) scheduleTrigger();
          }}
          onCompositionEnd={scheduleTrigger}
          onKeyDown={event => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              commitTrigger();
            }
          }}
          onBlur={commitTrigger}
        />
        <div className="lora-row">
          <select value={loraName} aria-label="LoRA 預設" onChange={event => setLoraName(event.target.value)}>
            <option value="">{loraPresets.length ? "LoRA 預設…" : "還沒有 LoRA 預設"}</option>
            {loraPresets.map(preset => (
              <option key={preset.name} value={preset.name} title={preset.text}>
                {preset.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={!loraName}
            title={loraName ? `把「${loraName}」加到觸發詞後面（Ctrl+Z 可以復原）` : "先選一個 LoRA 預設"}
            onClick={applyLora}
          >
            套用
          </button>
          <button
            type="button"
            disabled={!triggerDraft.trim()}
            title="把目前的觸發詞存起來，其他清單也能一鍵套用"
            onClick={() => setNameEditor({ mode: "lora", name: loraName })}
          >
            存成預設
          </button>
          <button type="button" disabled={!loraName} onClick={deleteLora}>
            刪除
          </button>
        </div>
        {nameEditor?.mode === "lora" && nameForm}
      </div>
      <div className="tag-items" ref={tagItems}>
        {tags.length > 1 && (
          <p className="order-hint">
            拖曳 Tag 可以調整順序，越前面的影響越大{options.group ? "（依分類排列時在同一類裡調整）" : ""}。
          </p>
        )}
        {tags.length ? (
          sectionRows(tags, "positive")
        ) : (
          <p className="hint">還沒有 Tag。在中間點一下 Tag 就會出現在這裡；點這裡的 Tag 可以移除。</p>
        )}
      </div>
      <h3 className="negative-title">
        負面 Tag <span>{negativeTags.length}</span>
      </h3>
      <div className="tag-items negative">
        {negativeTags.length ? (
          sectionRows(negativeTags, "negative")
        ) : (
          <p className="hint">不想出現的內容：在 Tag 上按右鍵，或把上方切到「負面」再點選。</p>
        )}
      </div>
      <div className="copy-primary">
        {preview && (
          <output className="prompt-preview" aria-label="複製出來的 Prompt 預覽" aria-live="off">
            {/* 點預覽的哪一段就複製那一段，不必再找按鈕。 */}
            {preview.positive && (
              <button type="button" title="點一下複製 Prompt" onClick={() => copy("prompt")}>
                {preview.positive}
              </button>
            )}
            {preview.negative && (
              <button type="button" className="negative" title="點一下複製負面 Prompt" onClick={() => copy("prompt", "negative")}>
                <b>負面：</b>
                {preview.negative}
              </button>
            )}
          </output>
        )}
        <button className="primary" onClick={() => copy("prompt")} disabled={!tags.length && !trigger}>
          複製 Prompt
        </button>
        <button onClick={() => copy("prompt", "negative")} disabled={!negativeTags.length}>
          複製負面 Prompt
        </button>
      </div>
      <label className="group-toggle">
        <input type="checkbox" checked={options.group} onChange={event => changeOptions({ group: event.target.checked })} />
        依分類排列（複製時也照這個順序）
      </label>
      {tagLists && (
        <details className="list-manage">
          <summary>管理清單（新增、改名、另存一份、合併複製）</summary>
          <div className="list-actions">
            <button onClick={() => setNameEditor({ mode: "create", name: "" })}>新增</button>
            <button onClick={() => setNameEditor({ mode: "rename", name: activeList?.name ?? "" })}>改名</button>
            <button
              title="把這組清單的 Tag、負面 Tag、權重與觸發詞存成新的一組，原本的不變"
              onClick={() =>
                setNameEditor({
                  mode: "duplicate",
                  name: copyName(activeList?.name ?? "", tagLists.lists.map(item => item.name)),
                })
              }
            >
              另存一份
            </button>
            <button onClick={deleteActiveList} disabled={tagLists.lists.length < 2}>
              刪除
            </button>
          </div>
          {nameEditor?.mode !== "preset" && nameEditor?.mode !== "lora" && nameForm}
          {tagLists.lists.length > 1 && (
            <div className="merge-copy">
              <p className="hint">合併複製多組清單：</p>
              {tagLists.lists.map(item => (
                <label key={item.id}>
                  <input
                    type="checkbox"
                    checked={mergeIds.includes(item.id)}
                    onChange={event =>
                      setMergeIds(ids => (event.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id)))
                    }
                  />
                  {item.name} ({item.id === tagLists.active_id ? tags.length : item.count})
                </label>
              ))}
              <button
                disabled={!mergeIds.length}
                onClick={() =>
                  copy(
                    "prompt",
                    "positive",
                    tagLists.lists.map(item => item.id).filter(id => mergeIds.includes(id)),
                  )
                }
              >
                複製合併 Prompt
              </button>
              <button
                disabled={!mergeIds.length}
                onClick={() =>
                  copy(
                    "prompt",
                    "negative",
                    tagLists.lists.map(item => item.id).filter(id => mergeIds.includes(id)),
                  )
                }
              >
                複製合併負面 Prompt
              </button>
            </div>
          )}
        </details>
      )}
      <details className="output-options">
        <summary>輸出選項與 Prompt 預設</summary>
        <div className="prompt-options">
          <div className="preset-row">
            <select value={presetName} aria-label="Prompt 預設" onChange={event => choosePreset(event.target.value)}>
              <option value="">Prompt 預設…</option>
              {presets.map(preset => (
                <option key={preset.name} value={preset.name}>
                  {preset.name}
                </option>
              ))}
            </select>
            <button onClick={() => setNameEditor({ mode: "preset", name: presetName })}>另存</button>
            <button onClick={deletePreset} disabled={!presetName}>
              刪除
            </button>
          </div>
          {nameEditor?.mode === "preset" && nameForm}
          {optionCheckbox("escapeParentheses", "跳脫括號 \\( \\)（ComfyUI / A1111）")}
          {optionCheckbox("spaces", "底線轉空格")}
          <input
            value={options.groupWeight}
            inputMode="decimal"
            aria-label="整組權重"
            placeholder="整組權重（0.1–2，留空不套用）"
            onChange={event => changeOptions({ groupWeight: event.target.value })}
          />
          <input
            value={options.prefix}
            aria-label="前綴"
            placeholder="前綴，例如 masterpiece, best quality"
            onChange={event => changeOptions({ prefix: event.target.value })}
          />
          <input
            value={options.suffix}
            aria-label="後綴"
            placeholder="後綴"
            onChange={event => changeOptions({ suffix: event.target.value })}
          />
          <input
            value={options.negativePrefix}
            aria-label="負面前綴"
            placeholder="負面前綴，例如 lowres, bad anatomy"
            onChange={event => changeOptions({ negativePrefix: event.target.value })}
          />
          <input
            value={options.negativeSuffix}
            aria-label="負面後綴"
            placeholder="負面後綴"
            onChange={event => changeOptions({ negativeSuffix: event.target.value })}
          />
          <p className="hint">前後綴與選項會存在這個瀏覽器；按「另存」可存成預設，ComfyUI 節點也能使用。</p>
        </div>
      </details>
      <details className="io-options">
        <summary>匯入／匯出</summary>
        <div className="copies">
          <button onClick={() => copy("danbooru")} disabled={!tags.length} title="以空白分隔，可貼到 Danbooru 搜尋欄">
            複製 Danbooru
          </button>
          <button onClick={exportTextFile}>匯出 .txt</button>
          <button onClick={() => importInput.current?.click()}>匯入 .txt</button>
          <button
            onClick={() => imageInput.current?.click()}
            title="讀取 ComfyUI 或 A1111 圖片內嵌的提示詞（僅 PNG）；可以一次選多張合併，也可以直接把圖片拖到右側欄"
          >
            匯入 PNG 圖片
          </button>
        </div>
      </details>
      <input
        ref={importInput}
        type="file"
        accept=".txt,text/plain"
        hidden
        onChange={event => {
          void importTextFile(event.target.files?.[0]);
          event.target.value = "";
        }}
      />
      <input
        ref={imageInput}
        type="file"
        accept="image/png"
        multiple
        hidden
        onChange={event => {
          void importImages([...(event.target.files ?? [])]);
          event.target.value = "";
        }}
      />
    </aside>
  );
}
