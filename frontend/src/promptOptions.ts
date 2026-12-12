import { readPref } from "./api";
import type { Section } from "./types";
import { WEIGHT_MAX, WEIGHT_MIN } from "./weight";

/** 複製與預覽 Prompt 的輸出選項（存在這個瀏覽器）。 */
export type PromptOptions = {
  escapeParentheses: boolean;
  spaces: boolean;
  group: boolean;
  groupWeight: string;
  prefix: string;
  suffix: string;
  negativePrefix: string;
  negativeSuffix: string;
};

/** 伺服器上存的 Prompt 預設（ADR 0008）。 */
export type Preset = {
  name: string;
  options: {
    escape_parentheses: boolean;
    spaces: boolean;
    group: boolean;
    group_weight: number | null;
    prefix: string;
    suffix: string;
    negative_prefix: string;
    negative_suffix: string;
  };
};

export const defaultOptions: PromptOptions = {
  escapeParentheses: true,
  spaces: false,
  // 新使用者預設依分類排列；清單顯示與複製出的 Prompt 順序一致。
  group: true,
  groupWeight: "",
  prefix: "",
  suffix: "",
  negativePrefix: "",
  negativeSuffix: "",
};

export function loadOptions(): PromptOptions {
  const stored = readPref("promptOptions");
  if (stored) {
    try {
      return { ...defaultOptions, ...JSON.parse(stored) };
    } catch {
      // 內容損毀時改用舊版設定或預設值。
    }
  }
  // 舊版把每個選項分開存放。
  const flag = (key: string, fallback: boolean) => {
    const value = readPref(key);
    return value === null ? fallback : value === "true";
  };
  return {
    ...defaultOptions,
    escapeParentheses: flag("escapeParentheses", true),
    spaces: flag("promptSpaces", false),
    group: flag("groupByCategory", true),
    prefix: readPref("promptPrefix") ?? "",
    suffix: readPref("promptSuffix") ?? "",
  };
}

export function parseGroupWeight(text: string): number | null {
  const value = Number(text);
  return text.trim() && Number.isFinite(value) && value >= WEIGHT_MIN && value <= WEIGHT_MAX ? value : null;
}

export function toPresetOptions(options: PromptOptions): Preset["options"] {
  return {
    escape_parentheses: options.escapeParentheses,
    spaces: options.spaces,
    group: options.group,
    group_weight: parseGroupWeight(options.groupWeight),
    prefix: options.prefix,
    suffix: options.suffix,
    negative_prefix: options.negativePrefix,
    negative_suffix: options.negativeSuffix,
  };
}

export function fromPresetOptions(options: Preset["options"]): PromptOptions {
  return {
    escapeParentheses: options.escape_parentheses,
    spaces: options.spaces,
    group: options.group,
    groupWeight: options.group_weight === null ? "" : String(options.group_weight),
    prefix: options.prefix,
    suffix: options.suffix,
    negativePrefix: options.negative_prefix,
    negativeSuffix: options.negative_suffix,
  };
}

/** 複製與預覽共用的 Prompt 輸出參數。 */
export function promptParams(options: PromptOptions, section: Section): URLSearchParams {
  const params = new URLSearchParams({ format: "prompt", section });
  params.set("escape_parentheses", String(options.escapeParentheses));
  params.set("spaces", String(options.spaces));
  params.set("group", String(options.group));
  const groupWeight = section === "positive" ? parseGroupWeight(options.groupWeight) : null;
  if (groupWeight !== null) params.set("group_weight", String(groupWeight));
  params.set("prefix", section === "positive" ? options.prefix : options.negativePrefix);
  params.set("suffix", section === "positive" ? options.suffix : options.negativeSuffix);
  return params;
}
