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
在 Danbooru 內容中經常與某個 Danbooru Tag 一起出現的 Tag；兩者具有統計關聯，但語意不一定相近。它是 Danbooru 的即時統計，本機 Tag 資料庫就緒（離線）後不提供。
_Avoid_: 類似 Tag、相近 Tag

**相近 Tag（Similar Tag）**:
與某個 Danbooru Tag 在語意上接近、可替換或代表鄰近概念的 Tag；兩者不一定經常一起出現。由本機 Tag 資料庫依 Danbooru 的 Tag 群組頁（同一節、同一項）、Tag 上下層關係（同屬一個上層 Tag）與名稱中共同的少見字找出，不使用 AI；資料庫還沒下載或更新完成時不提供。
_Avoid_: 類似 Tag、相關 Tag

**推測結果（Inferred Result）**:
中文查詢沒有可靠的直接對應時，由系統推測且已驗證為現存 Danbooru Tag 的候選結果；它不代表 Danbooru 官方提供的翻譯或對應。
_Avoid_: 翻譯結果、精確結果

**AI 推測（AI Inference）**:
由使用者選定的推論來源產生、且不代表 Danbooru 官方關係或定義的內容來源標記；驗證候選是現存 Danbooru Tag，並不保證 AI 的語意判斷正確。
_Avoid_: 官方推薦、已驗證語意

**Tag 候選（Tag Candidate）**:
可能符合使用者查詢、且已驗證為現存 Danbooru Tag 的一個選項（本機 Tag 資料庫就緒後，「現存」指存在於最近一次下載的資料庫中）；有歧義時可以同時呈現多個 Tag 候選供使用者選擇。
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
使用者從搜尋結果、相關 Tag 與相近 Tag 中選取並累積的一組不重複 Danbooru Tag；它保留加入順序、可以重新排序，並依目前順序整組複製到其他工具或搜尋欄位。使用者可以建立多組具名的 Tag 清單（如角色、服裝、場景），其中恰有一組是作用中清單；加入、移除、重新排序、複製與匯入都作用於它。至少保留一組，名稱不可重複。複製時也可以合併勾選的多組清單，依清單順序串接並去除重複。每組清單分成正向與負面兩個區段（見負面 Tag）。
_Avoid_: 搜尋結果、推薦結果

**Tag 清單檔案（Tag List File）**:
用來匯入或匯出 Tag 清單的 UTF-8 純文字檔；內容可用空白、逗號或換行分隔，匯入後只保留不重複、有效且標準化的 Danbooru Tag 及其順序。匯入預設合併目前清單，使用者也可以明確選擇在確認後取代目前清單。
_Avoid_: 快取檔案、設定檔

**個人資料備份（Personal Data Backup）**:
保存本機對應、中文本機修訂、所有 Tag 清單（含負面 Tag、Tag 權重與哪一組是作用中）、Prompt 預設與非機密設定的 JSON 檔案；它明確排除 API Key、網路快取與 AI 快取。匯入前須預覽，無衝突資料可以合併，有衝突時預設保留目前版本且不得靜默覆蓋。
_Avoid_: Tag 清單檔案、完整系統備份

**Danbooru 搜尋字串（Danbooru Search String）**:
以空白分隔 Tag 清單內容、可貼入 Danbooru 搜尋欄位的文字表示。
_Avoid_: Prompt 字串

**Prompt 字串（Prompt String）**:
以逗號加空格分隔 Tag 清單內容、可貼入 AI 繪圖工具（如 ComfyUI、A1111）的文字表示。Tag 內的括號（如 `ganyu_(genshin_impact)`）預設跳脫為 `\(` `\)`，避免被繪圖工具當成權重語法；底線預設保留，使用者可選擇轉為空格。使用者可選擇依 Tag 分類排序（人數 → 角色 → 作品 → 畫師 → 頭髮 → 眼睛 → 身體 → 表情 → 服裝 → 飾品 → 動作姿勢 → 構圖視角 → 背景場景 → 物件 → 其他 → 畫風品質，同組內保留清單順序；這也是開啟「依分類排列」時清單的顯示順序），並可在前後加上自己的前綴與後綴文字（如品質詞），前後綴照原文輸出、不跳脫也不加入 Tag 清單。無法確認 Danbooru 分類的 Tag 依名稱判斷 Tag 分類。有 Tag 權重的 Tag 輸出為 `(tag:1.2)`（括號跳脫先於權重包裹，權重為 1 時輸出原 Tag），使用者也可以對整組正向 Tag 套用一個整組權重 `(tag1, tag2:1.2)`。負面 Tag 另外輸出為獨立的負面 Prompt 字串，使用各自的前後綴。Danbooru 搜尋字串永遠只含正向 Tag，且不含權重。
_Avoid_: Danbooru 搜尋字串

**本機 Tag 資料庫（Tag Database）**:
從 Danbooru 一次下載、存在本機的 Tag 快照：所有有貼文的一般與 meta Tag、貼文數至少 100 的角色與作品 Tag，連同指向它們的 Tag 別名、wiki 上的其他語言名稱、Tag 上下層關係與 Danbooru 的 Tag 群組頁；畫師不下載。第一次完整下載完成後，搜尋、驗證、清單分析、圖片匯入都只查它（離線），不再連 Danbooru；超過 7 天或使用者按「立即更新」時重新下載，只有全部下載成功才取代舊資料。貼文數至少 100 的一般 Tag 由使用者選定的 AI 在背景分批翻成中文名稱，可暫停、可續翻，已有的中文名稱（含本機修訂）不會被覆蓋。它是快取，不屬於個人資料備份。
_Avoid_: 離線包、完整 Danbooru 鏡像

**Tag 分類（Tag Group）**:
比 Danbooru 分類更細的分組，用來排列與瀏覽 Tag。角色、作品、畫師沿用 Danbooru 分類；Danbooru 的 meta 併入「畫風品質」；其餘（Danbooru 的一般 Tag）依本機規則表分成人數、頭髮、眼睛、身體、表情、服裝、飾品、動作姿勢、構圖視角、背景場景、物件、畫風品質，規則認不得的歸「其他」。它由規則即時算出、不儲存，同一個 Tag 永遠落在同一組，也不需要網路或 AI；分錯時只影響排列，不影響 Tag 本身。
_Avoid_: Danbooru 分類（category）、Tag 類型

**分類瀏覽（Group Browsing）**:
不必先想關鍵字，直接依 Tag 分類挑選內建的常用 Tag。每組最多 20 個，列出前會向 Danbooru 確認仍存在，因此結果仍是 Tag 候選；中文名稱優先使用快取（含本機修訂），沒有時使用內建的簡短中文名稱。
_Avoid_: 推薦結果、AI 推測

**Tag 群組頁瀏覽（Tag Group Page Browsing）**:
依 Danbooru 手工整理的 `tag_group:` Wiki 頁（髮型、服裝、姿勢……）逐節列出 Tag，讓使用者直接點選。頁面依主題放在左側書架上，只列出貼文數至少 100 的一般與 meta Tag，同一節內依貼文數排列；遊戲、公司、繪圖軟體等列作品或廠商的頁面不列出。資料來自本機 Tag 資料庫，不連 Danbooru、不用 AI；資料庫還沒下載完成時只有分類瀏覽的常用 Tag。
_Avoid_: 推薦結果、相近 Tag

**點選模式（Pick Mode）**:
點一下 Tag 時要加入正向還是負面區段的設定；再點一下同一個 Tag 會把它移出清單，右鍵則一律加入負面。
_Avoid_: 篩選

**即時建議（Search Suggestion）**:
邊輸入邊列出的 Tag 候選，只查本機 Tag 資料庫（名稱、別名、其他語言名稱與已快取的中文名稱），不連 Danbooru 也不用 AI；按 Enter 才做完整搜尋，那時才可能使用 AI 推測。
_Avoid_: 自動完成（Danbooru autocomplete）、AI 推測

**負面 Tag（Negative Tag）**:
放在 Tag 清單負面區段、用來告訴 AI 繪圖工具「不要出現」的標準 Danbooru Tag。同一組清單中，一個 Tag 只會在正向或負面其中一個區段；把它加入另一個區段會把它從原區段移走。
_Avoid_: 排除詞、黑名單

**Tag 權重（Tag Weight）**:
使用者對清單中單一 Tag 設定的強度，範圍 0.1 到 2.0，預設 1（不輸出）。權重跟著 Tag 保存，移出清單後即消失，編輯清單時不會遺失。
_Avoid_: 優先順序

**Prompt 預設（Prompt Preset）**:
使用者命名並保存的 Prompt 字串輸出選項組合（跳脫括號、底線轉空格、分類排序、整組權重、正負面前後綴）。它存在本機資料庫，因此 ComfyUI 節點等其他工具也能依名稱使用。
_Avoid_: 範本、設定檔

**場景描述（Scene Description）**:
使用者用一整句自然語言描述想畫的畫面，由使用者選定的 AI 拆解成多個 Tag 候補。它是與中文查詢分開的入口：結果一律是 AI 推測，且已驗證為現存 Danbooru Tag，使用者逐一確認後才加入清單。
_Avoid_: 中文查詢、自動翻譯

**冷門 Tag（Rare Tag）**:
Danbooru 貼文數少於門檻（目前為 100）的 Tag；以 Danbooru 資料訓練的模型通常不認得它，只作為提示，不阻擋使用。查無資料的 Tag（不存在、已棄用或沒有貼文，也可能是暫時無法連線；離線時也包括不在本機 Tag 資料庫中的畫師與冷門角色、作品）另標為查無。
_Avoid_: 無效 Tag

**衝突提示（Conflict Hint）**:
清單中通常互相抵觸的正向 Tag 組合，例如不同的人數標籤、`solo` 與多人、髮長、姿勢等。它只提醒，不移除也不阻擋；髮色與瞳色刻意不檢查，因為多色角色很常見。
_Avoid_: 錯誤、驗證失敗

**圖片匯入（Image Import）**:
從 PNG 圖片內嵌的 ComfyUI 或 A1111 提示詞，拆出 Tag 並合併進作用中清單。只接受 PNG；提示詞中的權重會轉為 Tag 權重，經 Danbooru 驗證不存在的詞會略過並回報，不加入清單。匯入只會新增：清單中已有的 Tag 會留在原本的區段，既不換區段也不改權重。
_Avoid_: 圖片辨識、反推 Tag
