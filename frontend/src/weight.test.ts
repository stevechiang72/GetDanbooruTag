import { describe, expect, it } from "vitest";
import { parseWeight, stepWeight, wheelSteps } from "./weight";

describe("parseWeight", () => {
  it("reads typed weights, with 1 or nothing meaning no weight", () => {
    expect(parseWeight("1.25")).toEqual({ valid: true, weight: 1.25 });
    expect(parseWeight(" 0.8 ")).toEqual({ valid: true, weight: 0.8 });
    expect(parseWeight("1")).toEqual({ valid: true, weight: null });
    expect(parseWeight("")).toEqual({ valid: true, weight: null });
    expect(parseWeight("1。5")).toEqual({ valid: true, weight: 1.5 });
  });

  it("keeps weights inside 0.1 to 2 and rejects nonsense", () => {
    expect(parseWeight("5")).toEqual({ valid: true, weight: 2 });
    expect(parseWeight("0.01")).toEqual({ valid: true, weight: 0.1 });
    expect(parseWeight("1.234")).toEqual({ valid: true, weight: 1.23 });
    expect(parseWeight("abc")).toEqual({ valid: false });
    expect(parseWeight("0")).toEqual({ valid: false });
    expect(parseWeight("-1")).toEqual({ valid: false });
  });
});

describe("stepWeight", () => {
  it("moves by 0.1 without floating point noise and stops at the ends", () => {
    expect(stepWeight(undefined, 1)).toBe(1.1);
    expect(stepWeight(1.2, 1)).toBe(1.3);
    expect(stepWeight(0.3, -1)).toBe(0.2);
    expect(stepWeight(1.1, -1)).toBeNull();
    expect(stepWeight(2, 1)).toBe(2);
    expect(stepWeight(0.1, -1)).toBe(0.1);
    expect(stepWeight(1.25, 1)).toBe(1.35);
  });
});

describe("wheelSteps", () => {
  it("turns one mouse notch into one step, up being positive", () => {
    expect(wheelSteps(0, -100, 0)).toEqual({ steps: 1, pending: 0 });
    expect(wheelSteps(0, 100, 0)).toEqual({ steps: -1, pending: 0 });
    expect(wheelSteps(0, -3, 1)).toEqual({ steps: 1, pending: 20 });
  });

  it("adds up the small deltas of a trackpad before taking a step", () => {
    let pending = 0;
    let steps = 0;
    for (let event = 0; event < 12; event += 1) {
      const result = wheelSteps(pending, -10, 0);
      pending = result.pending;
      steps += result.steps;
    }
    expect(steps).toBe(1);
    expect(pending).toBe(20);
  });
});
