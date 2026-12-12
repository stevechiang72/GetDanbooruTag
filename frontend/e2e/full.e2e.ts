import { expect, test, type Page } from "@playwright/test";
import { chip, resetServer } from "./helpers";

// 完整版（tests/e2e_server.py PORT full）：AI 的回答和範例圖都是測試伺服器寫好的，見它的 FULL_EDITION。
const AI_QUERY = "撐著傘走在雨中";
const EXAMPLES_DOWN = "red_hair";

test.beforeEach(async ({ page, request }) => {
  await resetServer(request);
  await page.goto("/");
  await expect(chip(page, "long_hair")).toBeVisible();
});

const examples = (page: Page, tag: string) => page.getByRole("tooltip", { name: `${tag} 的範例圖` });

/** 記下頁面向伺服器要範例圖的次數。 */
function countExampleRequests(page: Page) {
  const asked: string[] = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/api/tag-examples") asked.push(request.url());
  });
  return asked;
}

test("resting the pointer on a tag shows its three example pictures, and Esc hides them", async ({ page }) => {
  await chip(page, "long_hair").hover();
  const popover = examples(page, "long_hair");
  await expect(popover).toBeVisible();
  const pictures = popover.locator("img");
  await expect(pictures).toHaveCount(3);
  // 三張都真的載入了（不是破圖）。
  await expect(async () => {
    const widths = await pictures.evaluateAll(images => images.map(image => (image as HTMLImageElement).naturalWidth));
    expect(widths).toEqual([8, 8, 8]);
  }).toPass({ timeout: 5_000 });

  await page.keyboard.press("Escape");
  await expect(popover).toBeHidden();
});

test("a pointer that only passes over a tag asks for nothing", async ({ page }) => {
  const asked = countExampleRequests(page);
  await chip(page, "long_hair").hover();
  await page.waitForTimeout(100);
  await page.mouse.move(5, 5);
  await page.waitForTimeout(700);
  expect(asked).toEqual([]);
  await expect(examples(page, "long_hair")).toBeHidden();

  // 停久一點才抓，而且同一個 Tag 再看一次不再問伺服器。
  await chip(page, "long_hair").hover();
  await expect(examples(page, "long_hair").locator("img")).toHaveCount(3);
  await page.mouse.move(5, 5);
  await chip(page, "long_hair").hover();
  await expect(examples(page, "long_hair").locator("img")).toHaveCount(3);
  expect(asked).toHaveLength(1);
});

test("when Danbooru cannot be reached the popover says so instead of showing broken pictures", async ({ page }) => {
  await chip(page, EXAMPLES_DOWN).hover();
  const popover = examples(page, EXAMPLES_DOWN);
  await expect(popover).toContainText("暫時無法連線 Danbooru");
  await expect(popover.locator("img")).toHaveCount(0);
});

test("turning examples off in the settings stops them", async ({ page }) => {
  const asked = countExampleRequests(page);
  await page.getByRole("button", { name: "設定", exact: true }).click();
  await page.getByRole("checkbox", { name: "滑鼠停在 Tag 上時顯示範例縮圖" }).uncheck();
  await page.getByRole("button", { name: "×" }).click();

  await chip(page, "smile").hover();
  await page.waitForTimeout(800);
  await expect(examples(page, "smile")).toBeHidden();
  expect(asked).toEqual([]);

  // 設定會記住：重新開啟頁面後還是關著。
  await page.reload();
  await chip(page, "smile").hover();
  await page.waitForTimeout(800);
  await expect(examples(page, "smile")).toBeHidden();
});

test("the settings window is a real dialog: it holds focus, closes on Esc and gives focus back", async ({ page }) => {
  const opener = page.getByRole("button", { name: "設定", exact: true });
  await opener.click();
  const dialog = page.getByRole("dialog", { name: "設定" });
  await expect(dialog).toBeVisible();
  // 打開就把焦點移進視窗，不留在背後的頁面上。
  expect(await page.evaluate(() => Boolean(document.activeElement?.closest("dialog")))).toBe(true);

  // Tab 一直按也出不了視窗。
  for (let press = 0; press < 40; press += 1) await page.keyboard.press("Tab");
  expect(await page.evaluate(() => Boolean(document.activeElement?.closest("dialog")))).toBe(true);

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(opener).toBeFocused();
});

test("local network access is off by default; turning it on says a restart is needed and offers no pairing yet", async ({ page }) => {
  await page.getByRole("button", { name: "設定", exact: true }).click();
  const toggle = page.getByRole("checkbox", { name: "開啟區域網路連線" });
  await expect(toggle).not.toBeChecked();
  await toggle.click();
  await expect(toggle).toBeChecked();
  await expect(page.getByText("重新執行 start.cmd 才會生效")).toBeVisible();
  // 伺服器還沒有改成接受其他裝置，所以不能新增裝置。
  await expect(page.getByRole("button", { name: "新增裝置" })).toHaveCount(0);
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  await expect(page.getByText("重新執行 start.cmd 才會生效")).toHaveCount(0);
});

test("a device on the network sees the pairing screen, and after pairing has no settings button", async ({ page }) => {
  let paired = false;
  await page.route("**/api/lan/session", route =>
    route.fulfill({ json: { local: false, paired } }),
  );
  await page.route("**/api/lan/pair", route => {
    const code = route.request().postDataJSON().code;
    if (code !== "12345678") return route.fulfill({ status: 403, json: { detail: "配對碼不正確或已失效，請在電腦上重新產生。" } });
    paired = true;
    return route.fulfill({ json: { paired: true } });
  });
  await page.reload();
  const code = page.getByRole("textbox", { name: "配對碼" });
  await expect(code).toBeVisible();
  await expect(page.getByRole("button", { name: "設定", exact: true })).toHaveCount(0);

  await code.fill("00000000");
  await page.getByRole("button", { name: "配對", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("配對碼不正確");

  await code.fill("12345678");
  await page.getByRole("button", { name: "配對", exact: true }).click();
  await expect(chip(page, "long_hair")).toBeVisible();
  await expect(page.getByRole("button", { name: "設定", exact: true })).toHaveCount(0);
  // 區域網路來的裝置不能用 AI，所以「描述畫面（AI）」也不出現。
  await expect(page.getByText("描述畫面（AI）")).toHaveCount(0);
});

test("opening the link from the QR code pairs by itself and removes the code from the address", async ({ page }) => {
  let paired = false;
  await page.route("**/api/lan/session", route => route.fulfill({ json: { local: false, paired } }));
  await page.route("**/api/lan/pair", route => {
    paired = route.request().postDataJSON().code === "12345678";
    return route.fulfill(paired ? { json: { paired: true } } : { status: 403, json: { detail: "配對碼不正確或已失效。" } });
  });
  // 只改網址的 # 部分不會重新載入頁面，所以再載入一次，就像手機掃描後新開的頁面。
  await page.goto("/#pair=12345678");
  await page.reload();
  await expect(chip(page, "long_hair")).toBeVisible();
  expect(page.url()).not.toContain("pair=");
});

test("the settings show a QR code with the pairing code, and when each device was last used", async ({ page }) => {
  const device = (id: number, name: string, last_seen: number | null) => ({ id, name, created_at: 1_700_000_000, last_seen });
  await page.route("**/api/lan", route =>
    route.fulfill({
      json: {
        enabled: true,
        listening: true,
        urls: ["http://192.168.1.20:8766"],
        devices: [device(1, "Android Chrome", 1_700_100_000), device(2, "iOS Safari", null)],
      },
    }),
  );
  await page.route("**/api/lan/pairing", route => route.fulfill({ json: { code: "12345678", expires_in: 300 } }));
  await page.getByRole("button", { name: "設定", exact: true }).click();
  await expect(page.getByText("還沒使用過")).toBeVisible();
  await expect(page.getByText(/最後使用/)).toBeVisible();
  await page.getByRole("button", { name: "新增裝置" }).click();
  await expect(page.getByText("12345678")).toBeVisible();
  await expect(page.getByRole("img", { name: "用手機掃描就會自動配對" })).toBeVisible();
});

test("copying works without navigator.clipboard (a phone on http), and asks for a manual copy when nothing works", async ({ page }) => {
  // 手機用 http://192.168.x.x 連線時沒有 navigator.clipboard；先走舊方法。
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: undefined });
    (window as unknown as { copied: string[] }).copied = [];
    document.execCommand = (command: string) => {
      if (command !== "copy") return false;
      (window as unknown as { copied: string[] }).copied.push(document.getSelection()?.toString() ?? "");
      return true;
    };
  });
  await page.reload();
  await chip(page, "long_hair").click();
  await page.getByRole("button", { name: "複製 Prompt", exact: true }).click();
  await expect(page.getByText(/已複製/)).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { copied: string[] }).copied)).toEqual([expect.stringContaining("long_hair")]);

  // 舊方法也不行：跳出文字框讓使用者自己複製，文字已經選好。
  await page.evaluate(() => {
    document.execCommand = () => false;
  });
  await page.getByRole("button", { name: "複製 Prompt", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "手動複製" });
  await expect(dialog).toBeVisible();
  const field = dialog.getByRole("textbox");
  await expect(field).toHaveValue(/long_hair/);
  expect(await field.evaluate((element: HTMLTextAreaElement) => element.selectionEnd - element.selectionStart)).toBeGreaterThan(0);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("holding a tag with a finger puts it in the negative list, a quick tap adds it as usual", async ({ page }) => {
  const long = chip(page, "long_hair");
  const touch = { pointerType: "touch", pointerId: 7, isPrimary: true, bubbles: true };
  // 輕點：照目前的模式加入。
  await long.dispatchEvent("pointerdown", touch);
  await long.dispatchEvent("pointerup", touch);
  await long.click();
  await expect(long).toHaveAttribute("data-state", "positive");
  await long.click();
  await expect(long).not.toHaveAttribute("data-state", /./);

  // 按住不放：放進負面，放開後的那一下點擊不再切換回去。
  await long.dispatchEvent("pointerdown", touch);
  await page.waitForTimeout(650);
  await long.dispatchEvent("pointerup", touch);
  await long.click();
  await expect(long).toHaveAttribute("data-state", "negative");

  // 滑鼠按著不放不算長按。
  const short = chip(page, "short_hair");
  await short.dispatchEvent("pointerdown", { pointerType: "mouse", pointerId: 1, isPrimary: true, bubbles: true });
  await page.waitForTimeout(650);
  await expect(short).not.toHaveAttribute("data-state", /./);
});

test("on a phone-sized screen one column shows at a time, switched from the bar at the bottom", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const tabs = page.getByRole("navigation", { name: "切換畫面" });
  await expect(tabs).toBeVisible();
  // 一開始看到 Tag；分類和已選清單收起來。
  await expect(chip(page, "long_hair")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Tag 分類" })).toBeHidden();

  await chip(page, "long_hair").click();
  await expect(tabs.getByRole("button", { name: "已選 1" })).toBeVisible();

  // 手機沒有右鍵與 Shift：在 Tag 欄上方切到「加入負面」，再點就放進負面。
  await page.getByRole("group", { name: "點選 Tag 加入到" }).getByRole("button", { name: "加入負面" }).click();
  await chip(page, "short_hair").click();
  await expect(chip(page, "short_hair")).toHaveAttribute("data-state", "negative");

  await tabs.getByRole("button", { name: "分類" }).click();
  await expect(page.getByRole("navigation", { name: "Tag 分類" })).toBeVisible();
  await expect(chip(page, "long_hair")).toBeHidden();
  // 在分類裡選一頁會自動回到 Tag。
  await page.getByRole("button", { name: "常用 Tag 總覽" }).click();
  await expect(chip(page, "long_hair")).toBeVisible();

  await tabs.getByRole("button", { name: "已選 2" }).click();
  await expect(page.getByRole("heading", { name: /已選/ })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Tag 分類" })).toBeHidden();
});

test("on a wide screen there is no switching bar and every column shows", async ({ page }) => {
  await expect(page.getByRole("navigation", { name: "切換畫面" })).toBeHidden();
  await expect(page.getByRole("navigation", { name: "Tag 分類" })).toBeVisible();
});

test("a search the Tag Database cannot answer is guessed by the AI, and only real tags are offered", async ({ page }) => {
  const search = page.getByRole("combobox", { name: "找 Tag" });
  await search.fill(AI_QUERY);
  await search.press("Enter");
  const results = page.locator("#search-results");
  await expect(results.locator('.chip[data-tag="umbrella"]')).toBeVisible();
  await expect(results.locator('.chip[data-tag="not_a_real_tag"]')).toHaveCount(0);
});

test("describing a scene turns it into existing tags", async ({ page }) => {
  // 選項本身藏起來了，使用者點的是外面的文字。
  await page.locator(".query-mode label", { hasText: "描述畫面（AI）" }).click();
  await expect(page.getByRole("radio", { name: "描述畫面（AI）" })).toBeChecked();
  const box = page.getByRole("combobox", { name: "描述畫面" });
  await box.fill("教室裡微笑的長髮女學生");
  await box.press("Enter");
  const results = page.locator("#search-results");
  await expect(results.locator('.chip[data-tag="long_hair"]')).toBeVisible();
  await expect(results.locator('.chip[data-tag="smile"]')).toBeVisible();
  await expect(results.locator('.chip[data-tag="made_up_scene_tag"]')).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText("AI 產生了 2 個 Tag");
});
