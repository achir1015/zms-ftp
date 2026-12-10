"""資料表定義（唯一來源）：建表 SQL 與欄位中文說明。

資料庫 zms_ftp：管理程式的使用者與權限、操作紀錄、FTP 帳號、傳輸紀錄、事件、匯入排程與逐檔結果、病毒掃描紀錄、個人偏好。
"""

# (表名, 中文名稱, [(欄位, SQL 型別與屬性, 中文說明)], 其他限制)
TABLES = [
    ("sys_meta", "系統參數", [
        ("k", "VARCHAR(40) NOT NULL PRIMARY KEY", "參數代號"),
        ("v", "TEXT", "參數值")], []),
    ("sys_company", "公司設定（單一公司）", [
        ("id", "INT NOT NULL PRIMARY KEY", "固定 1"),
        ("name", "VARCHAR(120) NOT NULL DEFAULT ''", "公司名稱"),
        ("out_dir", "VARCHAR(400) NOT NULL DEFAULT ''", "匯出報表、備份的資料夾"),
        ("options", "TEXT", "全公司設定（JSON：連接埠、分享區、掃毒政策、空間警戒線…）")], []),
    ("sys_user", "管理程式使用者", [
        ("uid", "VARCHAR(30) NOT NULL PRIMARY KEY", "帳號"),
        ("name", "VARCHAR(60) NOT NULL", "姓名"),
        ("pw_hash", "VARCHAR(200) NOT NULL", "密碼雜湊（PBKDF2）"),
        ("role", "VARCHAR(30) NOT NULL DEFAULT ''", "角色範本"),
        ("dept", "VARCHAR(30) NOT NULL DEFAULT ''", "部門"),
        ("is_admin", "TINYINT NOT NULL DEFAULT 0", "系統管理員"),
        ("active", "TINYINT NOT NULL DEFAULT 1", "啟用"),
        ("demo", "TINYINT NOT NULL DEFAULT 0", "虛擬範例帳號（可一鍵清除）"),
        ("remember", "VARCHAR(80) NOT NULL DEFAULT ''", "「這台電腦記住我」的權杖雜湊"),
        ("last_login", "DATETIME NULL", "最近登入"),
        ("created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "建立時間")], []),
    ("sys_user_perm", "管理程式使用者權限", [
        ("uid", "VARCHAR(30) NOT NULL", "帳號"),
        ("func", "VARCHAR(10) NOT NULL", "功能代號"),
        ("lvl", "TINYINT NOT NULL DEFAULT 0", "等級 0 無、1 使用、2 維護")], ["PRIMARY KEY (uid, func)"]),
    ("sys_audit_log", "操作紀錄", [
        ("id", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", "流水號"),
        ("at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "時間"),
        ("uid", "VARCHAR(30) NOT NULL DEFAULT ''", "使用者"),
        ("action", "VARCHAR(30) NOT NULL", "動作"),
        ("target", "VARCHAR(200) NOT NULL DEFAULT ''", "對象"),
        ("detail", "TEXT", "內容")], ["KEY ix_at (at)"]),
    ("zf_account", "FTP 帳號（連線用，和管理程式的使用者分開）", [
        ("uname", "VARCHAR(40) NOT NULL PRIMARY KEY", "登入帳號"),
        ("name", "VARCHAR(60) NOT NULL DEFAULT ''", "顯示名稱（例如 王小明、3 號座位）"),
        ("pw_hash", "VARCHAR(200) NOT NULL", "密碼雜湊（PBKDF2）"),
        ("pw_hint", "VARCHAR(40) NOT NULL DEFAULT ''", "簡單密碼直接顯示給管理者（批次建立的臨時帳號用；自訂密碼不保存）"),
        ("perm", "VARCHAR(12) NOT NULL DEFAULT 'read'", "權限範本 read 只能下載、upload 上傳下載、dropbox 只能上傳、full 完整"),
        ("home", "VARCHAR(300) NOT NULL DEFAULT ''", "主資料夾（分享區內的相對路徑，空白＝整個分享區）"),
        ("grp", "VARCHAR(40) NOT NULL DEFAULT ''", "群組（班級、車號、小隊）"),
        ("leader", "TINYINT NOT NULL DEFAULT 0", "老師／領隊：可以看所有人的私人資料夾、可以寫入唯讀資料夾"),
        ("quota_mb", "INT NOT NULL DEFAULT 0", "空間配額 MB（0＝不限）"),
        ("speed_kb", "INT NOT NULL DEFAULT 0", "速度上限 KB/s（0＝不限）"),
        ("expires_at", "DATETIME NULL", "到期時間（活動結束自動失效）"),
        ("active", "TINYINT NOT NULL DEFAULT 1", "啟用"),
        ("note", "VARCHAR(200) NOT NULL DEFAULT ''", "備註"),
        ("last_login", "DATETIME NULL", "最近登入"),
        ("last_ip", "VARCHAR(60) NOT NULL DEFAULT ''", "最近登入位址"),
        ("demo", "TINYINT NOT NULL DEFAULT 0", "虛擬範例資料"),
        ("created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "建立時間")], ["KEY ix_grp (grp)"]),
    ("zf_transfer", "傳輸紀錄（登入、上傳、下載、刪除…）", [
        ("id", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", "流水號"),
        ("at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "時間"),
        ("account", "VARCHAR(40) NOT NULL DEFAULT ''", "FTP 帳號"),
        ("ip", "VARCHAR(60) NOT NULL DEFAULT ''", "來源位址"),
        ("via", "VARCHAR(8) NOT NULL DEFAULT 'ftp'", "ftp、web 網頁分享、mcp、import 匯入"),
        ("op", "VARCHAR(12) NOT NULL", "login、logout、fail 登入失敗、upload、download、delete、mkdir、rename、blocked 被擋"),
        ("path", "VARCHAR(500) NOT NULL DEFAULT ''", "檔案（分享區內路徑）"),
        ("size", "BIGINT NOT NULL DEFAULT 0", "大小"),
        ("secs", "DOUBLE NOT NULL DEFAULT 0", "花費秒數"),
        ("status", "VARCHAR(12) NOT NULL DEFAULT 'ok'", "ok、incomplete 中斷、scanning 掃毒中、infected 發現病毒、blocked 擋下"),
        ("note", "VARCHAR(300) NOT NULL DEFAULT ''", "說明"),
        ("demo", "TINYINT NOT NULL DEFAULT 0", "虛擬範例資料")], ["KEY ix_at (at)", "KEY ix_acc (account, id)"]),
    ("zf_event", "伺服器事件（觀測視窗的動態）", [
        ("id", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", "流水號"),
        ("at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "時間"),
        ("level", "VARCHAR(6) NOT NULL DEFAULT 'info'", "info、warn、error"),
        ("kind", "VARCHAR(16) NOT NULL DEFAULT ''", "server、space、scan、import、account"),
        ("message", "VARCHAR(500) NOT NULL", "內容")], ["KEY ix_at (at)"]),
    ("zf_import", "匯入排程（每一批有一個匯入標記）", [
        ("id", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", "流水號"),
        ("mark", "VARCHAR(30) NOT NULL", "匯入標記（例如 IMP-20261210-001），用來查詢或取消這一批"),
        ("name", "VARCHAR(120) NOT NULL DEFAULT ''", "名稱"),
        ("uid", "VARCHAR(30) NOT NULL DEFAULT ''", "建立者"),
        ("sources", "MEDIUMTEXT", "來源檔案或資料夾（JSON，可以是網路磁碟、隨身碟）"),
        ("target", "VARCHAR(300) NOT NULL DEFAULT ''", "匯入到分享區的哪個資料夾"),
        ("run_at", "DATETIME NULL", "排定時間（空白＝立即）"),
        ("options", "TEXT", "設定（JSON：匯入前掃毒、匯入後掃毒、同名處理、逐步確認）"),
        ("status", "VARCHAR(12) NOT NULL DEFAULT 'scheduled'", "scheduled 已排定、running 執行中、paused 暫停、waiting 等待確認、done 完成、partial 部分完成、cancelled 已取消、failed 失敗"),
        ("total", "INT NOT NULL DEFAULT 0", "檔案數"),
        ("done_n", "INT NOT NULL DEFAULT 0", "已匯入"),
        ("bad_n", "INT NOT NULL DEFAULT 0", "擋下、失敗、來源消失"),
        ("bytes", "BIGINT NOT NULL DEFAULT 0", "總大小"),
        ("message", "TEXT", "結果說明"),
        ("created_at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "建立"),
        ("started_at", "DATETIME NULL", "開始"),
        ("ended_at", "DATETIME NULL", "結束"),
        ("demo", "TINYINT NOT NULL DEFAULT 0", "虛擬範例資料")], ["UNIQUE KEY ux_mark (mark)", "KEY ix_status (status, run_at)"]),
    ("zf_import_item", "匯入排程的逐檔結果", [
        ("id", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", "流水號"),
        ("import_id", "BIGINT NOT NULL", "所屬匯入排程"),
        ("src", "VARCHAR(600) NOT NULL", "來源檔"),
        ("rel", "VARCHAR(400) NOT NULL DEFAULT ''", "匯入後的相對路徑"),
        ("size", "BIGINT NOT NULL DEFAULT 0", "大小"),
        ("status", "VARCHAR(12) NOT NULL DEFAULT 'pending'", "pending 等待、scanning 匯入前掃毒、copying 複製中、checking 匯入後掃毒、done 完成、blocked 匯入前發現病毒、infected 匯入後發現病毒、missing 來源消失、skipped 略過、cancelled 取消、failed 失敗"),
        ("steps", "TEXT", "逐步紀錄（JSON：時間、步驟、結果）"),
        ("dest", "VARCHAR(600) NOT NULL DEFAULT ''", "實際存放位置"),
        ("at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP", "最後更新")], ["KEY ix_imp (import_id, id)"]),
    ("zf_scan_log", "病毒掃描紀錄（上傳、匯入前、匯入後、手動）", [
        ("id", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", "流水號"),
        ("at", "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP", "時間"),
        ("uid", "VARCHAR(40) NOT NULL DEFAULT ''", "使用者或 FTP 帳號"),
        ("phase", "VARCHAR(20) NOT NULL DEFAULT 'manual'", "upload 上傳後、pre_import 匯入前、post_import 匯入後、manual 手動"),
        ("target", "VARCHAR(600) NOT NULL DEFAULT ''", "掃描對象"),
        ("status", "VARCHAR(12) NOT NULL", "clean 乾淨、suspicious 可疑、infected 發現病毒、error 無法檢查"),
        ("threats", "INT NOT NULL DEFAULT 0", "威脅數"),
        ("detail", "MEDIUMTEXT", "各引擎結果（JSON）"),
        ("decision", "VARCHAR(12) NOT NULL DEFAULT ''", "pending 等待決定、deleted 已刪除、quarantined 已隔離、kept 保留、blocked 已擋下"),
        ("hold", "VARCHAR(600) NOT NULL DEFAULT ''", "等待決定的檔案目前放在哪裡"),
        ("dest", "VARCHAR(600) NOT NULL DEFAULT ''", "原本要放到哪裡（保留時放回這裡）"),
        ("import_item", "BIGINT NOT NULL DEFAULT 0", "所屬匯入項目"),
        ("demo", "TINYINT NOT NULL DEFAULT 0", "虛擬範例資料")], ["KEY ix_at (at)", "KEY ix_dec (decision)"]),
    ("zf_pref", "個人偏好（教學是否看過等）", [
        ("uid", "VARCHAR(30) NOT NULL PRIMARY KEY", "帳號"),
        ("data", "TEXT", "設定（JSON）")], []),
]


def ddl():
    out = []
    for name, title, cols, extra in TABLES:
        body = ["  `%s` %s COMMENT '%s'" % (c, t, d.replace("'", "''")) for c, t, d in cols]
        body += ["  " + x for x in extra]
        out.append("CREATE TABLE IF NOT EXISTS `%s` (\n%s\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 "
                   "COLLATE=utf8mb4_bin COMMENT='%s'" % (name, ",\n".join(body), title.replace("'", "''")))
    return out
