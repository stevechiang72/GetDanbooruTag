import { describe, expect, it } from "vitest";
import { MIN_HIDDEN, PREVIEW_COUNT, canCollapse, previewTags } from "./sectionPreview";

const tags = (count: number) => Array.from({ length: count }, (_, index) => ({ name: `tag_${index}` }));
const none = () => false;

describe("previewTags", () => {
  it("keeps the most used tags of a big section and counts the rest", () => {
    const { shown, hidden } = previewTags(tags(100), none, false);
    expect(shown.map(item => item.name)).toEqual(tags(PREVIEW_COUNT).map(item => item.name));
    expect(hidden).toBe(100 - PREVIEW_COUNT);
  });

  it("lists everything when only a few would be hidden", () => {
    const count = PREVIEW_COUNT + MIN_HIDDEN;
    expect(previewTags(tags(count), none, false)).toEqual({ shown: tags(count), hidden: 0 });
    expect(canCollapse(count)).toBe(false);
    expect(canCollapse(count + 1)).toBe(true);
  });

  it("always lists picked tags past the cut, in their place in the order", () => {
    const picked = new Set(["tag_50", "tag_90"]);
    const { shown, hidden } = previewTags(tags(100), tag => picked.has(tag), false);
    expect(shown.slice(PREVIEW_COUNT).map(item => item.name)).toEqual(["tag_50", "tag_90"]);
    expect(hidden).toBe(100 - PREVIEW_COUNT - 2);
  });

  it("lists everything once expanded", () => {
    expect(previewTags(tags(100), none, true)).toEqual({ shown: tags(100), hidden: 0 });
  });
});
