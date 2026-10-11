# Danbooru Tag List（ComfyUI 節點）

把 Danbooru Tag Explorer 目前的 Tag 清單，直接變成 ComfyUI 的正向與負面提示詞，不必再複製貼上。

## 安裝

1. 把整個 `danbooru_tag_explorer` 資料夾複製（或建立符號連結）到 `ComfyUI/custom_nodes/`。
2. 重新啟動 ComfyUI。節點在 **Danbooru Tag Explorer → Danbooru Tag List**。
3. 使用前先執行本專案的 `start.cmd`，讓 `http://127.0.0.1:8765` 在執行中。

節點只用 Python 標準函式庫，不需要安裝額外套件。

## 輸入與輸出

| 輸入 | 說明 |
| --- | --- |
| `base_url` | Tag Explorer 的位址，預設 `http://127.0.0.1:8765`。 |
| `preset` | Prompt 預設名稱（在 Tag Explorer 裡按「另存」建立）。留空使用預設選項。 |
| `tag_lists` | 每行一個 Tag 清單名稱，多行會依序合併。留空使用目前作用中的清單。 |

輸出 `positive` 與 `negative` 都是 STRING，接到 CLIP Text Encode 的 `text` 輸入即可。權重會輸出成 `(tag:1.2)`，括號已跳脫。

每次執行工作流程時都會重新讀取清單，所以在 Tag Explorer 修改清單後直接再按一次 Queue 就會生效。

## 疑難排解

- 「無法連線至 Danbooru Tag Explorer」：確認 `start.cmd` 正在執行，且 `base_url` 的連接埠正確。
- 「找不到這個 Prompt 預設 / Tag 清單」：名稱需與 Tag Explorer 中完全相同。
