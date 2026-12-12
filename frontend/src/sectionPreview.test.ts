import { describe, expect, it } from "vitest";
import { MAX_PER_SECTION, MIN_PER_SECTION, canCollapse, previewCount, previewTags } from "./sectionPreview";

const tags = (count: number) => Array.from({ length: count }, (_, index) => ({ name: `tag_${index}` }));
const none = () => false;

describe("previewCount", () => {
  it("shares the page's budget among its sections, within bounds", () => {
    expect(previewCount(1)).toBe(MAX_PER_SECTION);
    expect(previewCount(8)).toBe(12);
    expect(previewCount(68)).toBe(MIN_PER_SECTION);
  });
});

describe("previewTags", () => {
  it("keeps the most used tags of a big section and counts the rest", () => {
    const { shown, hidden } = previewTags(tags(100), none, false, 1);
    expect(shown.map(item => item.name)).toEqual(tags(MAX_PER_SECTION).map(item => item.name));
    expect(hidden).toBe(100 - MAX_PER_SECTION);
  });

  it("shows fewer per section on a page with many sections", () => {
    expect(previewTags(tags(14), none, false, 68).shown).toHaveLength(MIN_PER_SECTION);
  });

  it("lists everything when only a few would be hidden", () => {
    // 每段 12 個時，多 4 個以內就全列。
    expect(previewTags(tags(16), none, false, 8)).toEqual({ shown: tags(16), hidden: 0 });
    expect(canCollapse(16, 8)).toBe(false);
    expect(canCollapse(17, 8)).toBe(true);
  });

  it("always lists picked tags past the cut, in their place in the order", () => {
    const picked = new Set(["tag_50", "tag_90"]);
    const { shown, hidden } = previewTags(tags(100), tag => picked.has(tag), false, 1);
    expect(shown.slice(MAX_PER_SECTION).map(item => item.name)).toEqual(["tag_50", "tag_90"]);
    expect(hidden).toBe(100 - MAX_PER_SECTION - 2);
  });

  it("lists everything once expanded", () => {
    expect(previewTags(tags(100), none, true, 1)).toEqual({ shown: tags(100), hidden: 0 });
  });
});
