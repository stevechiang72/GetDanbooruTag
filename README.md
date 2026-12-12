# Danbooru Tag Explorer

用點選的方式挑 Danbooru Tag，看得到中文名稱，挑好就能複製成 AI 繪圖用的 Prompt。

- 左邊依分類（人物、頭髮、服裝、姿勢……）瀏覽 Tag，或直接用中文、英文、別名搜尋。
- 中間點一下就加入、再點一下移除，按右鍵（或 Shift+點擊）加入負面 Tag。
- 右邊是已選的 Tag：可以調整權重與順序，即時預覽 Prompt，一鍵複製。

只能在 Windows 上使用。有兩種版本：

| | 離線版 | 完整版 |
|---|---|---|
| 取得方式 | 到 [Releases](../../releases) 下載 zip | 從這個 repo 執行 `start.cmd` |
| 需要安裝 | 不用（解壓縮就能執行） | Python 3、Node.js |
| Tag 資料 | 內附固定的一份 | 從 Danbooru 下載，每 7 天更新 |
| 中文名稱 | 內附約 2.5 萬個 | 內附之外，其他 Tag 由 AI 補翻 |
| AI 功能 | 沒有 | 用描述找 Tag、推測找不到的詞、翻譯 |
| 相關 Tag | 沒有（需要連網） | 有 |

## 功能

**找 Tag**
- 邊打邊找，可以用中文（繁體、簡體都行）、英文、別名、其他語言名稱；按 ↑↓ 選擇、Enter 加入、Shift+Enter 加入負面，按 `/` 回到搜尋框。
- 「接著可以選」：選了一個 Tag 之後，列出相似的 Tag（離線也能用）或 Danbooru 上常一起出現的 Tag。
- 完整版：滑鼠停在 Tag 上，會顯示幾張 Danbooru 上全年齡、評分高的範例縮圖（可在「設定」關閉）。
- 「最近用過」與「★ 我的收藏」：在任何一顆 Tag 上按 ☆ 就能收藏。
- 完整版可以用一段中文描述畫面，由 AI 推測 Tag；推測出的 Tag 都會先向 Danbooru 確認真的存在。

**整理清單**
- 可以建立多組清單（例如角色、服裝、場景），每組分成正向與負面兩區，還能「另存一份」。
- 拖曳或按 Alt+←/→ 調整順序；每個 Tag 都可以調權重（直接輸入，或滑鼠停在權重的 −、數字、＋ 上滾滾輪），複製出來就是 `(tag:1.2)` 的格式。
- 每一步都能用 Ctrl+Z 復原、Ctrl+Y 重做。
- 衝突提示：例如同時選了「長髮」和「短髮」會提醒，並提供一鍵移除。冷門、查無的 Tag 也會標出來。

**LoRA**
- 每組清單有自己的觸發詞欄位，內容照原樣放在 Prompt 最前面，`<lora:名稱:0.8>`、`(sks:1.2)` 都不會被改動。
- 觸發詞裡剛好是 Tag 的詞會自動選進清單，Prompt 裡不會重複出現。
- 常用的觸發詞可以存成「LoRA 預設」，在其他清單一鍵套用。

**輸出與匯入**
- 複製 Prompt：可以依分類排序、跳脫括號、底線轉空格、加前綴與後綴、存成 Prompt 預設；點一下預覽也能直接複製。
- 合併多組清單一起複製，或複製成 Danbooru 搜尋用的格式。
- 從 ComfyUI 或 A1111 產生的 PNG 匯入 Prompt，可以一次匯入多張，也可以直接拖進右側欄；也能匯入、匯出 .txt。
- 「設定 → 個人資料備份」可以匯出、還原清單、收藏、預設與本機對應，不包含 API Key。

## 離線版

1. 到 [Releases](../../releases) 下載 `DanbooruTagExplorer-offline.zip`，解壓縮到任意資料夾。
2. 執行 `DanbooruTagExplorer.exe`。
   - 程式沒有數位簽章，Windows SmartScreen 可能會警告：按「其他資訊」→「仍要執行」。
   - 需要 Microsoft Edge WebView2（Windows 11 內建）；沒有的話會改用預設瀏覽器開啟。

你的清單與設定存在 `%LOCALAPPDATA%\DanbooruTagExplorerStandalone`。換新版本時，如果新版內附的 Tag 資料比較新，第一次開啟就會自動換上，清單、收藏、最近用過與設定都會保留。

## 完整版

需要 Windows、[Python 3](https://www.python.org/downloads/)（含 `py` 啟動器）與 [Node.js](https://nodejs.org/)。

```powershell
git clone <這個 repo 的網址>
cd GetDanbooruTag
.\start.cmd
```

`start.cmd` 第一次執行時會建立 Python 虛擬環境、安裝套件並建置介面，之後會開啟 <http://127.0.0.1:8766>。需要先裝 Python 3 與 Node.js（只在要建置介面時才用到）。如果是把整個資料夾從別台電腦複製過來，裡面的 `.venv` 會失效，`start.cmd` 偵測到後會自動刪掉重建；缺少 Python 或 Node.js 時會直接告訴你去哪裡下載。服務預設只在這台電腦上提供（127.0.0.1）。想讓同網路的手機或電腦也能用，到「設定 → 區域網路連線」開啟後重新執行 `start.cmd`，其他裝置輸入電腦上顯示的配對碼，或用手機相機掃描設定裡的 QR 碼即可（見 ADR 0024；連線沒有加密，請只在信任的網路使用）。

第一次開啟後，程式會在背景下載 Danbooru 的 Tag 資料（約 14 萬個 Tag），下載完成後搜尋就不再需要連線。

**AI 設定（可以不設）：** 在「設定」選擇 AI 服務（本機 Strata、Gemini 或 OpenRouter）並填入 API Key。

- API Key 存在 Windows 認證管理員，不會寫進資料庫、備份或記錄檔。
- AI 只用在：Danbooru 找不到時推測 Tag、用描述找 Tag、翻譯中文名稱。
- 選定的 AI 失敗時不會改用其他服務。

## ComfyUI 節點

`comfyui_node/danbooru_tag_explorer` 是一個 ComfyUI 自訂節點，執行工作流程時會直接讀取目前的清單，輸出正向與負面 Prompt，不必複製貼上。清單和 Prompt 預設都是從下拉選單直接選。安裝方式見 [它的說明](comfyui_node/README.md)。

## 開發

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest      # 後端測試（不會碰到你的資料庫）
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe
cd frontend; npm ci; npm test; npm run build
npm run test:e2e                          # 介面測試（用已安裝的 Google Chrome）
```

- 後端是 FastAPI（`backend/app`），前端是 React + TypeScript + Vite（`frontend/src`），資料存在一個 SQLite 檔。
- 離線版用 `build_standalone.cmd` 打包，需要先有一份下載完成的本機 Tag 資料庫。Tag 資料超過 7 天時會停下來提醒先更新（確定要用舊資料就加 `--allow-old-data`）；發布說明裡關於 Tag 資料的段落會寫在 `dist-standalone\release-notes-data.md`。
- 用語定義在 [CONTEXT.md](CONTEXT.md)，設計決策在 [docs/adr](docs/adr)，開發規範在 [AGENTS.md](AGENTS.md)。
