import { useEffect, useRef, useState } from "react";
import { request } from "./api";
import { promptParams, type PromptOptions } from "./promptOptions";
import type { Section } from "./types";

export type TagAnalysis = {
  name: string;
  section: Section;
  category: string | null;
  group: string;
  post_count: number | null;
  status: "ok" | "rare" | "unknown";
  chinese_name?: string | null;
};

export type Analysis = {
  tags: TagAnalysis[];
  conflicts: Array<{ tags: string[]; reason: string }>;
  rare_threshold: number;
};

/** 清單裡 Tag 的分析（分類、冷門、衝突）：停下來 0.5 秒後才查，連不上時 4 秒後再試一次。 */
export function useAnalysis(tags: string[], negativeTags: string[]) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const analysisSequence = useRef(0);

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

  return analysis;
}

type PreviewInput = {
  tags: string[];
  negativeTags: string[];
  weights: Record<string, number>;
  trigger: string;
  triggerLinks: Record<string, boolean>;
  options: PromptOptions;
  /** 等前面送出的清單變更都完成才執行；isCurrent 為 false 時略過。 */
  afterListChanges: <T>(task: () => Promise<T>, isCurrent: () => boolean) => Promise<T | undefined>;
};

/**
 * 即時預覽複製出的 Prompt（與「複製」用同一個伺服器輸出，所以權重、跳脫、分類排序都一樣）。
 * 清單或輸出選項變了就在 300ms 後重新產生；排在清單變更之後，所以不會顯示還沒存好的舊內容。
 */
export function usePromptPreview({
  tags,
  negativeTags,
  weights,
  trigger,
  triggerLinks,
  options,
  afterListChanges,
}: PreviewInput) {
  const [preview, setPreview] = useState<{ positive: string; negative: string } | null>(null);
  const previewSequence = useRef(0);

  useEffect(() => {
    const sequence = ++previewSequence.current;
    if (!tags.length && !negativeTags.length && !trigger) {
      setPreview(null);
      return;
    }
    const isCurrent = () => sequence === previewSequence.current;
    const exportOf = (section: Section) =>
      request<{ text: string }>(`/api/tag-list/export?${promptParams(options, section)}`).then(data => data.text);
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

  return preview;
}
