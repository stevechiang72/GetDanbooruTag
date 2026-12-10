import { describe, expect, it } from "vitest";
import { anchorFor, moveBefore } from "./listOrder";

describe("moveBefore", () => {
  it("moves a tag in front of another or to the end", () => {
    expect(moveBefore(["a", "b", "c"], "c", "a")).toEqual(["c", "a", "b"]);
    expect(moveBefore(["a", "b", "c"], "a", "c")).toEqual(["b", "a", "c"]);
    expect(moveBefore(["a", "b", "c"], "a", null)).toEqual(["b", "c", "a"]);
  });

  it("leaves the list alone when the move makes no sense, like the server does", () => {
    const items = ["a", "b"];
    expect(moveBefore(items, "x", "a")).toBe(items);
    expect(moveBefore(items, "a", "x")).toBe(items);
    expect(moveBefore(items, "a", "a")).toBe(items);
  });
});

describe("anchorFor", () => {
  it("drops after a tag by anchoring on the next one in the whole section", () => {
    const section = ["hair", "smile", "eyes", "dress"];
    expect(anchorFor(section, "smile", "before")).toBe("smile");
    expect(anchorFor(section, "smile", "after")).toBe("eyes");
    expect(anchorFor(section, "dress", "after")).toBeNull();
    // 依分類排列時 hair、eyes 同一類：放到 hair 後面 → 排在 smile 前，畫面上就緊接在 hair 之後。
    expect(moveBefore(section, "eyes", anchorFor(section, "hair", "after"))).toEqual(["hair", "eyes", "smile", "dress"]);
  });
});
