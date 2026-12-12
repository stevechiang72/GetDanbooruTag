import { describe, expect, it } from "vitest";
import { chunks, mergeLocalizations } from "./appTypes";
import type { Candidate } from "./types";

const tag = (name: string, extra: Partial<Candidate> = {}) => ({ name, ...extra }) as Candidate;

describe("mergeLocalizations", () => {
  it("puts a translation on the tag with the same name and leaves the others alone", () => {
    const items = [tag("smile"), tag("long_hair")];
    const merged = mergeLocalizations(items, [
      { name: "smile", chinese_name: "微笑", description: "笑著", localization_source: "cache" },
    ]);
    expect(merged[0]).toMatchObject({ name: "smile", chinese_name: "微笑", description: "笑著" });
    expect(merged[1]).toBe(items[1]);
  });

  it("returns the very same list when there is nothing to merge (no needless re-render)", () => {
    const items = [tag("smile")];
    expect(mergeLocalizations(items, [])).toBe(items);
  });

  it("ignores a translation for a tag that is not in the list", () => {
    const items = [tag("smile")];
    const merged = mergeLocalizations(items, [
      { name: "blush", chinese_name: "臉紅", description: "", localization_source: "ai_inference" },
    ]);
    expect(merged).toEqual(items);
  });
});

describe("chunks", () => {
  it("splits a list into pieces of at most the given size, in order", () => {
    expect(chunks([1, 2, 3, 4, 5], 2)).toEqual([[1, 2], [3, 4], [5]]);
  });

  it("gives no pieces for an empty list and one piece when everything fits", () => {
    expect(chunks([], 20)).toEqual([]);
    expect(chunks([1, 2], 20)).toEqual([[1, 2]]);
  });
});
