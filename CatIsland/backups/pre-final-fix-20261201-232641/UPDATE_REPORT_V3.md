# CatIsland 貓島日誌 V3 完整更新報告

## 更新範圍

V3 新增初始貓咪三選一、重製遊戲、三場景與場景配置、平滑 rAF 貓咪移動與走路素材、旅行退場、隨機氣泡、六隻進化、形態切換、撫摸與逗貓棒、每日冷卻與 Combo、花園撿幣、親密度與每日小目標、獨立音樂／音效開關及 Logo。此次依回饋調整圖鑑未收集剪影與顯示、單一場景選單、等級文字、成貓素材切換點為 Lv.3、最高 Lv.10、五個指定旅行地點、逐貓 Lv.3 逗貓棒限制、模式互斥與游標、散步按鈕位置、商店排序與描述、場景標誌和移動頻率。

原有金幣、背包、圖鑑、養成、簽到、旅行、明信片、商店、友情兌換及旅遊獎勵規則保留。

## 新增與修改檔案

- 修改：`app.py`、`static/app.js`、`static/game.css`、`templates/index.html`、`README.txt`、`tests/test_game.py`、`tests/test_browser.py`。
- 本次另修改：`game_catalog.py`、`UPDATE_REPORT_V3.md`。
- 新增：`UPDATE_REPORT_V3.md`。
- 保留不修改：原始 `static/assets/**` 及正式 `save_data.json`（測試時不連結正式存檔）。

花花的既有貓咪 ID `calico` 維持不變，後端與前端映射到 `flower_walk.png`、`flower_evo.png` 與 `flower_evo_walk.png`。

## 存檔遷移

`schema_version` 升至 3。遷移集中於 `migrate_save()`，冪等且不會重置已有資料：

- `initial_choice_confirmed`：舊玩家依既有圖鑑判定為已完成，新存檔預設未完成。
- `cat_profiles`：補齊 `{growth, level, intimacy, evolution_unlocked, form}`。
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

進化需達 Lv.5，由玩家手動解鎖，不消耗金幣、道具或成長值。

成長階段為 Lv.1–2 幼貓、Lv.3–10 成貓；成貓使用對應 evo 素材，不對圖片額外放大。所有等級成長在 Lv.10 封頂。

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

此次實際結果：73 項通過、0 失敗、0 錯誤、0 跳過。Python compile 與 `node --check` 均通過。真實 Flask＋Chromium 測試涵蓋桌面及三種手機視窗。

此次測試開始與結束的正式存檔 SHA-256 均為 `51E0B9DF2966B0C2BBB0674D39C6F07E42F5BA38AD19B1A50CCDE2C795F29DE0`，存檔未變；測試全程使用隔離存檔。
