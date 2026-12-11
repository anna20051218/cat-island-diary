# 貓島日誌 CatIsland 完整功能更新交付

## 完成內容與 Phase 狀態

| Phase | 狀態 | 完成內容 |
|---|---|---|
| 0 | 完成 | 閱讀正式前後端、兩份 CSS、存檔及所有素材；解碼檢查 17 張點陣圖並檢查既有 SVG；確認十張新圖片；建立原始程式碼、圖片、存檔與 SHA-256 備份。 |
| 1 | 完成 | 五種道具統一使用新 PNG，涵蓋資源列、商店、兌換、背包、照顧、旅行行李／成果及簽到獎勵；依透明留白縮放，保留比例與原圖。 |
| 2 | 完成 | 商店及購買 API 移除小花，背包與旅行仍保留；照顧面板移除配件文字及裝飾，保留成長階段與原本外觀縮放。 |
| 3 | 完成 | 獨立七日貓掌日誌、日期範圍、進度、空心 SVG 貓掌及蓋章動畫；UTC+8 換日；保留每日 20 金幣＋1 罐頭；七日全勤後端抽取一件商店物品並自動入背包，排除小花。 |
| 4 | 完成 | 已收集貓咪切換、逐張設定的頭部裁切、選取效果、獨立成長／等級、旅行狀態、指定 cat_id 餵食及旅行禁食；只對被餵食貓咪播放反應；客廳配置與動畫保留。 |
| 5 | 完成 | 原有三地完整保留，新增茶屋、山丘、燈塔，共六地等機率；維持 60 秒旅行、稀有度與毛線球加成、素材及友情機制；金幣只抽 5／10／15／20；最近成果持久化。 |
| 6 | 完成 | 統一地點設定，新舊明信片按實際地名匹配五張風景圖片；月光森林維持文字方式，未知地點提供安全文字備援；保留日期、文字、貓咪及信封／貓掌裝飾。 |
| 7 | 完成 | 後端、並行、真正跨程序重新啟動、Windows 存檔鎖、實際 Flask HTTP＋Chromium 操作、桌面及手機版面驗收；獨立測試存檔與可控時間。 |

旅行原本的普通 70%、稀有 25%、傳說 5% 及毛線球在普通抽取後 18% 轉向稀有的規則保留。小魚乾＋10、罐頭＋25、每級 level × 50 的升級規則與幼貓／成貓／傳說成貓縮放保留。旅行仍帶回小魚乾 ×1、小花 ×1，重複遇見貓咪仍換成友情點數 ×1。

## 修改與新增檔案

修改：

- `app.py`：API、遷移、獨立養成、週簽到、旅行結算及交易流程。
- `templates/index.html`：照顧切換、簽到面板、最近旅行成果及 PNG 圖示掛載位置。
- `static/app.js`：全部新畫面與真實 API 串接、頭像、物品／地點圖片、操作防連點與狀態同步。
- `static/game.css`：沿用奶油／粉／咖啡配色，加入頭像、印章、成果與響應式樣式，修正橫向短螢幕操作。
- `README.txt`：啟動、存檔與自動驗收說明。

新增：

- `game_catalog.py`：五種道具 ID／名稱／圖片／留白縮放、六個地點及六隻貓咪頭部 viewBox。
- `save_storage.py`：執行緒＋作業系統檔案鎖、暫存檔 fsync＋原子替換、Windows 分享衝突的有限重試。
- `requirements-dev.txt`：測試用 Playwright 與 Pillow。
- `tests/__init__.py`、`tests/test_game.py`、`tests/test_storage.py`、`tests/test_browser.py`、`tests/run_checks.py`。
- `UPDATE_REPORT.md`：本交付報告。
- `artifacts/test-results.txt`、`artifacts/test-summary.json`：最終驗收明細與摘要。
- `artifacts/*.png`：桌面、三種手機尺寸、六隻頭像與簽到／旅行／明信片等截圖。
- `artifacts/phase0-assets.jpg`、`artifacts/cat-composition.jpg`：素材及原始構圖檢查圖。
- `backups/pre-complete-update-20261127-010431/`：完整修改前備份及 `sha256.json`。

`static/style.css`、所有原始素材及正式 `save_data.json` 保持原樣；沒有修改其他既有備份。正式遊戲首次讀取 API 時才會將遷移後的資料原子寫入存檔。

## 存檔欄位與遷移

| 欄位 | 用途與遷移方式 |
|---|---|
| `schema_version: 2` | 一次性遷移標記；重新啟動不會重新套用共用養成資料。 |
| `cat_profiles` | 以 cat_id 保存 `{growth, level}`。橘橘沿用舊共用數值，其他已收集貓咪及新夥伴初始為 0／1；已有獨立資料不覆蓋。 |
| `selected_care_cat` | 保存照顧對象，預設橘橘；不變更 `active_cats`。 |
| `checkin_week.week_start` | UTC+8 當週週一日期；跨週建立新的七日卡。 |
| `checkin_week.dates` | 實際簽到日期；舊 `last_checkin` 只在屬於本週且非未來時遷入該一天，不推造紀錄。 |
| `checkin_week.weekly_reward_claimed` | 本週全勤獎勵是否已發放。 |
| `checkin_week.weekly_reward` | 實際後端抽取的 `{item_id, amount}`；領取狀態與獎勵同筆交易保存。 |
| `last_travel_result` | 最近完成旅行的出發貓咪、地點、返回時間、遇見貓咪、新收集狀態、金幣、物品與友情點數。新旅行進行中繼續保留上一筆，完成時取代。 |
| `travel.place_id`／新明信片的 `place_id`、`cat_id` | 新紀錄採穩定 ID；舊紀錄依原本地點／貓咪名稱顯示，不重寫歷史。 |

舊 `growth`／`level` 繼續作為橘橘的相容鏡像。舊 `last_checkin` 保留作為每日防重複判斷。舊明信片可提供最近成果的已知日期、地點與遇見貓咪；沒有記錄的出發貓咪、金幣、物品及友情數值均為 `null`，畫面明示未記錄，不補發、不推算獎勵。全部明信片保留，新增旅行也不再截斷為二十張。

每個遊戲 API 的「讀檔→遷移／結算→動作→存檔」都受同一存檔鎖保護；獎勵及領取狀態一起提交。JSON 損壞時回報錯誤並保留原檔，不重設遊戲。

## 實際驗收結果

最終整合測試：**61 項，61 通過，0 失敗，0 錯誤，0 跳過**。

- 遊戲／API／遷移：47 項。
- 存檔／跨程序鎖／原子寫入：3 項。
- 真正 Flask HTTP＋Playwright Chromium 瀏覽器操作：11 項。
- 版面尺寸：1440×900、390×844、320×568、844×390。
- 24 個並行每日簽到只成功一次；16 個並行第七日簽到只發一份全勤；24 個並行旅行讀取只結算一次。
- 四個獨立程序共八十次存檔交易不遺失更新；另兩次全新 Python 程序重新載入，驗證養成、選取、簽到、旅行成果與獎勵不重置、不重發。
- 十張新圖片均解碼成功、HTTP 200，依頁面與地點匹配；圖片本體在透明留白縮放後仍完整落於框內。
- 瀏覽器測試中的 JavaScript／Console 錯誤與 HTTP 失敗回應均為零。
- 正式存檔、原始圖片、原本 `static/style.css` 及修改前備份均通過雜湊檢查；詳見 `artifacts/test-summary.json`。

已修正測試找出的終端機 Unicode 管線字元損失、橫向手機面板超出視窗，以及 Windows 短暫占用檔案時的原子替換問題。`artifacts/test-results.txt` 與 JSON 摘要為修正後最終整輪結果。

實際執行過的主要指令：

```powershell
python -m pip install playwright
python -m playwright install chromium
python -m unittest tests.test_game -v
python -m unittest tests.test_game -q
python -m unittest tests.test_storage tests.test_browser -v
python -m tests.run_checks
node --check static/app.js
python -m py_compile app.py game_catalog.py save_storage.py tests/test_game.py tests/test_storage.py tests/test_browser.py tests/run_checks.py
```

時間測試只在獨立測試程序內替換 `now_utc()`，沒有修改系統時間，也沒有在正式 API 加入跳時、補簽或指定獎勵功能。瀏覽器測試隔離原有 Google Fonts 外部請求，使用系統字型；所有遊戲 API 及原始圖片仍由實際 Flask 伺服器提供。

## 尚待真人確認的範圍

本次需求的程式功能與自動驗收已完成。實體手機的觸控手感、不同裝置字型，以及 Safari／Firefox 並未實測；手機結果來自 Chromium 視窗尺寸模擬。可依個人喜好再確認貓咪頭像裁切及印章動畫觀感。

## 啟動方式

在 CatIsland 目錄執行：

```powershell
python -m pip install -r requirements.txt
python app.py
```

開啟 `http://127.0.0.1:5000`。旅行仍維持原本一分鐘；停止時按 Ctrl+C。測試用 Flask 伺服器會由測試工具自行啟動與關閉，不會占用正式存檔。
