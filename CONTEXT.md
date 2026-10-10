# Danbooru Tag Explorer

這個領域描述使用者如何以中文或英文尋找 Danbooru Tag，並探索與查詢結果有統計關聯或語意相近的其他 Tag。

## Language

**Danbooru Tag**:
Danbooru 使用的標準英文標籤識別名稱；它可以另有別名或其他語言名稱。
_Avoid_: 關鍵字、搜尋詞

**Tag 別名（Tag Alias）**:
指向標準 Danbooru Tag 的替代或舊名稱；它可以解釋搜尋如何命中，但不加入 Tag 清單，也不作為複製輸出。
_Avoid_: Danbooru Tag、Tag 候選

**已棄用 Tag（Deprecated Tag）**:
Danbooru 已標記為不應繼續使用的 Tag；它只在精確命中時作為警告資訊出現，不得成為 Tag 候選、推薦內容或 Tag 清單項目。
_Avoid_: Tag 別名、有效 Tag

**中文查詢（Chinese Query）**:
使用者以繁體或簡體中文輸入、用來尋找一個 Danbooru Tag 概念的文字；繁簡變體表達相同意圖時應取得一致候選，同時保留原始輸入供介面顯示。它不是等待系統自動拆成多個 Tag 的自然語句描述。
_Avoid_: 中文翻譯、Danbooru Tag

**英文查詢（English Query）**:
使用者以英文輸入、用來尋找一個 Danbooru Tag 概念的文字；比對時忽略大小寫、將一般空白正規化為底線，並可透過 Tag 別名或拼字修正命中標準 Tag。它不是等待系統自動拆成多個 Tag 的自然語句描述。
_Avoid_: 英文描述句、Danbooru Tag

**本機對應（Local Mapping）**:
使用者透過「記住此對應」明確保存的中文查詢與一個或多個標準 Danbooru Tag 之間的關係；它屬於個人詞庫，不代表 Danbooru 官方翻譯，也不會因一般點選自動建立。搜尋時它優先於 Danbooru 多語資料與 AI 推測，但不隱藏其他來源的候選。
_Avoid_: 官方翻譯、自動學習

**相關 Tag（Related Tag）**:
在 Danbooru 內容中經常與某個 Danbooru Tag 一起出現的 Tag；兩者具有統計關聯，但語意不一定相近。
_Avoid_: 類似 Tag、相近 Tag

**相近 Tag（Similar Tag）**:
與某個 Danbooru Tag 在語意上接近、可替換或代表鄰近概念的 Tag；兩者不一定經常一起出現。
_Avoid_: 類似 Tag、相關 Tag

**推測結果（Inferred Result）**:
中文查詢沒有可靠的直接對應時，由系統推測且已驗證為現存 Danbooru Tag 的候選結果；它不代表 Danbooru 官方提供的翻譯或對應。
_Avoid_: 翻譯結果、精確結果

**AI 推測（AI Inference）**:
由使用者選定的推論來源產生、且不代表 Danbooru 官方關係或定義的內容來源標記；驗證候選是現存 Danbooru Tag，並不保證 AI 的語意判斷正確。
_Avoid_: 官方推薦、已驗證語意

**Tag 候選（Tag Candidate）**:
可能符合使用者查詢、且已驗證為現存 Danbooru Tag 的一個選項；有歧義時可以同時呈現多個 Tag 候選供使用者選擇。
_Avoid_: 唯一答案

**中文名稱（Chinese Name）**:
用來快速辨識 Danbooru Tag 的簡短中文名稱；它可以是可靠的直接對應，也可以是有明確標示的推測內容。
_Avoid_: 中文說明、官方譯名

**中文說明（Chinese Description）**:
協助使用者理解並區分 Danbooru Tag 的一句中文解釋；它補充中文名稱，但不是 Tag 本身的名稱。
_Avoid_: 中文名稱、Tag 名稱

**本機修訂（Local Revision）**:
使用者對中文名稱或中文說明所做並保存的人工修改；它優先於 AI 內容，不會被重新推測覆蓋，只有使用者明確還原時才移除。
_Avoid_: AI 推測、官方翻譯

**Tag 清單（Tag List）**:
使用者從搜尋結果、相關 Tag 與相近 Tag 中選取並累積的一組不重複 Danbooru Tag；它保留加入順序、可以重新排序，並依目前順序整組複製到其他工具或搜尋欄位。
_Avoid_: 搜尋結果、推薦結果

**Tag 清單檔案（Tag List File）**:
用來匯入或匯出 Tag 清單的 UTF-8 純文字檔；內容可用空白、逗號或換行分隔，匯入後只保留不重複、有效且標準化的 Danbooru Tag 及其順序。匯入預設合併目前清單，使用者也可以明確選擇在確認後取代目前清單。
_Avoid_: 快取檔案、設定檔

**個人資料備份（Personal Data Backup）**:
保存本機對應、中文本機修訂、目前 Tag 清單與非機密設定的 JSON 檔案；它明確排除 API Key、網路快取與 AI 快取。匯入前須預覽，無衝突資料可以合併，有衝突時預設保留目前版本且不得靜默覆蓋。
_Avoid_: Tag 清單檔案、完整系統備份

**Danbooru 搜尋字串（Danbooru Search String）**:
以空白分隔 Tag 清單內容、可貼入 Danbooru 搜尋欄位的文字表示。
_Avoid_: Prompt 字串

**Prompt 字串（Prompt String）**:
以逗號加空格分隔 Tag 清單內容、可貼入 AI 繪圖工具（如 ComfyUI、A1111）的文字表示。Tag 內的括號（如 `ganyu_(genshin_impact)`）預設跳脫為 `\(` `\)`，避免被繪圖工具當成權重語法；底線預設保留，使用者可選擇轉為空格。使用者可選擇依 Danbooru 分類排序（人數 Tag → 角色 → 作品 → 畫師 → 一般 → meta，同組內保留清單順序），並可在前後加上自己的前綴與後綴文字（如品質詞），前後綴照原文輸出、不跳脫也不加入 Tag 清單。無法確認分類的 Tag 視為一般 Tag。目前不包含權重或負面 Prompt 語法。
_Avoid_: Danbooru 搜尋字串
