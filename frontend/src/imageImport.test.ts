import { describe, expect, it } from "vitest";
import { importSummary, type ImageImport } from "./imageImport";

const data = (positive: string[], negative: string[] = [], skipped: string[] = []): ImageImport => ({
  source: "comfyui",
  added: { positive, negative },
  weights: {},
  skipped,
  tags: positive,
  negative_tags: negative,
});

describe("importSummary", () => {
  it("describes one image as before", () => {
    expect(importSummary([{ file: "a.png", data: data(["smile", "1girl"], ["lowres"], ["mychar"]) }])).toBe(
      "已從 ComfyUI 圖片匯入：正向 +2、負面 +1，略過 1 個查不到的詞（mychar）。",
    );
    expect(importSummary([{ file: "a.png", error: "圖片裡沒有提示詞。" }])).toBe("「a.png」：圖片裡沒有提示詞。");
  });

  it("adds up several images and names the ones that failed", () => {
    const message = importSummary([
      { file: "a.png", data: data(["smile"], [], ["mychar"]) },
      { file: "b.png", data: data(["1girl"], ["lowres"], ["mychar"]) },
      { file: "c.png", error: "圖片裡沒有提示詞。" },
    ]);
    expect(message).toBe("已從 2 張圖片合併匯入：正向 +2、負面 +1，略過 1 個查不到的詞（mychar）；1 張讀不到提示詞（c.png）。");
  });

  it("says so when no image had a prompt", () => {
    expect(importSummary([{ file: "a.png", error: "x" }, { file: "b.png", error: "y" }])).toBe(
      "2 張圖片都讀不到提示詞（a.png、b.png）。",
    );
  });
});
