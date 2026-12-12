import { useState } from "react";
import { createSerialQueue, request } from "./api";
import { chunks, type LocalizationsPayload } from "./appTypes";
import type { Candidate } from "./types";

const LOCALIZATION_CHUNK = 20;

/**
 * 畫面上看過的 Tag 資料（中文名稱、分類）和補中文的排隊：
 * 沒有中文的 Tag 另外補上，一次一批，依序送出；離線版沒有 AI，不補。
 */
export function useCandidateInfo(standalone: boolean, setMessage: (text: string) => void) {
  const [info, setInfo] = useState<Record<string, Candidate>>({});
  const [localizing, setLocalizing] = useState(0);
  const [enqueueLocalization] = useState(createSerialQueue);

  function remember(items: Candidate[]) {
    if (!items.length) return;
    setInfo(current => {
      const updated = { ...current };
      for (const item of items) updated[item.name] = { ...updated[item.name], ...item };
      return updated;
    });
  }

  /** 沒有中文的 Tag 另外補上（每次最多 20 個，依序排隊）；isCurrent 為 false 時就不送也不套用。 */
  async function fillMissingChinese(
    pending: string[],
    isCurrent: () => boolean,
    apply: (localized: LocalizationsPayload["localizations"]) => void,
  ) {
    if (standalone) return;
    for (const batch of chunks([...new Set(pending)], LOCALIZATION_CHUNK)) {
      setLocalizing(count => count + 1);
      try {
        const data = await enqueueLocalization(
          () =>
            request<LocalizationsPayload>("/api/localizations", {
              method: "POST",
              body: JSON.stringify({ tags: batch, refresh: false }),
            }),
          isCurrent,
        );
        if (!data || !isCurrent()) return;
        apply(data.localizations);
        setInfo(current => {
          const updated = { ...current };
          for (const item of data.localizations) updated[item.name] = { ...updated[item.name], ...item } as Candidate;
          return updated;
        });
        if (data.localization_warning) {
          setMessage(`${data.localization_warning}；英文 Tag 仍可正常使用。`);
          return;
        }
      } catch {
        if (isCurrent()) setMessage("中文資料暫時無法產生；英文 Tag 仍可正常使用。");
        return;
      } finally {
        setLocalizing(count => count - 1);
      }
    }
  }

  const nameOf = (tag: string) => info[tag]?.chinese_name?.trim() || tag;
  const labelOf = (tag: string) => info[tag]?.chinese_name?.trim() || undefined;

  return { info, localizing, remember, fillMissingChinese, nameOf, labelOf };
}
