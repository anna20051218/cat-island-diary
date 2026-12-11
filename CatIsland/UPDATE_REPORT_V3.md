# CatIsland 貓島日誌 V3 完整更新報告

## 更新範圍

V3 新增初始貓咪選擇、重製遊戲、三場景與場景配置、平滑 rAF 貓咪移動與走路素材、旅行退場、隨機氣泡、六隻進化、形態切換、撫摸與逗貓棒、每日冷卻與 Combo、花園撿幣、親密度與每日小目標、獨立音樂／音效開關及 Logo。先前迭代設定成貓外觀依等級而變；本次修正將「成貓等級」與「已解鎖進化形態」分離，Lv.3 不再自動使用進化圖。

本次最終修正包括：Logo 按素材比例放大；以跟隨 pointermove 的 DOM 圖片游標取代不可靠的 2048px 原生游標；以隨機獨立座標和每貓獨立排程持續散步；移除未收集剪影上的問號覆層及圖鑑位置狀態字；初始選擇限制橘橘／小墨；六組進化靜止／走路圖新增透明留白和腳底基準標準化衍生圖。桌面游標位置及場景座標變化由真實 Chromium 實際記錄。FINAL_V4 的新進化成本與移動修正詳見本報告末段。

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

FINAL_V3 曾使用不同進化成本；目前生效規則見 FINAL_V4 章節。進化後可自由切換普通／進化形態，不影響等級、成長、親密度或場景。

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
- 進化後端條件與道具扣除由 `@game_transaction` 鎖定；舊版明確解鎖保留，單靠 Lv.3 不會解鎖。FINAL_V4 規則與最新測試結果見下節。
- 初始選擇 API 與 UI 僅接受橘橘／小墨；手動提交 calico 被拒絕，既有 calico 收藏遷移保留。
- 沒有刪除任何既有程式、存檔或原始素材。本輪修改 `static/app.js`、`static/game.css`、`templates/index.html`、`tests/test_browser.py`、`tests/run_checks.py`、`README.txt`、`UPDATE_REPORT_V3.md`；沒有再新增或覆蓋圖片素材。
- 本輪修改前快照：`backups/pre-cursor-mode-fix-20261201-2356`。SHA-256 manifest 通過。
- 正式 `save_data.json` 修改前、測試前後 SHA-256 均為 `F4DABC2D11A1AF541986862DAAC0C50C5E8B7C7476F8357C57E08C9055B7166A`。測試使用隔離存檔；原始靜態素材未變更。
- 最終 ZIP：`C:\Users\Jerry\Desktop\CatIsland_v3_1201_FINAL_V3.zip`；含完整 `CatIsland/` 根目錄與 455 個檔案。所有項目均實際通過 CRC 驗證及解壓；必要的存檔、備份、報告、測試與游標驗收截圖均存在。

真人後續驗收建議：在使用者實際桌面瀏覽器與觸控手機上確認 Logo 視覺大小及自訂游標圖案方向符合個人偏好；功能與載入已由 Chromium 自動化實測。

## FINAL_V4 修正與嚴格驗收

### 本輪實作

- 初始選擇仍只有橘橘與小墨，兩張卡片水平置中；重製按鈕改在 Logo 下方的正常排版流程，不遮擋標誌。
- 未收集貓咪改用 `static/assets/cats/silhouettes/` 六張單色灰色衍生 PNG，名稱維持「？？？」且不疊問號；原始素材未改寫。
- 圖鑑階段顯示 `Lv.1–2：幼貓`、`Lv.3–10：成貓`；進化按鈕只顯示「進化」，進化名稱仍供已解鎖外觀使用。圖鑑場景選單移至照顧頁，跟隨目前照顧對象並即時保存。
- 海灘與貝殼小鎮各自以 50% 後端機率掉落 1 個貝殼；每次旅行只結算一次。進化條件為已收集、Lv.3 以上且同時持有小花 1 個與貝殼 1 個；單一存檔交易中扣除後解鎖並切換進化形態，重複請求不能重扣。規則集中在 `game_catalog.py`。
- 六隻進化形態圖鑑卡片以完整容納圖片方式呈現；原始與進化形態均保留可切換功能。

### 移動問題：重現、根因與修正

- 修改前以真實 Flask HTTP 與 Chromium 觀察三場景，各 15 秒、每 500ms 取樣。這次基準沒有重現角色完全停止；但所有角色的地板基準幾乎相同，視覺上會排成一列。基準 JSON、三張場景畫面及錄影為 `artifacts/scene-animation-before-v4.json`、`artifacts/animation-before-v4-living_room.png`、`artifacts/animation-before-v4-bedroom.png`、`artifacts/animation-before-v4-garden.png`、`artifacts/scene-animation-before-v4/`。
- 擴大至手機長時間場景驗收時，曾觀察到 calico 在房間連續 10 個 500ms 樣本位置相同。程式中的 `beginCatWalk()` 對小於 45px 的隨機目標不移動，並重新安排 450–1250ms 後再試；在窄舞台上連續抽到短距離目標會把多次等待接在一起。另有測試把只顯示目前場景的兩隻貓誤當成六隻都在舞台，已修正為以當前場景配置驗證，未放寬每隻貓的移動檢查。
- `static/app.js` 現改為在隨機候選中挑選未擁擠且距離至少 45px 的目標，保留最遠的未擁擠候選作為備援；沒有可用候選時僅短暫重試。每隻貓的 X／Y、目標、速度、方向、停留與動畫姿勢仍各自存於 `catMotionStates`，DOM 角色重建不會清空狀態，並使用單一 rAF 迴圈。

### FINAL_V4 實際瀏覽器證據

- 執行 `tests.test_browser.BrowserTests.test_scene_animation_full_acceptance_v4`：桌面 1440×900 及手機觸控 390×844。每個場景每隻貓連續觀察 15 秒、每 500ms 記錄位置與圖片來源；另完成三場景 10 輪切換、六貓同場景 15 秒、頁面切換往返、重新指派、互動模式切換、旅行返家及重新整理。
- 通過結果記錄在 `artifacts/scene-animation-v4-coordinate-log.json`。三場景每隻貓 15 秒路徑距離：桌面各為 602–1423px，手機各為 577–720px；每隻均有多個 walk 圖取樣，最大連續停留為 4 個半秒樣本。桌面六貓同場景各自路徑為 736–1440px；頁面切換時六隻均有座標變化。旅行返家及重整後路徑分別為 458px、756px。
- 最終動畫測試未記錄 JavaScript Console 錯誤或 HTTP 失敗。桌面／手機場景截圖為 `artifacts/animation-v4-desktop-*.png`、`artifacts/animation-v4-mobile-*.png`，六貓同場景及返回／重整畫面為 `artifacts/animation-v4-desktop-six-cats-same-scene.png`、`artifacts/animation-v4-desktop-after-reload.png`。Playwright WebM 位於 `artifacts/scene-animation-after-v4/` 與 `artifacts/scene-animation-mobile-v4/`。
- 其他實際 Chromium 測試覆蓋初始版面、純灰剪影、六隻進化圖完整顯示、照顧頁場景持久化、海灘貝殼顯示、游標及模式操作與手機觸控。對應圖片及逐項結果存於 `artifacts/`。
- 初始選擇桌面／手機卡片中心及尺寸，以及 Logo 與重製按鈕的 desktop/mobile 垂直間距均由 Chromium 實測；畫面為 `artifacts/initial-selection-v4-desktop.png`、`artifacts/initial-selection-v4-mobile.png`、`artifacts/reset-layout-v4-desktop.png`、`artifacts/reset-layout-v4-mobile.png`。

### 遷移、保護與完整驗收

- 沿用 schema 4 遷移；本輪不清除或重置舊資料，僅將新規則用於未解鎖的新進化。舊版明確 `evolution_unlocked=true` 的記錄保留，不追扣既有道具。
- 修改前快照：`backups/pre-final-v4-20261202-0102`；`SHA256_MANIFEST.txt` 驗證通過。正式 `save_data.json` 修改前與自動化測試後 SHA-256 均為 `1c381d08341c68579bfee35d21d5741d96ca4a403f1f9fb34f93055354ef8d39`。測試使用暫存存檔；測試期間原始素材雜湊不變。
- 修改及新增包括 `app.py`、`game_catalog.py`、`static/app.js`、`static/game.css`、`templates/index.html`、`README.txt`、本報告、`tests/test_game.py`、`tests/test_browser.py`、`tests/run_checks.py`，以及六張純灰剪影衍生圖。沒有刪除原始圖片、音檔、存檔或歷史備份。
- 完整驗收指令：`python -m py_compile app.py game_catalog.py save_storage.py tests/test_game.py tests/test_storage.py tests/test_browser.py tests/run_checks.py`、`node --check static/app.js`、`python -m tests.run_checks`。最終結果為 91 通過、0 失敗、0 錯誤、0 跳過；完整測試耗時 254.46 秒。測試摘要與逐項紀錄位於 `artifacts/test-summary.json`、`artifacts/test-results.txt`。
- FINAL_V4 完整 ZIP：`C:\Users\Jerry\Desktop\CatIsland_v3_1202_FINAL_V4.zip`（約 900 MB）。封裝含 `CatIsland/` 根目錄及 618 個檔案，包含來源、素材、正式存檔、歷史備份、測試、驗收記錄與報告。ZIP 全部 CRC 檢查通過，實際解壓後 618 個檔案齊全；存檔、主程式、測試入口、驗收摘要、移動座標紀錄與備份清單均與來源雜湊一致。
