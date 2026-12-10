"""權限功能、角色範本、全公司預設設定、FTP 帳號權限範本、情境範本。"""

# 管理程式的權限功能：(代號, 名稱, 說明)；等級 0 無、1 使用、2 維護
FUNCS = [
    ("SRV", "伺服器與觀測", "等級 1 可以看觀測視窗、連線與傳輸紀錄；等級 2 可以啟動／停止伺服器、中斷連線、修改連接埠"),
    ("ACC", "FTP 帳號", "等級 1 可以查看帳號；等級 2 可以新增、修改、停用帳號與設定配額"),
    ("FILE", "分享檔案", "等級 1 可以瀏覽分享區；等級 2 可以上傳、刪除、搬移分享區的檔案"),
    ("IMP", "匯入排程", "等級 1 可以查看匯入進度；等級 2 可以建立、暫停、取消匯入排程"),
    ("SCAN", "防毒中心", "等級 1 可以手動掃描、查看紀錄；等級 2 可以處理隔離區、決定刪除或保留、設定掃毒政策"),
    ("SPACE", "空間控管", "等級 1 可以查看空間；等級 2 可以啟動緊急控管、清理檔案、設定警戒線"),
    ("SYS", "系統管理", "使用者與權限、公司設定、右鍵選單、虛擬範例、MCP、備份還原、版本更新、操作紀錄"),
]
FUNC_NAMES = {f[0]: f[1] for f in FUNCS}
LEVEL_NAMES = {0: "無", 1: "使用", 2: "維護"}


def _r(**kw):
    return {f[0]: kw.get(f[0], 0) for f in FUNCS}


ROLES = {
    "系統管理員": {f[0]: 2 for f in FUNCS},
    "伺服器管理者": _r(SRV=2, ACC=2, FILE=2, IMP=2, SCAN=2, SPACE=2),
    "助教／領隊": _r(SRV=1, ACC=1, FILE=2, IMP=2, SCAN=1, SPACE=1),
    "查看者": _r(SRV=1, ACC=1, FILE=1, IMP=1, SCAN=1, SPACE=1),
}

# FTP 帳號權限範本（pyftpdlib 權限字母）
#   e 切換資料夾 l 列出 r 下載 | a 續傳 d 刪除 f 改名 m 建資料夾 w 上傳 M 改屬性 T 改時間
ACCOUNT_PERMS = {
    "read": ("只能下載", "elr"),
    "upload": ("下載＋上傳（不能刪除）", "elrawm"),
    "dropbox": ("只能上傳（交作業用，看得到自己資料夾）", "elawm"),
    "full": ("完整權限（上傳、刪除、改名）", "elradfmw"),
}

# 全公司預設設定（存在 sys_company.options）
DEFAULT_OPTIONS = {
    "share_root": "",                  # 分享區根資料夾（空白＝文件\資料助秘FTP分享區）
    "ftp_enabled": True,
    "ftp_port": 2121,                  # 21 常被其他程式佔用，預設 2121
    "passive_from": 60000,
    "passive_to": 60100,
    "web_enabled": True,               # 網頁分享（手機、平板用瀏覽器就能上傳下載）
    "web_port": 8021,
    "max_cons": 60,
    "max_cons_per_ip": 10,
    "anonymous": False,                # 訪客（不用密碼）只能下載 public 資料夾
    "banner": "歡迎使用資料助秘 FTP 伺服器",
    "autostart_server": False,         # 開程式就自動啟動伺服器
    "scan_uploads": True,              # 上傳的檔案先放暫存區，掃毒沒問題才放進分享區
    "scan_before_import": True,        # 匯入前先掃毒，沒問題才匯入
    "scan_after_import": True,         # 匯入後再掃一次，有問題詢問是否刪除
    "block_suspicious": False,         # 可疑（偽裝副檔名等）也擋下
    "engines": ["defender", "kicom", "builtin"],
    "disk_warn_pct": 85,               # 磁碟用量警戒線（%）
    "disk_emergency_pct": 95,          # 超過就自動進入緊急控管（暫停上傳）
    "min_free_mb": 500,                # 剩餘空間低於這個值也算緊急
    "auto_emergency": True,
    "emergency": False,                # 目前是否在緊急控管（手動或自動）
    "emergency_reason": "",
    "max_upload_mb": 0,                # 單一檔案上傳上限（0＝不限）
    "readonly_dirs": ["公開資料"],      # 唯讀資料夾：只有老師／領隊可以放檔案，其他人只能下載
    "private_dirs": ["個人資料夾"],     # 私人資料夾：裡面每個子資料夾只有同名帳號（和老師／領隊）看得到
    "ftp_encoding": "auto",            # auto 自動（UTF-8，遇到舊版 Windows 檔案總管改用 Big5）、utf8、big5
    # 同網域多台伺服器（zf/peers.py）
    "server_name": "",                 # 這台在網路上顯示的名稱（空白＝電腦名稱）
    "peer_port": 8022,                 # 伺服器之間互相連線的連接埠
    "pair_mode": "random",             # random 隨機六碼（用過就換）、fixed 固定六碼
    "pair_fixed": "",
    "redirect_auto": True,             # 空間不足時自動把上傳與匯入轉到其他已配對的伺服器
    "redirect_to": "",                 # 指定轉到哪一台（空白＝自動選剩餘空間最多的）
}

# 情境範本：一鍵建立帳號與資料夾（上課、遊覽車、營隊）
SCENARIOS = {
    "class": dict(name="上課教學", icon="🏫", desc="老師放講義（學生只能下載），學生各自交作業（只看得到自己的作業資料夾）",
                  readonly="講義", private="作業繳交", shared="", prefix="student", count=30, perm="upload",
                  leader=("teacher", "老師"), quota=200, hours=8),
    "bus": dict(name="遊覽車分享", icon="🚌", desc="車上每個人都能上傳照片、下載行程表與大家的照片（不能刪別人的）",
                readonly="行程與資料", private="", shared="大家的照片", prefix="seat", count=45, perm="upload",
                leader=("guide", "領隊"), quota=500, hours=72),
    "camp": dict(name="營隊戶外活動", icon="⛺", desc="各小隊有自己的資料夾，輔導員可以看全部；活動結束帳號自動到期",
                 readonly="營隊公告", private="小隊資料", shared="大家的照片", prefix="team", count=8, perm="full",
                 leader=("staff", "輔導員"), quota=1000, hours=96),
}


def seed_all(db, first=False):
    """每次開啟都會補上缺的參考資料（INSERT IGNORE，不覆蓋使用者修改過的內容）。"""
    import json
    db.exec("INSERT IGNORE INTO sys_company (id, name, options) VALUES (1, '', %s)",
            (json.dumps(DEFAULT_OPTIONS, ensure_ascii=False),))
