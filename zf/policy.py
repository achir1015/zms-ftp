"""存取規則（FTP 與網頁分享共用）。

* 每個 FTP 帳號有權限範本（只能下載／上傳下載／只能上傳／完整），主資料夾（空白＝整個分享區）。
* 唯讀資料夾（例如「講義」「行程與資料」）：只有老師／領隊可以放檔案，其他人只能下載。
* 私人資料夾（例如「作業繳交」「小隊資料」）：裡面每個子資料夾屬於同名帳號，別人看不到也進不去；
  老師／領隊可以看全部。帳號第一次登入時自動建立自己的子資料夾。
* 訪客（anonymous，不用密碼）只能進唯讀資料夾下載。
* 暫存區 .zf_staging（上傳後等掃毒的檔案）任何人都看不到。
"""
import os

from . import ctx
from .seed import ACCOUNT_PERMS

STAGING = ".zf_staging"
HIDDEN = {STAGING.lower(), "desktop.ini", "thumbs.db", ".zfdemo"}
WRITE = set("adfmwMT")
READ = set("elr")


def anonymous():
    return dict(uname="anonymous", name="訪客", perm="read", home="", grp="", leader=0, quota_mb=0, speed_kb=0)


def staging_dir():
    d = os.path.join(ctx.share_root(), STAGING)
    if not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.kernel32.SetFileAttributesW(d, 0x02)       # 隱藏
            except Exception:
                pass
    return d


def account_root(acc):
    root = ctx.share_root()
    if acc.get("home"):
        root = os.path.join(root, *acc["home"].split("/"))
    os.makedirs(root, exist_ok=True)
    return os.path.abspath(root)


def rel_parts(path):
    """分享區內的路徑片段（不在分享區內回傳 None）。"""
    root = os.path.normcase(os.path.abspath(ctx.share_root()))
    p = os.path.normcase(os.path.abspath(path))
    if p == root:
        return []
    if not p.startswith(root + os.sep):
        return None
    return os.path.abspath(path)[len(root) + 1:].split(os.sep)


def rel(path):
    parts = rel_parts(path)
    return "/" + "/".join(parts or [])


def _lower(xs):
    return {str(x).strip().lower() for x in (xs or []) if str(x).strip()}


def allowed(acc, letter, path, opts=None):
    """帳號 acc 能不能對 path 做 letter（pyftpdlib 權限字母）。"""
    opts = opts or ctx.options()
    parts = rel_parts(path)
    if parts is None:
        return False
    low = [x.lower() for x in parts]
    if low and low[0] == STAGING.lower():
        return False
    letters = ACCOUNT_PERMS.get(acc.get("perm"), ACCOUNT_PERMS["read"])[1]
    if letter not in letters:
        return False
    ro, pv = _lower(opts.get("readonly_dirs")), _lower(opts.get("private_dirs"))
    if acc.get("uname") == "anonymous":
        if not low:
            return letter in "el"
        return low[0] in ro and letter in READ
    if acc.get("leader"):
        return True
    if low and low[0] in ro and letter in WRITE and len(low) >= 1:
        return False
    if low and low[0] in pv:
        if len(low) == 1:
            return letter in "el"
        return low[1] == str(acc.get("uname", "")).lower()
    return True


def visible(acc, dirpath, names, opts=None):
    """列出資料夾時要隱藏的項目：暫存區、別人的私人資料夾、訪客看不到的資料夾。"""
    opts = opts or ctx.options()
    parts = rel_parts(dirpath)
    out = []
    pv = _lower(opts.get("private_dirs"))
    ro = _lower(opts.get("readonly_dirs"))
    for n in names:
        ln = n.lower()
        if ln in HIDDEN or ln.startswith("~$") or ln.endswith(".zfpart"):
            continue
        if parts == [] and acc.get("uname") == "anonymous" and ln not in ro:
            continue
        if parts is not None and len(parts) == 1 and parts[0].lower() in pv and not acc.get("leader") \
                and ln != str(acc.get("uname", "")).lower():
            continue
        out.append(n)
    return out


def ensure_personal(acc, opts=None):
    """帳號登入時：在每個私人資料夾裡建立自己的子資料夾。"""
    if acc.get("leader") or acc.get("uname") == "anonymous":
        return
    opts = opts or ctx.options()
    root = ctx.share_root()
    for d in opts.get("private_dirs") or []:
        base = os.path.join(root, d)
        if os.path.isdir(base):
            os.makedirs(os.path.join(base, acc["uname"]), exist_ok=True)


def quota_used(acc, opts=None):
    """帳號用掉的空間（位元組）：有主資料夾算主資料夾；否則算私人資料夾裡自己的子資料夾＋今天上傳到公共區的量。"""
    opts = opts or ctx.options()
    if acc.get("home"):
        return folder_size(account_root(acc))
    total = 0
    for d in opts.get("private_dirs") or []:
        total += folder_size(os.path.join(ctx.share_root(), d, acc["uname"]))
    try:
        total += int(ctx.DB["db"].value(
            "SELECT COALESCE(SUM(size),0) FROM zf_transfer WHERE account=%s AND op='upload' AND status='ok'",
            (acc["uname"],)) or 0) if not total else 0
    except Exception:
        pass
    return total


def folder_size(d):
    n = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n


def upload_blocked(acc, opts=None):
    """要不要擋下這次上傳：回傳原因文字（空字串＝可以上傳）。"""
    opts = opts or ctx.options()
    if opts.get("emergency"):
        from . import peers
        hint = peers.moved_hint()
        if hint:
            return hint
        return "伺服器空間緊急控管中，暫停上傳（%s）" % (opts.get("emergency_reason") or "管理者手動啟動")
    q = int(acc.get("quota_mb") or 0)
    if q and quota_used(acc, opts) >= q * 1024 * 1024:
        return "您的空間配額 %d MB 已用完" % q
    return ""


def unique_path(path):
    if not os.path.exists(path):
        return path
    b, e = os.path.splitext(path)
    k = 2
    while os.path.exists("%s (%d)%s" % (b, k, e)):
        k += 1
    return "%s (%d)%s" % (b, k, e)
