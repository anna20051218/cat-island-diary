《貓島日誌》入門版

一、需要安裝
1. 安裝 Python 3.10 或更新版本。
2. 安裝 Visual Studio Code。
3. 在 VS Code 開啟這個 cat_island_diary 資料夾。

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
