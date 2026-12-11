import { deflateSync, crc32 } from "node:zlib";
import { expect, type APIRequestContext, type Page } from "@playwright/test";

export type ListState = {
  tags: string[];
  negative_tags: string[];
  weights: Record<string, number>;
  trigger: string;
  trigger_links: Record<string, boolean>;
};

/** 每個測試都從同一個乾淨的狀態開始：只有一組空清單、沒有觸發詞、沒有 LoRA 預設。 */
export async function resetServer(api: APIRequestContext) {
  const lists = (await (await api.get("/api/tag-lists")).json()) as { lists: { id: number }[]; active_id: number };
  const keep = lists.lists[0].id;
  await api.post(`/api/tag-lists/${keep}/activate`);
  for (const list of lists.lists.slice(1)) await api.delete(`/api/tag-lists/${list.id}`);
  await api.put("/api/tag-list/state", { data: { tags: [], negative_tags: [], weights: {} } });
  await api.put("/api/tag-list/trigger", { data: { text: "" } });
  const lora = (await (await api.get("/api/lora-presets")).json()) as { presets: { name: string }[] };
  for (const preset of lora.presets) await api.delete(`/api/lora-presets/${encodeURIComponent(preset.name)}`);
}

export async function listState(api: APIRequestContext): Promise<ListState> {
  return (await (await api.get("/api/tag-list/state")).json()) as ListState;
}

/** 等伺服器上的作用中清單符合條件（介面先更新，再依序送出變更）。 */
export async function expectState(api: APIRequestContext, check: (state: ListState) => void) {
  await expect(async () => check(await listState(api))).toPass({ timeout: 5_000 });
}

/** 中間欄的 Tag（右側已選的 Tag 不是 .chip）。 */
export const chip = (page: Page, tag: string) => page.locator(`.chip[data-tag="${tag}"]`).first();

/** 右側已選的 Tag。 */
export const pick = (page: Page, tag: string) => page.locator(`.pick[data-tag="${tag}"]`);

/** 用鍵盤移到某個已選 Tag 的權重欄（和鍵盤使用者一樣：先到 Tag，再 Tab 過「降低」到權重欄）。 */
export async function focusWeight(page: Page, tag: string) {
  await pick(page, tag).locator(".pick-name").focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(page.getByLabel(`${tag} 的權重`, { exact: true })).toBeFocused();
}

/** 點空白處離開任何欄位，再按 Ctrl+Z 復原清單。 */
export async function undoFromPage(page: Page) {
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("Control+z");
}

/** 把滑鼠移到某個已選 Tag 的權重欄上（工具列要先滑到 Tag 上才出現），之後可以滾滾輪。 */
export async function hoverWeight(page: Page, tag: string) {
  await pick(page, tag).hover();
  await page.getByLabel(`${tag} 的權重`, { exact: true }).hover();
}

/** 一張 1×1 的 PNG，tEXt 裡放 A1111 格式的提示詞，用來測匯入。 */
export function pngWithPrompt(positive: string, negative = ""): Buffer {
  const chunk = (type: string, data: Buffer) => {
    const length = Buffer.alloc(4);
    length.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type, "latin1"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(body));
    return Buffer.concat([length, body, crc]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(1, 0);
  header.writeUInt32BE(1, 4);
  header[8] = 8; // bit depth
  header[9] = 0; // grayscale
  const text = `${positive}${negative ? `\nNegative prompt: ${negative}` : ""}\nSteps: 20, Sampler: Euler`;
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("tEXt", Buffer.concat([Buffer.from("parameters\0", "latin1"), Buffer.from(text, "latin1")])),
    chunk("IDAT", deflateSync(Buffer.from([0, 0]))),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}
