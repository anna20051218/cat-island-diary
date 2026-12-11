# CatIsland 貓島日誌 V3 完整更新報告

## 更新範圍

V3 新增初始貓咪選擇、重製遊戲、三場景與場景配置、平滑 rAF 貓咪移動與走路素材、旅行退場、隨機氣泡、六隻進化、形態切換、撫摸與逗貓棒、每日冷卻與 Combo、花園撿幣、親密度與每日小目標、獨立音樂／音效開關及 Logo。先前迭代設定成貓外觀依等級而變；本次修正將「成貓等級」與「已解鎖進化形態」分離，Lv.3 不再自動使用進化圖。

本次最終修正包括：Logo 按素材比例放大；以跟隨 pointermove 的 DOM 圖片游標取代不可靠的 2048px 原生游標；以隨機獨立座標和每貓獨立排程持續散步；移除未收集剪影上的問號覆層及圖鑑位置狀態字；初始選擇限制橘橘／小墨；進化須已收集、Lv.3 以上、持有 10 朵小花並由玩家確認，後端在存檔鎖內扣花；六組進化靜止／走路圖新增透明留白和腳底基準標準化衍生圖。桌面游標位置及場景座標變化由真實 Chromium 實際記錄。

原有金幣、背包、圖鑑、養成、簽到、旅行、明信片、商店、友情兌換及旅遊獎勵規則保留。

## 新增與修改檔案

- 修改：`app.py`、`static/app.js`、`static/game.css`、`templates/index.html`、`README.txt`、`tests/test_game.py`、`tests/test_browser.py`、`tests/run_checks.py`。
- 本次另修改：`game_catalog.py`、`UPDATE_REPORT_V3.md`。
- 更新：`README.txt`、`UPDATE_REPORT_V3.md`。
- 新增衍生素材：`static/assets/ui/cursors/pet_hand_64.png`、`cat_wand_64.png`，以及 `static/assets/cats/normalized/` 下六組進化靜止／走路圖。
- 原始圖片、音檔均未覆蓋；正式 `save_data.json` 測試期間不會被測試伺服器使用。

花花的既有貓咪 ID `calico` 維持不變，後端與前端映射到 `flower_walk.png`、`flower_evo.png` 與 `flower_evo_walk.png`。

## 存檔遷移

`schema_version` 升至 4。遷移集中於 `migrate_save()`，冪等且不會重置已有資料：

- `initial_choice_confirmed`：舊玩家依既有圖鑑判定為已完成，新存檔預設未完成。
- `cat_profiles`：補齊 `{growth, level, intimacy, evolution_unlocked, form}`。
- 遷移只保留明確為布林 `true` 的 `evolution_unlocked`；不依等級推斷已進化，普通外觀玩家不會被追扣小花。
- 初始選擇 API 僅接受 `orange`、`tuxedo`；舊收藏（包括 `calico`）完整保留。
- `scene_assignments`：未設定的既有貓咪遷移至 `living_room`。
- `daily_interactions`：依台灣時間日期建立每日互動次數、冷卻及 Combo 狀態。
- `garden_walk`：依台灣時間日期建立花園每日次數與冷卻。
- `daily_tasks`：依台灣時間日期建立進度及領取狀態。
- `active_cats`：保留相容欄位，只包含客廳貓咪。

所有讀取、遷移、獎勵與寫入仍在 `save_lock()` 與 `atomic_save()` 保護下執行。重製僅在後端收到明確確認後，以全新資料取代遊戲存檔，並不會操作瀏覽器其他網站資料。

## 平衡設定

| 功能 | 數值 |
|---|---|
| 撫摸 | 每隻每日 10 次、冷卻 3 秒、金幣 1–3、成長 2–5、親密度 2 |
| 逗貓棒 | 每隻貓各自達 Lv.3 解鎖、每日 5 次、冷卻 5 秒、金幣 2–5、成長 4–8、親密度 3 |
| Combo | 有效互動間隔 20 秒內累積三次，第三次額外金幣 5、成長 5 |
| 花園撿幣 | 每隻每日 5 次、冷卻 10 秒、金幣 1／2／3／5 |
| 親密度稱號 | 0–19 初次見面；20–49 漸漸熟悉；50–99 好朋友；100–199 心有靈犀；200+ 命定夥伴 |
| 每日任務 | 撫摸 3 次＋5 金幣；餵食 1 次＋5 金幣；花園 2 次＋5 金幣；逗貓棒 2 次＋10 金幣 |

## 進化名稱

- orange：暖陽花冠領主
- tuxedo：星夜紳士伯爵
- gray：雲朵夢境精靈
- calico：櫻粉花神使者
- siamese：森林茶會占星師
- star：銀河星願守護神

進化需已收集、達 Lv.3 且持有至少 10 朵小花。玩家確認後由後端在鎖定交易內恰好扣除 10 朵；重複請求拒絕且不再扣花。進化後可自由切換普通／進化形態，不影響等級、成長、親密度或場景。

成長階段為 Lv.1–2 幼貓、Lv.3–10 成貓；成貓外觀仍用普通圖，僅手動解鎖後使用 evo 衍生素材。所有等級成長在 Lv.10 封頂。

旅行選項僅有鼠尾草森林樹屋、櫻粉花見山丘、霧藍星光燈塔、棉花糖海灘及貝殼小鎮。舊明信片內容保留。

## 測試與驗收

最終驗收使用 Python unittest、PIL、真正 Flask HTTP 伺服器及 Playwright Chromium。測試存檔位於 TemporaryDirectory，不會寫入正式 `save_data.json`。

主要指令：

```powershell
python -m py_compile app.py game_catalog.py save_storage.py tests/test_game.py tests/test_storage.py tests/test_browser.py tests/run_checks.py
node --check static/app.js
python -m tests.run_checks
```

桌面與手機尺寸涵蓋 1440×900、390×844、320×568、844×390。瀏覽器截圖位於 `artifacts/`。

最終驗收數字、正式存檔 SHA-256、備份驗證及 ZIP 解壓結果記錄在本報告末段，並以 `artifacts/test-summary.json` 為自動化來源。

## 最終修正驗收與交付

- 完整指令：`python -m py_compile app.py game_catalog.py save_storage.py tests/test_game.py tests/test_storage.py tests/test_browser.py tests/run_checks.py`、`node --check static/app.js`、`python -m tests.run_checks`。
- 實際結果：84 項通過、0 失敗、0 錯誤、0 跳過；Python 編譯與 JavaScript 語法檢查通過。
- 測試執行於隔離 Flask HTTP server／TemporaryDirectory 存檔，Chromium 視窗含桌面 1440×900、手機直向 390×844／320×568、橫向 844×390。
- 游標操作修正根因：先前的全域事件攔截把互動模式錯誤擴大成整站點擊鎖；全域游標樣式也未限制在舞台。現改由舞台命中區域控制單一 DOM 游標，移除全域攔截；按鈕、選單、場景操作及彈窗均可照常使用。
- Chromium 實際驗證 64×64 手／逗貓棒圖片只在小屋舞台顯示、移到側欄與舞台操作區即隱藏並恢復系統游標；十次直接互切、同模式取消、切換頁面再返回、五場景切換、彈窗、滑鼠離開頁面及游標不攔截點擊均通過。觸控尺寸不顯示自訂滑鼠圖層。
- 三場景重複切換驗證每隻貓座標變化，且動畫迴圈啟動次數不增加。精確取樣記錄在 `artifacts/scene-coordinate-verification.json`；桌面游標與場景截圖在 `artifacts/custom-cursor-desktop.png`、`artifacts/scene-walking-desktop.png`，另有 `artifacts/logo-mobile.png`、`artifacts/mobile-touch-mode.png`。
- 本次新增游標驗收截圖：`artifacts/cursor-pet-on-stage.png`、`artifacts/cursor-wand-on-stage.png`、`artifacts/cursor-normal-on-menu.png`、`artifacts/cursor-hidden-with-modal.png`；完整逐項結果及正式存檔保護資訊記錄於 `artifacts/test-summary.json`。
- Logo 原圖 2752×1536；Chromium 測得桌面顯示寬約 162px，手機依寬度縮放，長寬比保持不變。
- 六組進化靜止／行走衍生圖均為 2752×1536，透明可見範圍等高且腳底同落於 y=1460；原素材未改寫。兩個游標素材為透明 64×64 PNG。
- 進化後端條件與花朵扣除由 `@game_transaction` 鎖定；Lv.2／9 朵拒絕、Lv.3／10 朵成功，併發重複請求僅一筆成功並只扣 10 朵。舊版明確解鎖保留，單靠 Lv.3 不會解鎖。
- 初始選擇 API 與 UI 僅接受橘橘／小墨；手動提交 calico 被拒絕，既有 calico 收藏遷移保留。
- 沒有刪除任何既有程式、存檔或原始素材。本輪修改 `static/app.js`、`static/game.css`、`templates/index.html`、`tests/test_browser.py`、`tests/run_checks.py`、`README.txt`、`UPDATE_REPORT_V3.md`；沒有再新增或覆蓋圖片素材。
- 本輪修改前快照：`backups/pre-cursor-mode-fix-20261201-2356`。SHA-256 manifest 通過。
- 正式 `save_data.json` 修改前、測試前後 SHA-256 均為 `F4DABC2D11A1AF541986862DAAC0C50C5E8B7C7476F8357C57E08C9055B7166A`。測試使用隔離存檔；原始靜態素材未變更。
- 最終 ZIP：`C:\Users\Jerry\Desktop\CatIsland_v3_1201_FINAL_V3.zip`；含完整 `CatIsland/` 根目錄與 455 個檔案。所有項目均實際通過 CRC 驗證及解壓；必要的存檔、備份、報告、測試與游標驗收截圖均存在。

真人後續驗收建議：在使用者實際桌面瀏覽器與觸控手機上確認 Logo 視覺大小及自訂游標圖案方向符合個人偏好；功能與載入已由 Chromium 自動化實測。
