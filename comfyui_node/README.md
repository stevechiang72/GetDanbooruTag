# Danbooru Tag List（ComfyUI 節點）

把 Danbooru Tag Explorer 目前的 Tag 清單，直接變成 ComfyUI 的正向與負面提示詞，不必再複製貼上。

## 安裝

1. 把整個 `danbooru_tag_explorer` 資料夾複製（或建立符號連結）到 `ComfyUI/custom_nodes/`。
2. 先執行本專案的 `start.cmd`，讓 `http://127.0.0.1:8766` 在執行中，再重新啟動 ComfyUI。節點在 **Danbooru Tag Explorer → Danbooru Tag List**。

節點只用 Python 標準函式庫，不需要安裝額外套件。

## 輸入與輸出

**Danbooru Tag List**（下拉選單）

| 輸入 | 說明 |
| --- | --- |
| `tag_list` | 要用的 Tag 清單。「（作用中清單）」是 Tag Explorer 目前開著的那一份。 |
| `tag_list_2`、`tag_list_3` | 想合併更多清單時再選，會依序接在後面；不用就選「（不使用）」。要合併時，`tag_list` 請選清單名稱，不要選作用中清單。 |
| `preset` | Prompt 預設（在 Tag Explorer 裡按「另存」建立）。「（預設選項）」表示不套用預設。 |
| `base_url` | Tag Explorer 的位址，預設 `http://127.0.0.1:8766`。 |

選單裡的清單和預設，是 ComfyUI 載入節點時向 Tag Explorer 讀的。在 Tag Explorer 新增或改名之後，在 ComfyUI 按 **R**（重新整理節點定義）或重新載入頁面，選單就會更新。Tag Explorer 沒開時選單只有「（作用中清單）」和「（預設選項）」，開啟後按 R 即可。

如果 Tag Explorer 不在預設位址，啟動 ComfyUI 前設定環境變數 `DANBOORU_TAG_EXPLORER_URL`（例如 `http://127.0.0.1:8770`），選單才會從那裡讀。

**Danbooru Tag List（手動輸入名稱）**：舊版的節點，保留給之前存好的工作流程。`preset` 打 Prompt 預設名稱（留空不套用），`tag_lists` 每行打一個清單名稱（留空使用作用中清單）。

輸出 `positive` 與 `negative` 都是 STRING，接到 CLIP Text Encode 的 `text` 輸入即可。權重會輸出成 `(tag:1.2)`，括號已跳脫。

每次執行工作流程時都會重新讀取清單，所以在 Tag Explorer 修改清單後直接再按一次 Queue 就會生效。

## ComfyUI 在另一台電腦

Tag Explorer 預設只接受本機。ComfyUI 在區網的另一台電腦時：

1. 在 Tag Explorer 所在的電腦，到「設定 → 區域網路連線」開啟（要重新執行 `start.cmd`），再按「新增裝置」取得 8 位數配對碼。
2. 在 ComfyUI 那台電腦的 PowerShell 換出 token（位址換成設定裡顯示的網址，`code` 填配對碼，5 分鐘內有效、只能用一次）：

   ```powershell
   (Invoke-RestMethod -Method Post http://192.168.1.20:8766/api/lan/pair -ContentType application/json -Body '{"code":"12345678","name":"ComfyUI","return_token":true}').token
   ```
3. 啟動 ComfyUI 前設定環境變數 `DANBOORU_TAG_EXPLORER_TOKEN` 為這個 token，並設定 `DANBOORU_TAG_EXPLORER_URL` 與節點的 `base_url` 為同一個網址。

token 刻意不放在節點的輸入欄位，因為輸入欄位會存進工作流程檔和 ComfyUI 產生的 PNG。token 和手機配對一樣會出現在設定的裝置清單裡，按「移除」就會失效。連線沒有加密，請只在信任的網路使用（ADR 0024）。

## 疑難排解

- 「無法連線至 Danbooru Tag Explorer」：確認 `start.cmd` 正在執行，且 `base_url` 的連接埠正確。
- 「找不到這個 Prompt 預設 / Tag 清單」：清單或預設在 Tag Explorer 裡被改名或刪掉了。在 ComfyUI 按 R 重新整理後重新選。手動輸入的節點則要打得和 Tag Explorer 中完全相同。
