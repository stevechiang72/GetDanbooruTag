import { describe, expect, it } from "vitest";
import { stepActive } from "./keyNav";

describe("stepActive", () => {
  const names = ["a", "b", "c"];

  it("starts at the first going down and at the last going up", () => {
    expect(stepActive(names, null, 1)).toBe("a");
    expect(stepActive(names, null, -1)).toBe("c");
  });

  it("moves one step and wraps around at both ends", () => {
    expect(stepActive(names, "a", 1)).toBe("b");
    expect(stepActive(names, "c", 1)).toBe("a");
    expect(stepActive(names, "a", -1)).toBe("c");
  });

  it("starts over when the chosen tag is no longer shown, and has nothing to choose in an empty list", () => {
    expect(stepActive(names, "gone", 1)).toBe("a");
    expect(stepActive([], "a", 1)).toBeNull();
  });
});
