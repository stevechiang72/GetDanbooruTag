import { describe, expect, it } from "vitest";
import { filterByGroup, groupCounts, groupHue, groupLabel, groupTags } from "./groups";
import type { TagGroup } from "./types";

const groups: TagGroup[] = [
  { key: "subject", label: "人數", browsable: true },
  { key: "character", label: "角色", browsable: false },
  { key: "hair", label: "頭髮", browsable: true },
  { key: "other", label: "其他", browsable: false },
];

describe("groupCounts", () => {
  it("counts the groups present in server order and treats a missing group as other", () => {
    const items = [{ group: "hair" }, {}, { group: "subject" }, { group: "hair" }];
    expect(groupCounts(items, groups)).toEqual([
      ["subject", 1],
      ["hair", 2],
      ["other", 1],
    ]);
  });
});

describe("filterByGroup", () => {
  const items = [
    { name: "a", group: "hair" },
    { name: "b", group: "subject" },
  ];

  it("shows everything without a filter", () => {
    expect(filterByGroup(items, null)).toBe(items);
  });

  it("keeps only the chosen group", () => {
    expect(filterByGroup(items, "hair").map(item => item.name)).toEqual(["a"]);
  });

  it("falls back to everything when the chosen group is no longer in the results", () => {
    expect(filterByGroup(items, "character")).toBe(items);
  });
});

describe("groupTags", () => {
  it("orders groups like the grouped export, keeps list order within a group and puts unknown tags last", () => {
    const known: Record<string, string> = { long_hair: "hair", "1girl": "subject", blue_hair: "hair", miku: "character" };
    const result = groupTags(["long_hair", "new_tag", "1girl", "blue_hair", "miku"], tag => known[tag], groups);
    expect(result).toEqual([
      { key: "subject", tags: ["1girl"] },
      { key: "character", tags: ["miku"] },
      { key: "hair", tags: ["long_hair", "blue_hair"] },
      { key: null, tags: ["new_tag"] },
    ]);
  });
});

describe("labels and hues", () => {
  it("uses the server label and a distinct hue per group", () => {
    expect(groupLabel("hair", groups)).toBe("頭髮");
    expect(groupLabel(undefined, groups)).toBe("其他");
    expect(new Set(groups.map(group => groupHue(group.key, groups))).size).toBe(groups.length);
  });
});
