import { describe, expect, it } from "vitest";
import { TRAY_MAX, TRAY_MIN, clampTrayWidth, parseTrayWidth } from "./trayWidth";

describe("clampTrayWidth", () => {
  it("keeps the width between the limits", () => {
    expect(clampTrayWidth(500, 1920, 224)).toBe(500);
    expect(clampTrayWidth(100, 1920, 224)).toBe(TRAY_MIN);
    expect(clampTrayWidth(5000, 1920, 224)).toBe(TRAY_MAX);
  });

  it("leaves the middle column room on a smaller window", () => {
    expect(clampTrayWidth(700, 1200, 192)).toBe(1200 - 192 - 420);
    expect(clampTrayWidth(700, 800, 192)).toBe(TRAY_MIN);
  });
});

describe("parseTrayWidth", () => {
  it("reads a stored number and ignores anything else", () => {
    expect(parseTrayWidth("420")).toBe(420);
    expect(parseTrayWidth(null)).toBeNull();
    expect(parseTrayWidth("")).toBeNull();
    expect(parseTrayWidth("wide")).toBeNull();
  });
});
