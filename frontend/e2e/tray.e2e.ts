import { expect, test } from "@playwright/test";
import { chip, expectState, focusWeight, hoverWeight, pick, pngWithPrompt, resetServer, undoFromPage } from "./helpers";

test.beforeEach(async ({ page, request }) => {
  await resetServer(request);
  await page.goto("/");
  await expect(chip(page, "long_hair")).toBeVisible();
});

test("the offline edition's settings window is a real dialog too", async ({ page }) => {
  const opener = page.getByRole("button", { name: "設定", exact: true });
  await opener.click();
  const dialog = page.getByRole("dialog", { name: "設定（離線版）" });
  await expect(dialog).toBeVisible();
  expect(await page.evaluate(() => Boolean(document.activeElement?.closest("dialog")))).toBe(true);
  for (let press = 0; press < 20; press += 1) await page.keyboard.press("Tab");
  expect(await page.evaluate(() => Boolean(document.activeElement?.closest("dialog")))).toBe(true);

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(opener).toBeFocused();
});

test("Shift+click and Shift+Enter on a tag make it negative, without the mouse", async ({ page, request }) => {
  await chip(page, "smile").click({ modifiers: ["Shift"] });
  await expectState(request, state => expect(state.negative_tags).toEqual(["smile"]));
  await chip(page, "smile").click({ modifiers: ["Shift"] });
  await expectState(request, state => expect(state.negative_tags).toEqual([]));

  await chip(page, "long_hair").focus();
  await page.keyboard.press("Shift+Enter");
  await expectState(request, state => {
    expect(state.negative_tags).toEqual(["long_hair"]);
    expect(state.tags).toEqual([]);
  });
});

test("clicking picks a tag, right-click makes it negative, and undo/redo walk back and forth", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await chip(page, "smile").click({ button: "right" });
  await expectState(request, state => {
    expect(state.tags).toEqual(["long_hair"]);
    expect(state.negative_tags).toEqual(["smile"]);
  });
  await expect(pick(page, "long_hair")).toBeVisible();

  await undoFromPage(page);
  await expectState(request, state => expect(state.negative_tags).toEqual([]));
  await page.keyboard.press("Control+y");
  await expectState(request, state => expect(state.negative_tags).toEqual(["smile"]));

  // 再點一次已選的 Tag 就移除。
  await chip(page, "long_hair").click();
  await expectState(request, state => expect(state.tags).toEqual([]));
});

test("the search box finds a tag by Chinese in either script and Enter picks it", async ({ page, request }) => {
  const search = page.getByRole("combobox", { name: "找 Tag" });
  await search.fill("蓝色头发");
  await expect(page.locator('#search-results .chip[data-tag="blue_hair"]')).toBeVisible();
  await search.press("ArrowDown");
  await search.press("Enter");
  await expectState(request, state => expect(state.tags).toContain("blue_hair"));
});

test("a weight can be typed, cancelled with Esc, stepped with the arrows and the wheel", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await expectState(request, state => expect(state.tags).toEqual(["long_hair"]));

  await focusWeight(page, "long_hair");
  await page.keyboard.type("1.45");
  await page.keyboard.press("Enter");
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.45 }));

  await focusWeight(page, "long_hair");
  await page.keyboard.type("1.9");
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("long_hair 的權重", { exact: true })).toHaveValue("1.45");
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.45 }));

  await focusWeight(page, "long_hair");
  await page.keyboard.press("ArrowDown");
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.35 }));

  await hoverWeight(page, "long_hair");
  await page.mouse.wheel(0, -100);
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.45 }));

  await focusWeight(page, "long_hair");
  await page.keyboard.type("1");
  await page.keyboard.press("Enter");
  await expectState(request, state => expect(state.weights).toEqual({}));
});

test("quick weight changes to one tag undo in one step", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await expectState(request, state => expect(state.tags).toEqual(["long_hair"]));

  await hoverWeight(page, "long_hair");
  for (let tick = 0; tick < 5; tick += 1) await page.mouse.wheel(0, -100);
  await page.getByRole("button", { name: "提高 long_hair 的權重" }).click();
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.6 }));

  await undoFromPage(page);
  await expectState(request, state => {
    expect(state.weights).toEqual({});
    expect(state.tags).toEqual(["long_hair"]);
  });
});

test("Ctrl+Z works inside the weight field unless something is half typed", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await expectState(request, state => expect(state.tags).toEqual(["long_hair"]));

  await focusWeight(page, "long_hair");
  await page.keyboard.press("ArrowUp");
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.1 }));
  await page.keyboard.press("Control+z");
  await expectState(request, state => expect(state.weights).toEqual({}));
  await expect(page.getByLabel("long_hair 的權重", { exact: true })).toHaveValue("1");

  // 打到一半時 Ctrl+Z 只復原欄位裡的字，不動清單。
  await focusWeight(page, "long_hair");
  await page.keyboard.type("1.7");
  await page.keyboard.press("Control+z");
  await expect(async () => {
    const { tags } = await (await request.get("/api/tag-list/state")).json();
    expect(tags).toEqual(["long_hair"]);
  }).toPass({ timeout: 2_000 });
});

test("a trackpad's small scroll deltas add up to one step", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await expectState(request, state => expect(state.tags).toEqual(["long_hair"]));

  await hoverWeight(page, "long_hair");
  for (let event = 0; event < 5; event += 1) await page.mouse.wheel(0, -10);
  await page.waitForTimeout(100);
  await expectState(request, state => expect(state.weights).toEqual({}));
  for (let event = 0; event < 6; event += 1) await page.mouse.wheel(0, -10);
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.1 }));

  // 滾輪在＋、−上也有效（整組都算），右側欄不會跟著捲動。
  await page.getByRole("button", { name: "提高 long_hair 的權重" }).hover();
  await page.mouse.wheel(0, -100);
  await expectState(request, state => expect(state.weights).toEqual({ long_hair: 1.2 }));
});

test("trigger words pick their tags, and a LoRA preset applies again after clearing", async ({ page, request }) => {
  const trigger = page.locator("#trigger-words");
  await trigger.fill("sks, blue hair");
  await trigger.press("Enter");
  await expectState(request, state => {
    expect(state.trigger).toBe("sks, blue hair");
    expect(state.tags).toContain("blue_hair");
    expect(state.trigger_links).toEqual({ blue_hair: true });
  });

  await page.getByRole("button", { name: "存成預設" }).click();
  await page.getByLabel("預設名稱").fill("角色A");
  await page.getByRole("button", { name: "確定" }).click();
  await expect(page.getByLabel("LoRA 預設")).toHaveValue("角色A");

  for (let round = 0; round < 2; round += 1) {
    await trigger.fill("");
    await trigger.press("Enter");
    await expectState(request, state => expect(state.trigger).toBe(""));
    await page.getByRole("button", { name: "套用", exact: true }).click();
    await expectState(request, state => expect(state.trigger).toBe("sks, blue hair"));
  }

  // 刪除前會先問；按取消就保留。
  page.once("dialog", dialog => dialog.dismiss());
  await page.locator(".lora-row").getByRole("button", { name: "刪除" }).click();
  await expect(page.getByLabel("LoRA 預設").locator("option", { hasText: "角色A" })).toHaveCount(1);
  page.once("dialog", dialog => dialog.accept());
  await page.locator(".lora-row").getByRole("button", { name: "刪除" }).click();
  await expect(page.getByLabel("LoRA 預設").locator("option", { hasText: "角色A" })).toHaveCount(0);
});

test("另存一份 copies the list with its weights into a new active list", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await chip(page, "smile").click();
  await focusWeight(page, "smile");
  await page.keyboard.type("1.2");
  await page.keyboard.press("Enter");
  await expectState(request, state => expect(state.weights).toEqual({ smile: 1.2 }));

  await page.getByText("管理清單（新增、改名、另存一份、合併複製）").click();
  await page.getByRole("button", { name: "另存一份" }).click();
  await page.getByRole("button", { name: "確定" }).click();

  await expect(async () => {
    const lists = (await (await request.get("/api/tag-lists")).json()) as { lists: { id: number; name: string }[]; active_id: number };
    expect(lists.lists).toHaveLength(2);
    expect(lists.active_id).toBe(lists.lists[1].id);
  }).toPass({ timeout: 5_000 });
  await expectState(request, state => {
    expect(state.tags).toEqual(["long_hair", "smile"]);
    expect(state.weights).toEqual({ smile: 1.2 });
  });
});

test("several PNGs import at once and one undo reverts the whole batch", async ({ page, request }) => {
  await chip(page, "long_hair").click();
  await expectState(request, state => expect(state.tags).toEqual(["long_hair"]));

  await page.locator('input[type="file"][accept="image/png"]').setInputFiles([
    { name: "a.png", mimeType: "image/png", buffer: pngWithPrompt("1girl, (smile:1.2)", "short_hair") },
    { name: "b.png", mimeType: "image/png", buffer: pngWithPrompt("solo, blue_hair") },
  ]);
  await expectState(request, state => {
    expect(state.tags).toEqual(expect.arrayContaining(["long_hair", "1girl", "smile", "solo", "blue_hair"]));
    expect(state.negative_tags).toContain("short_hair");
  });

  await undoFromPage(page);
  await expectState(request, state => {
    expect(state.tags).toEqual(["long_hair"]);
    expect(state.negative_tags).toEqual([]);
  });
});
