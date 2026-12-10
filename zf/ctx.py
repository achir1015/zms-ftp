"""執行環境：資料庫、系統身分、設定快取。FTP 伺服器、網頁分享、匯入排程、空間監控共用。"""
import threading
import time

from .core import Base

_lock = threading.Lock()
DB = {"db": None}
_cache = {"t": 0.0, "o": None, "root": ""}

SYSTEM_USER = dict(uid="system", name="系統", role="系統", dept="", is_admin=1, active=1)

# 搭配的用戶端：小柯機器人FTP助手（同一位作者，FTP／FTPS／SFTP／WebDAV 雙窗格）
HELPER_URL = "https://github.com/achir1015/xiaoke-ftp/releases/latest"
HELPER_IOS = "https://apps.apple.com/tw/app/id6833313649"


def base(uid="system", name="系統"):
    """系統身分的服務層（伺服器內部動作用，擁有全部權限；紀錄上寫 uid）。"""
    b = Base(DB["db"])
    b.user = dict(SYSTEM_USER, uid=uid, name=name)
    return b


def ready():
    return DB["db"] is not None


def options(fresh=False):
    with _lock:
        if fresh or not _cache["o"] or time.time() - _cache["t"] > 2:
            b = base()
            _cache["o"] = b.options()
            _cache["root"] = b.share_root()
            _cache["t"] = time.time()
        return dict(_cache["o"])


def share_root():
    options()
    return _cache["root"]


def invalidate():
    _cache["t"] = 0


def event(message, level="info", kind="server"):
    try:
        base().event(message, level, kind)
    except Exception:
        pass
