import { describe, expect, it } from "vitest";
import { parseWeight, stepWeight } from "./weight";

describe("parseWeight", () => {
  it("reads typed weights, with 1 or nothing meaning no weight", () => {
    expect(parseWeight("1.25")).toBe(1.25);
    expect(parseWeight(" 0.8 ")).toBe(0.8);
    expect(parseWeight("1")).toBeNull();
    expect(parseWeight("")).toBeNull();
    expect(parseWeight("1。5")).toBe(1.5);
  });

  it("keeps weights inside 0.1 to 2 and rejects nonsense", () => {
    expect(parseWeight("5")).toBe(2);
    expect(parseWeight("0.01")).toBe(0.1);
    expect(parseWeight("1.234")).toBe(1.23);
    expect(parseWeight("abc")).toBeUndefined();
    expect(parseWeight("0")).toBeUndefined();
    expect(parseWeight("-1")).toBeUndefined();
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
