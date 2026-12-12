import { afterEach, describe, expect, it, vi } from "vitest";
import {
  defaultOptions,
  fromPresetOptions,
  loadOptions,
  parseGroupWeight,
  promptParams,
  toPresetOptions,
} from "./promptOptions";

function stubStorage(values: Record<string, string>) {
  vi.stubGlobal("localStorage", { getItem: (key: string) => values[key] ?? null });
}

afterEach(() => vi.unstubAllGlobals());

describe("parseGroupWeight", () => {
  it("accepts a number inside the weight range and nothing else", () => {
    expect(parseGroupWeight("1.2")).toBe(1.2);
    expect(parseGroupWeight(" 0.5 ")).toBe(0.5);
    expect(parseGroupWeight("")).toBeNull();
    expect(parseGroupWeight("abc")).toBeNull();
    expect(parseGroupWeight("0")).toBeNull();
    expect(parseGroupWeight("99")).toBeNull();
  });
});

describe("loadOptions", () => {
  it("uses the defaults when nothing is stored", () => {
    stubStorage({});
    expect(loadOptions()).toEqual(defaultOptions);
  });

  it("reads the saved options and fills in what a newer version added", () => {
    stubStorage({ promptOptions: JSON.stringify({ spaces: true, prefix: "masterpiece" }) });
    expect(loadOptions()).toEqual({ ...defaultOptions, spaces: true, prefix: "masterpiece" });
  });

  it("falls back to the old separate settings when the saved text is damaged", () => {
    stubStorage({ promptOptions: "{oops", promptSpaces: "true", groupByCategory: "false", promptPrefix: "best quality" });
    expect(loadOptions()).toMatchObject({ spaces: true, group: false, prefix: "best quality", escapeParentheses: true });
  });

  it("reads the old separate settings when there is no saved object", () => {
    stubStorage({ escapeParentheses: "false", promptSuffix: "end" });
    expect(loadOptions()).toMatchObject({ escapeParentheses: false, suffix: "end", group: true });
  });
});

describe("Prompt Preset conversion", () => {
  it("round-trips the options through the server's shape", () => {
    const options = { ...defaultOptions, spaces: true, groupWeight: "1.1", prefix: "a", negativePrefix: "lowres" };
    expect(fromPresetOptions(toPresetOptions(options))).toEqual(options);
  });

  it("drops an unusable group weight and shows a missing one as empty", () => {
    expect(toPresetOptions({ ...defaultOptions, groupWeight: "nope" }).group_weight).toBeNull();
    expect(fromPresetOptions(toPresetOptions(defaultOptions)).groupWeight).toBe("");
  });
});

describe("promptParams", () => {
  it("asks for the positive section with its own prefix, suffix and group weight", () => {
    const params = promptParams(
      { ...defaultOptions, prefix: "p", suffix: "s", negativePrefix: "np", groupWeight: "1.2" },
      "positive",
    );
    expect(Object.fromEntries(params)).toMatchObject({
      format: "prompt",
      section: "positive",
      prefix: "p",
      suffix: "s",
      group_weight: "1.2",
      escape_parentheses: "true",
      group: "true",
    });
  });

  it("uses the negative prefix and suffix, and never the group weight, for the negative section", () => {
    const params = promptParams(
      { ...defaultOptions, prefix: "p", negativePrefix: "np", negativeSuffix: "ns", groupWeight: "1.2" },
      "negative",
    );
    expect(Object.fromEntries(params)).toMatchObject({ section: "negative", prefix: "np", suffix: "ns" });
    expect(params.has("group_weight")).toBe(false);
  });
});
