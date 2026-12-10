import { useState } from "react";
import { filterByGroup, groupCounts, groupHue, groupLabel } from "./groups";
import type { Candidate, TagGroup } from "./types";

const sourceText: Record<string, string> = {
  danbooru_direct: "Danbooru",
  danbooru_other_name: "Danbooru 別名",
  danbooru_related: "Danbooru 關聯",
  local_mapping: "本機對應",
  ai_inference: "AI 推測",
  local_similar: "本機相似",
  catalog: "常用 Tag",
};

function chineseTooltip(item: Candidate): string {
  const note = item.localization_source === "catalog" ? "內建的中文名稱" : "中文內容為 AI 推測";
  if (item.description?.trim()) {
    return `${item.description.trim()}\n（${note}）`;
  }
  return note;
}

type Props = {
  items: Candidate[];
  groups: TagGroup[];
  /** 離線（本機 Tag 資料庫）時沒有 Danbooru 的相關 Tag 統計。 */
  canRelate: boolean;
  tags: string[];
  negativeTags: string[];
  onAdd: (tag: string, section?: "positive" | "negative") => void;
  onRelated: (tag: string) => void;
  onSimilar: (tag: string) => void;
};

/** 換一批結果時由呼叫端以 key 重新掛載，篩選就會回到「全部」。 */
export function CandidateList({ items, groups, canRelate, tags, negativeTags, onAdd, onRelated, onSimilar }: Props) {
  const [filter, setFilter] = useState<string | null>(null);
  const counts = groupCounts(items, groups);
  const visible = filterByGroup(items, filter);
  const active = visible === items ? null : filter;

  return (
    <>
      {counts.length > 1 && (
        <div className="group-filter" role="group" aria-label="依分類篩選">
          <button type="button" aria-pressed={active === null} onClick={() => setFilter(null)}>
            全部 <small>{items.length}</small>
          </button>
          {counts.map(([key, count]) => (
            <button
              type="button"
              key={key}
              aria-pressed={active === key}
              style={{ "--hue": groupHue(key, groups) } as React.CSSProperties}
              onClick={() => setFilter(active === key ? null : key)}
            >
              {groupLabel(key, groups)} <small>{count}</small>
            </button>
          ))}
        </div>
      )}
      {visible.map(item => (
        <article className="candidate" key={`${item.source}-${item.name}`}>
          <div>
            <strong>{item.name}</strong>
            {item.chinese_name && (
              <span className="cn" title={chineseTooltip(item)}>
                {item.chinese_name}
              </span>
            )}
            <small>
              {item.group && (
                <span className="group-chip" style={{ "--hue": groupHue(item.group, groups) } as React.CSSProperties}>
                  {groupLabel(item.group, groups)}
                </span>
              )}
              {sourceText[item.source] ?? item.source}
              {item.post_count ? ` · ${item.post_count.toLocaleString()} posts` : ""}
              {item.similarity_reason ? ` · ${item.similarity_reason}` : ""}
            </small>
          </div>
          <div className="candidate-actions">
            {tags.includes(item.name) ? (
              <span className="added">已加入</span>
            ) : (
              <button className="primary" title="加入 Tag 清單（正向）" onClick={() => onAdd(item.name)}>
                ＋ 加入
              </button>
            )}
            {negativeTags.includes(item.name) ? (
              <span className="added">已列為負面</span>
            ) : (
              <button className="negative" title="加入負面 Tag（不想出現的內容）" onClick={() => onAdd(item.name, "negative")}>
                － 負面
              </button>
            )}
            {canRelate && (
              <button className="ghost" title="列出 Danbooru 上常與它一起出現的 Tag" onClick={() => onRelated(item.name)}>
                相關
              </button>
            )}
            <button
              className="ghost"
              title="從 Danbooru 的 Tag 群組、上下層關係與名稱找同類 Tag（本機，不用 AI）"
              onClick={() => onSimilar(item.name)}
            >
              相似
            </button>
          </div>
        </article>
      ))}
    </>
  );
}
