import { describe, expect, it } from "vitest";
import { addedTerms, dropLinkedTerm, mergeTrigger } from "./trigger";
import type { ActiveList } from "./types";

const list = (tags: string[], extra: Partial<ActiveList> = {}): ActiveList => ({
  tags,
  negative_tags: [],
  weights: {},
  trigger: "",
  trigger_links: {},
  ...extra,
});

describe("mergeTrigger", () => {
  it("adds the newly linked tags to a list that changed meanwhile and keeps the newer weights", () => {
    const current = list(["smile", "solo"], { weights: { smile: 1.2 }, trigger: "sks, blue hair" });
    const saved = list(["smile", "blue_hair"], { trigger: "sks, blue hair", trigger_links: { blue_hair: true } });

    expect(mergeTrigger(current, {}, saved)).toEqual(
      list(["smile", "solo", "blue_hair"], {
        weights: { smile: 1.2 },
        trigger: "sks, blue hair",
        trigger_links: { blue_hair: true },
      }),
    );
  });

  it("takes out only the tags the removed terms had picked", () => {
    const current = list(["smile", "blue_hair"], { weights: { blue_hair: 1.3 }, trigger: "sks" });
    const saved = list(["smile"], { trigger: "sks" });

    const merged = mergeTrigger(current, { blue_hair: true, smile: false }, saved);

    expect(merged.tags).toEqual(["smile"]);
    expect(merged.weights).toEqual({});
    expect(merged.trigger_links).toEqual({});
  });

  it("does not bring back a tag the user removed by hand", () => {
    const current = list([], { trigger: "blue hair, sks" });
    const saved = list([], { trigger: "blue hair, sks", trigger_links: { blue_hair: true } });

    expect(mergeTrigger(current, { blue_hair: true }, saved).tags).toEqual([]);
  });
});

describe("addedTerms", () => {
  it("adds only the terms that are not there yet, whole terms only", () => {
    expect(addedTerms("", "sks, <lora:a:0.8>")).toEqual(["sks", "<lora:a:0.8>"]);
    expect(addedTerms("sks2, smile", "sks, <lora:a:0.8>")).toEqual(["sks", "<lora:a:0.8>"]);
    expect(addedTerms("sks, <lora:a:0.8>, smile", " sks ,<lora:a:0.8>")).toEqual([]);
    expect(addedTerms("sks", "sks, blue hair")).toEqual(["blue hair"]);
  });
});

describe("dropLinkedTerm", () => {
  const list = {
    tags: ["blue_hair"],
    negative_tags: [],
    weights: {},
    trigger: "sks, Blue Hair, <lora:a:0.8>",
    trigger_links: { blue_hair: true },
  };

  it("takes the term and the link out", () => {
    expect(dropLinkedTerm(list, "blue_hair")).toEqual({ trigger: "sks, <lora:a:0.8>", trigger_links: {} });
  });

  it("leaves an unlinked tag alone", () => {
    expect(dropLinkedTerm(list, "smile")).toEqual({ trigger: list.trigger, trigger_links: list.trigger_links });
  });
});
