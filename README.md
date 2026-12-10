# 資料助秘FTP伺服器
<img width="512" height="512" alt="image" src="https://github.com/user-attachments/assets/1d128907-c740-47b0-991c-273d58909853" />
<img width="1917" height="1079" alt="image" src="https://github.com/user-attachments/assets/6567ffa6-47a1-432f-87cb-aff0bab1c8f6" />
說明


https://github.com/user-attachments/assets/4cd5a150-e075-4457-af2a-9aef83e0b5a2


臨時、快速架設的區網 FTP 伺服器：上課教學、遊覽車、營隊戶外活動，同一個網路的電腦與手機都能連。

- **一鍵情境**：上課教學／遊覽車分享／營隊戶外活動，自動建立資料夾規則與臨時帳號（到期自動失效），列印帳號卡
- **觀測視窗**：誰在連線、正在傳哪個檔、即時速度、伺服器事件；可開「一直在最上層」的觀測小視窗
- **網頁分享**：手機掃 QR Code 用瀏覽器上傳照片、下載檔案，不用裝 App
- **匯入排程**：預先排定時間匯入大量檔案，每批有「匯入標記」可查詢、取消、逐步執行；來源消失會等待重試
- **病毒與木馬偵測**：上傳後、匯入前、匯入後都會掃描（Microsoft Defender＋KicomAV＋內建規則），發現時隔離並詢問是否刪除
- **空間緊急控管**：磁碟超過警戒線自動暫停上傳與匯入，找出大檔案整理空間
- **多台伺服器**：同一個網域的多台自動互相發現，用隨機或固定六碼配對；多視窗並排觀測、找出匯入瓶頸；空間不足時把上傳與匯入轉到其他台（小柯機器人FTP助手會提示改連），也能把已匯入的檔案搬到其他台空出空間
- **FTP MCP**：讓 Claude 等 AI 助理用自然語言管理伺服器，也可當通用 FTP 用戶端
- **檔案總管右鍵選單**：「資料助秘FTP伺服器」與「小柯機器人FTP助手」兩個圖示
- 使用者與權限、MariaDB 資料庫、虛擬範例與模擬連線、程式內更新

## 搭配用戶端：小柯機器人FTP助手

Windows、Mac、Android：<https://github.com/achir1015/xiaoke-ftp/releases/latest>
iPhone／iPad：<https://apps.apple.com/tw/app/id6833313649>

伺服器可匯出站台檔，在小柯機器人FTP助手匯入後一按就連線。

## 下載

| 平台 | 下載 |
|---|---|
| Windows 11 | [Releases](https://github.com/achir1015/zms-ftp/releases/latest) 的 `ZMSFtp-Setup-<版本>.exe` |
| macOS（Intel／Apple 晶片） | [Releases](https://github.com/achir1015/zms-ftp/releases/latest) 的 `ZMSFtp-<版本>-mac.dmg`（Apple 公證） |
| 線上版 | <https://achir1015.github.io/zms-ftp/>（在瀏覽器裡練習與體驗；檔案存在這台瀏覽器，不能真的開 FTP） |

iPhone／iPad、Android 版陸續推出。

## 開發

```
python -m venv .venv
.venv\Scripts\pip install pywebview pymysql cryptography kicomav pillow pyftpdlib qrcode pyinstaller
.venv\Scripts\python main.py
```

建置安裝檔：`.venv\Scripts\python tools\build_windows.py`（需要 packaging/mariadb 與 Inno Setup 6）。
後端測試：`python main.py --web 8790` 後執行 `python tools\api_test.py`。

FTP 引擎使用 pyftpdlib（MIT）；設計理念參考 SFTPGo，程式為自行撰寫。

開發：吳玉柱 先生 與 Claude AI Opus 5.5　｜　授權：MIT
