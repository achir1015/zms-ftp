"""FTP 伺服器（pyftpdlib，MIT 授權）＋即時觀測。

* 帳號、權限、配額、速度上限都讀資料庫（zf_account），存取規則見 policy.py。
* 上傳：先寫到暫存區，收完交給 uploads.py 掃毒，乾淨才放進分享區（政策可關）。
* 緊急控管：空間不足或管理者按下「暫停上傳」時，所有上傳回覆 552。
* 觀測：目前連線（誰、從哪裡、正在傳什麼、速度）、最近 120 秒上下行速度。
"""
import os
import socket
import threading
import time
import uuid

from pyftpdlib.authorizers import AuthenticationFailed
from pyftpdlib.filesystems import AbstractedFS
from pyftpdlib.handlers import FTPHandler, ThrottledDTPHandler
from pyftpdlib.servers import FTPServer

from . import ctx, policy, uploads
from .core import BizError

CONNS = {}                 # id(handler) → handler
_lock = threading.Lock()
SRV = {"server": None, "thread": None, "started": 0.0, "port": 0, "error": ""}
SPEED = {"hist": [], "last": {}, "up_total": 0, "down_total": 0}     # hist：[(時間, 上傳 B/s, 下載 B/s, 連線數)]


# ================================================================ 帳號與權限
class DBAuthorizer:
    """pyftpdlib 的授權介面，資料都從資料庫來。"""

    def validate_authentication(self, username, password, handler):
        opts = ctx.options()
        if username == "anonymous":
            if not opts.get("anonymous"):
                raise AuthenticationFailed("沒有開放訪客登入")
            handler.zf_acc = policy.anonymous()
            return
        try:
            acc = ctx.base().account_check(username, password)
        except BizError as e:
            raise AuthenticationFailed(str(e))
        except Exception:
            raise AuthenticationFailed("伺服器資料庫忙碌，請稍後再試")
        handler.zf_acc = acc

    def get_home_dir(self, username):
        return policy.account_root(getattr(self, "_last", None) or {"home": ""})

    def has_user(self, username):
        return True

    def has_perm(self, username, perm, path=None):
        return True                         # 真正的檢查在 Handler.zf_allowed（需要知道是哪個連線）

    def get_perms(self, username):
        return "elradfmw"

    def get_msg_login(self, username):
        from . import peers
        msg = ctx.options().get("banner") or "Welcome"
        hint = peers.moved_hint()
        return msg + ("\n" + hint if hint else "")

    def get_msg_quit(self, username):
        return "再見！"

    def impersonate_user(self, username, password):
        pass

    def terminate_impersonation(self, username):
        pass


class ConnAuthorizer(DBAuthorizer):
    def __init__(self, h):
        self.h = h

    def has_perm(self, username, perm, path=None):
        if path is None:
            path = self.h.fs.ftp2fs(self.h.fs.cwd)
        ok = policy.allowed(self.h.zf_acc, perm, path)
        if not ok and perm in "aw":
            _log(self.h, "blocked", policy.rel(path), note="沒有權限上傳到這裡")
        return ok


class ZFS(AbstractedFS):
    """隱藏暫存區與別人的私人資料夾。"""

    def listdir(self, path):
        names = super().listdir(path)
        return policy.visible(self.cmd_channel.zf_acc, path, names)

    def listdirinfo(self, path):
        return self.listdir(path)

    def validpath(self, path):
        if not super().validpath(path):
            return False
        parts = policy.rel_parts(path)
        return not (parts and parts[0].lower() == policy.STAGING.lower())


class Handler(FTPHandler):
    abstracted_fs = ZFS
    dtp_handler = ThrottledDTPHandler
    permit_foreign_addresses = False
    zf_acc = None

    # ---- 編碼：舊版 Windows 檔案總管用 Big5 傳中文檔名
    def decode(self, b):
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            if ctx.options().get("ftp_encoding", "auto") in ("auto", "big5"):
                self.encoding = "cp950"
                return b.decode("cp950", "replace")
            return b.decode("utf-8", "replace")

    def on_connect(self):
        if ctx.options().get("ftp_encoding") == "big5":
            self.encoding = "cp950"
        self.zf_t0 = time.time()
        self.zf_ip = self.remote_ip
        self.zf_xfer = None
        with _lock:
            CONNS[id(self)] = self

    def on_disconnect(self):
        with _lock:
            CONNS.pop(id(self), None)
        if self.zf_acc:
            _log(self, "logout", note="連線結束（%d 秒）" % (time.time() - self.zf_t0))

    # ---- 登入
    def handle_auth_success(self, home, password, msg_login):
        acc = self.zf_acc
        home = policy.account_root(acc)
        policy.ensure_personal(acc)
        kb = int(acc.get("speed_kb") or 0)
        if kb:
            self.dtp_handler = type("ZFThrottle", (ThrottledDTPHandler,), dict(read_limit=kb * 1024, write_limit=kb * 1024))
        self.authorizer = ConnAuthorizer(self)
        super().handle_auth_success(home, password, msg_login)

    def on_login(self, username):
        if username != "anonymous":
            try:
                ctx.base().account_touch(username, self.remote_ip)
            except Exception:
                pass
        _log(self, "login", note=self.zf_acc.get("name") or "")

    def on_login_failed(self, username, password):
        ctx.base().transfer(username, self.remote_ip, "fail", note="帳號或密碼錯誤")

    # ---- 權限：pyftpdlib 每個指令前會呼叫 authorizer.has_perm(username, perm, path)
    #      登入後換成「這個連線專用」的授權物件，才知道是哪個帳號
    def run_as_current_user(self, function, *args, **kwargs):
        return function(*args, **kwargs)

    # ---- 上傳：先寫到暫存區
    def ftp_STOR(self, file, mode="w"):
        why = policy.upload_blocked(self.zf_acc)
        if why:
            self.respond("552 " + why)
            _log(self, "blocked", policy.rel(file), note=why)
            return
        opts = ctx.options()
        self.zf_target = None
        if "a" not in mode and not self._restart_position:
            exists = os.path.exists(file)
            if exists and not policy.allowed(self.zf_acc, "d", file):
                pass                                     # 沒刪除權：放行時自動改名，不覆蓋別人的檔案
            self.zf_target = (file, exists and policy.allowed(self.zf_acc, "d", file))
            st = os.path.join(policy.staging_dir(), "%s.zfpart" % uuid.uuid4().hex)
            self.zf_staging = st
            self.zf_xfer = dict(op="upload", path=policy.rel(file), t=time.time())
            return super().ftp_STOR(st, mode) and file
        _ = opts
        self.zf_xfer = dict(op="upload", path=policy.rel(file), t=time.time())
        return super().ftp_STOR(file, mode)

    def ftp_RETR(self, file):
        self.zf_xfer = dict(op="download", path=policy.rel(file), t=time.time())
        return super().ftp_RETR(file)

    def on_file_received(self, file):
        t = getattr(self, "zf_target", None)
        secs = time.time() - (self.zf_xfer or {}).get("t", time.time())
        self.zf_xfer = None
        if t and os.path.normcase(file) == os.path.normcase(getattr(self, "zf_staging", "")):
            self.zf_target = None
            mx = int(ctx.options().get("max_upload_mb") or 0)
            size = os.path.getsize(file) if os.path.exists(file) else 0
            if mx and size > mx * 1024 * 1024:
                os.remove(file)
                _log(self, "blocked", policy.rel(t[0]), size, note="超過單檔上限 %d MB" % mx)
                return
            uploads.submit(file, t[0], self.username, self.remote_ip, "ftp", overwrite=t[1], size=size, secs=secs)
        else:
            _log(self, "upload", policy.rel(file), _size(file), secs, note="續傳／附加（不經暫存區）")

    def on_incomplete_file_received(self, file):
        self.zf_xfer = None
        t = getattr(self, "zf_target", None)
        if t:
            try:
                os.remove(file)
            except OSError:
                pass
            _log(self, "upload", policy.rel(t[0]), status="incomplete", note="上傳中斷")
        else:
            _log(self, "upload", policy.rel(file), status="incomplete", note="上傳中斷")

    def on_file_sent(self, file):
        x = self.zf_xfer or {}
        self.zf_xfer = None
        _log(self, "download", policy.rel(file), _size(file), time.time() - x.get("t", time.time()))

    def on_incomplete_file_sent(self, file):
        self.zf_xfer = None
        _log(self, "download", policy.rel(file), status="incomplete", note="下載中斷")

    def ftp_DELE(self, path):
        r = super().ftp_DELE(path)
        if r:
            _log(self, "delete", policy.rel(path))
        return r

    def ftp_MKD(self, path):
        r = super().ftp_MKD(path)
        if r:
            _log(self, "mkdir", policy.rel(path))
        return r

    def ftp_RNTO(self, path):
        src = self._rnfr
        r = super().ftp_RNTO(path)
        if src:
            _log(self, "rename", policy.rel(path), note="原本 " + policy.rel(src))
        return r


def _perm_name(p):
    return {"e": "進入資料夾", "l": "列出檔案", "r": "下載", "a": "續傳", "d": "刪除", "f": "改名", "m": "建立資料夾",
            "w": "上傳", "M": "改屬性", "T": "改時間"}.get(p, p)


def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def _log(h, op, path="", size=0, secs=0.0, status="ok", note=""):
    try:
        ctx.base().transfer(h.username or "", h.remote_ip, op, path, size, secs, status, note, "ftp")
    except Exception:
        pass


# ================================================================ 啟動／停止
def running():
    return SRV["server"] is not None and SRV["thread"] is not None and SRV["thread"].is_alive()


def start():
    if running():
        return status()
    opts = ctx.options(fresh=True)
    port = int(opts.get("ftp_port") or 2121)
    Handler.banner = (opts.get("banner") or "資料助秘FTP伺服器") + "（資料助秘FTP伺服器）"
    Handler.passive_ports = range(int(opts.get("passive_from") or 60000), int(opts.get("passive_to") or 60100) + 1)
    Handler.authorizer = DBAuthorizer()
    Handler.use_sendfile = False
    policy.staging_dir()
    _clean_staging()
    try:
        srv = FTPServer(("0.0.0.0", port), Handler)
    except OSError as e:
        SRV["error"] = "連接埠 %d 被其他程式佔用，請到「伺服器設定」換一個（例如 2122）：%s" % (port, e)
        raise BizError(SRV["error"])
    srv.max_cons = int(opts.get("max_cons") or 60)
    srv.max_cons_per_ip = int(opts.get("max_cons_per_ip") or 10)
    SRV.update(server=srv, started=time.time(), port=port, error="")
    t = threading.Thread(target=_serve, args=(srv,), name="zf-ftp", daemon=True)
    SRV["thread"] = t
    t.start()
    uploads.start()
    _start_sampler()
    ctx.event("FTP 伺服器已啟動（連接埠 %d）" % port)
    return status()


def _serve(srv):
    try:
        srv.serve_forever(timeout=0.5, blocking=True, handle_exit=False)
    except Exception as e:
        SRV["error"] = "FTP 伺服器停止：%s" % e
    finally:
        try:
            ctx.DB["db"].close()
        except Exception:
            pass


def stop():
    srv = SRV["server"]
    if not srv:
        return status()
    SRV["server"] = None
    try:
        srv.close_all()
    except Exception:
        pass
    with _lock:
        CONNS.clear()
    ctx.event("FTP 伺服器已停止")
    return status()


def kick(cid):
    with _lock:
        h = CONNS.get(int(cid))
    if not h:
        return False
    srv = SRV["server"]
    try:
        srv.ioloop.call_later(0, h.close)
    except Exception:
        h.close()
    ctx.event("已中斷 %s（%s）的連線" % (h.username or "未登入", h.remote_ip), "warn")
    return True


def _clean_staging():
    """上次沒處理完的暫存檔（程式被強制關閉）：超過一天的刪除。"""
    d = policy.staging_dir()
    for n in os.listdir(d):
        p = os.path.join(d, n)
        try:
            if time.time() - os.path.getmtime(p) > 86400:
                import shutil
                shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass


# ================================================================ 觀測
def connections():
    out = []
    with _lock:
        hs = list(CONNS.values())
    now = time.time()
    for h in hs:
        dc = getattr(h, "data_channel", None)
        x = getattr(h, "zf_xfer", None)
        cur = None
        if dc is not None and x:
            try:
                done = dc.get_transmitted_bytes()
                el = max(0.001, dc.get_elapsed_time())
                cur = dict(op=x["op"], path=x["path"], bytes=done, speed=done / el)
            except Exception:
                cur = dict(op=x["op"], path=x["path"], bytes=0, speed=0)
        acc = h.zf_acc or {}
        out.append(dict(id=id(h), user=h.username or "", name=acc.get("name", ""), ip=h.remote_ip, via="ftp",
                        login=bool(h.authenticated), since=int(now - getattr(h, "zf_t0", now)), cwd=getattr(h.fs, "cwd", "") if h.fs else "",
                        xfer=cur))
    return out


def _start_sampler():
    if SPEED.get("thread") and SPEED["thread"].is_alive():
        return
    t = threading.Thread(target=_sample_loop, name="zf-sampler", daemon=True)
    SPEED["thread"] = t
    t.start()


def _sample_loop():
    from . import webshare
    while True:
        time.sleep(1)
        up = down = 0
        seen = {}
        for c in connections():
            x = c.get("xfer")
            if x:
                prev = SPEED["last"].get(c["id"], (x["path"], 0))
                delta = x["bytes"] - prev[1] if prev[0] == x["path"] else x["bytes"]
                seen[c["id"]] = (x["path"], x["bytes"])
                if x["op"] == "upload":
                    up += max(0, delta)
                else:
                    down += max(0, delta)
        w_up, w_down = webshare.take_counters()
        up += w_up
        down += w_down
        SPEED["last"] = seen
        SPEED["up_total"] += up
        SPEED["down_total"] += down
        n = len(CONNS) + webshare.active_count()
        SPEED["hist"].append((int(time.time()), up, down, n))
        del SPEED["hist"][:-120]


def status():
    from . import webshare
    opts = ctx.options()
    return dict(ftp=running(), ftp_port=SRV["port"] or int(opts.get("ftp_port") or 2121), error=SRV["error"],
                since=int(time.time() - SRV["started"]) if running() else 0,
                web=webshare.running(), web_port=webshare.port() or int(opts.get("web_port") or 8021),
                web_error=webshare.SRV["error"],
                addresses=lan_addresses(), conns=len(CONNS) + webshare.active_count(), scanning=uploads.pending(),
                emergency=bool(opts.get("emergency")), emergency_reason=opts.get("emergency_reason", ""),
                anonymous=bool(opts.get("anonymous")), share_root=ctx.share_root(),
                helper_url=ctx.HELPER_URL, helper_ios=ctx.HELPER_IOS)


def lan_addresses():
    """這台電腦在區域網路上的 IPv4 位址（同一個網域的人用這個連線）。"""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    ips = [ip for ip in ips if not ip.startswith(("127.", "169.254."))]
    return ips or ["127.0.0.1"]
