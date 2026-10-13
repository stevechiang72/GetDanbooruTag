import { afterEach, describe, expect, it, vi } from "vitest";
import { describeError, isAbort, replaceAbort, request } from "./api";

function respond(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

afterEach(() => vi.unstubAllGlobals());

describe("describeError", () => {
  it("passes through the detail the server wrote itself", () => {
    expect(describeError("找不到這組 Tag 清單。")).toBe("找不到這組 Tag 清單。");
  });

  it("names the invalid fields of a validation error", () => {
    const detail = [
      { loc: ["body", "strata_endpoint"], msg: "bad" },
      { loc: ["body", "gemini_model"], msg: "bad" },
      { loc: ["body", "strata_endpoint"], msg: "again" },
    ];
    expect(describeError(detail)).toBe("輸入格式不正確：strata_endpoint、gemini_model");
  });

  it("falls back to a generic message", () => {
    expect(describeError(undefined)).toBe("操作失敗");
    expect(describeError([])).toBe("操作失敗");
    expect(describeError([{ msg: "no location" }])).toBe("輸入格式不正確");
  });
});

describe("request", () => {
  it("returns the parsed body on success", async () => {
    respond(200, { tags: ["a"] });
    await expect(request<{ tags: string[] }>("/api/tag-list")).resolves.toEqual({ tags: ["a"] });
  });

  it("turns an error response into its message", async () => {
    respond(502, { detail: "暫時無法連線至 Danbooru，請稍後再試。" });
    await expect(request("/api/search")).rejects.toThrow("暫時無法連線至 Danbooru，請稍後再試。");
  });

  it("explains a validation failure instead of showing a generic error", async () => {
    respond(422, { detail: [{ loc: ["body", "tag"], msg: "x" }] });
    await expect(request("/api/tag-list/items")).rejects.toThrow("輸入格式不正確：tag");
  });

  it("reports an unreachable service in plain words", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(request("/api/settings")).rejects.toThrow("無法連線至本機服務");
  });

  it("lets an abort through untouched so callers can ignore it", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new DOMException("aborted", "AbortError"))));
    const error = await request("/api/search").catch(caught => caught);
    expect(isAbort(error)).toBe(true);
  });
});

describe("replaceAbort", () => {
  it("cancels whatever the slot was waiting for and hands out a fresh signal", () => {
    const slot = { current: null as AbortController | null };
    const first = replaceAbort(slot);
    const second = replaceAbort(slot);
    expect(first.aborted).toBe(true);
    expect(second.aborted).toBe(false);
  });
});
