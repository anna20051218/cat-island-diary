《貓島日誌》功能更新版

一、需要安裝
1. 安裝 Python 3.10 或更新版本。
2. 安裝 Visual Studio Code。
3. 在 VS Code 開啟這個 CatIsland 資料夾。

二、安裝 Flask
在 VS Code 上方選單開啟 Terminal（終端機），輸入：

python -m pip install -r requirements.txt

如果電腦的指令是 py，則輸入：
py -m pip install -r requirements.txt

三、啟動遊戲
在終端機輸入：

python app.py

或：
py app.py

看到 Running on http://127.0.0.1:5000 後，按住 Ctrl 再點擊網址，或把網址貼到瀏覽器。

四、停止遊戲
回到 VS Code 終端機，按 Ctrl + C。

五、存檔
遊戲第一次啟動後會自動建立 save_data.json。這個檔案保存金幣、背包、圖鑑、旅行與明信片。不要刪除它，否則遊戲會重新開始。

六、測試版設定
目前每次旅行為 60 秒，方便開發與測試。正式展示前可在 app.py 將 TRAVEL_SECONDS 改成想要的秒數。

注意：這是單機練習版，資料存在自己的電腦，尚未加入帳號登入或雲端同步。

七、本次更新
右上角「每日簽到」會開啟七日貓掌日誌，以台灣時間換日、週一開始新一週。
每天維持 20 金幣與 1 個貓罐頭；一週七天全勤自動再獲得隨機商店物品。
照顧面板可以切換已收集貓咪，各自保存成長值與等級；旅行中的貓咪不能餵食。
旅行地點共六處，完成時金幣等機率抽取 5、10、15、20，並保留最近一次成果及全部明信片。
小花保留在背包並可由旅行取得，商店與簽到全勤獎勵不再提供小花。

八、存檔與備份
第一次載入新版遊戲時自動遷移舊存檔；原有共用成長值歸橘橘，其他已收集貓咪從初始成長值開始。
原金幣、背包、圖鑑、客廳安排、友情點數、旅行及明信片都會保留。
修改前備份位於 backups/pre-complete-update-20261127-010431，內有 SHA-256 清單。
save_data.json.lock 是多分頁／多程序共用的存檔鎖，執行期間請勿刪除。
舊明信片若未記錄獎勵，最近成果會明示未記錄，不會推算或補發。

九、自動驗收（獨立測試存檔）
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m tests.run_checks

驗收會自動啟動本機 Flask HTTP 伺服器與 Chromium，完成後關閉。
只在測試程序內控制時間，不會修改電腦時間，也不提供遊戲作弊 API。
驗收會比較執行前後正式 save_data.json 的 SHA-256；歷史存檔只用於驗證備份，不要求正式存檔與舊基線完全一致。
測試明細、JSON 摘要與桌面／手機截圖位於 artifacts；完整交付說明見 UPDATE_REPORT.md。
