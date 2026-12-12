import { canCollapse, previewTags } from "./sectionPreview";
import type { Candidate } from "./types";

type Props = {
  items: Candidate[];
  sectionKey: string | null;
  expanded: ReadonlySet<string>;
  onExpanded: (next: ReadonlySet<string>) => void;
  previewing: boolean;
  render: (items: Candidate[]) => React.ReactNode;
  picked: (tag: string) => boolean;
  /** 這頁有幾段：段落越多，每段一開始列得越少。 */
  sections: number;
};

/** 一段 Tag：太多時先列最常用的，後面接「顯示全部」；展開後可以再收起。 */
export function PreviewedSection({ items, sectionKey, expanded, onExpanded, previewing, render, picked, sections }: Props) {
  if (!previewing || sectionKey === null || !canCollapse(items.length, sections)) return <>{render(items)}</>;
  const open = expanded.has(sectionKey);
  const { shown, hidden } = previewTags(items, picked, open, sections);
  const toggle = () => {
    const next = new Set(expanded);
    if (open) next.delete(sectionKey);
    else next.add(sectionKey);
    onExpanded(next);
  };
  return (
    <>
      {render(shown)}
      <button type="button" className="link show-all" aria-expanded={open} onClick={toggle}>
        {open ? "收起，只列常用的" : `顯示全部 ${items.length} 個（還有 ${hidden} 個）`}
      </button>
    </>
  );
}
