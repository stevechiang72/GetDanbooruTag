import type { Candidate } from "./types";

const sourceText: Record<string, string> = {
  danbooru_direct: "Danbooru",
  danbooru_other_name: "Danbooru 別名",
  danbooru_related: "Danbooru 關聯",
  local_mapping: "本機對應",
  ai_inference: "AI 推測",
};

function chineseTooltip(item: Candidate): string {
  const note = "中文內容為 AI 推測";
  if (item.description?.trim()) {
    return `${item.description.trim()}\n（${note}）`;
  }
  return note;
}

type Props = {
  items: Candidate[];
  tags: string[];
  negativeTags: string[];
  onAdd: (tag: string, section?: "positive" | "negative") => void;
  onRelated: (tag: string) => void;
  onSimilar: (tag: string) => void;
};

export function CandidateList({ items, tags, negativeTags, onAdd, onRelated, onSimilar }: Props) {
  return (
    <>
      {items.map(item => (
        <article className="candidate" key={`${item.source}-${item.name}`}>
          <div>
            <strong>{item.name}</strong>
            {item.chinese_name && (
              <span className="cn" title={chineseTooltip(item)}>
                {item.chinese_name}
              </span>
            )}
            <small>
              {sourceText[item.source] ?? item.source}
              {item.post_count ? ` · ${item.post_count.toLocaleString()} posts` : ""}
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
            <button className="ghost" title="列出 Danbooru 上常與它一起出現的 Tag" onClick={() => onRelated(item.name)}>
              相關
            </button>
            <button className="ghost" title="請 AI 推測語意相近的 Tag" onClick={() => onSimilar(item.name)}>
              相似
            </button>
          </div>
        </article>
      ))}
    </>
  );
}
