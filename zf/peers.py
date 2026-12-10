"""同一個網域的多台「資料助秘FTP伺服器」互相合作。

* 自動發現：每台每 3 秒用 UDP 廣播自己的狀態（空間、連線、匯入、掃毒佇列、速度），其他台收集起來
* 配對／驗證：要看別台的觀測視窗、把匯入轉過去、把檔案搬過去之前，要輸入對方畫面上的「隨機六碼」
  （每次用過就換、10 分鐘自動換）或管理者設定的「固定六碼」。驗證用挑戰碼：SHA256(碼|隨機數|對方編號)，
  碼本身不在網路上傳；同一個位址錯 5 次鎖 10 分鐘。配對成功雙方各自發一把通行權杖給對方。
* 伺服器之間的連線：獨立的區網連接埠（預設 8022，和 FTP、網頁分享分開）
* 瓶頸分析：比較各台的空間、匯入佇列、等待來源、掃毒佇列、連線數，找出最需要先處理的那一台
* 空間不足轉移：這台進入緊急控管時，FTP／網頁上傳會告訴使用者改連哪一台（訊息裡有 ZF-MOVED 標記，
  「小柯機器人FTP助手」看到會跳出提示）；暫停中的匯入改送到那一台（由那一台掃毒後放進分享區）
* 搬移已匯入的檔案：選檔案 → 輸入對方六碼 → 傳過去、對方掃毒確認收到 → 才刪掉這台的檔案，空出空間
"""
import hashlib
import http.client
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import APP_VERSION, ctx, policy
from .core import BizError

DISCO_PORT = 47933
BEACON_SECS = 3
STALE_SECS = 12
CODE_SECS = 600
MAX_FAILS = 5
LOCK_SECS = 600

STATE = {"server": None, "port": 0, "error": "", "seen": {}, "code": "", "code_t": 0.0, "nonces": {}, "fails": {},
         "stop": threading.Event(), "threads": [], "redirect_note": ""}
JOBS = {}                     # 搬移工作：id → dict
_lock = threading.Lock()


# ================================================================ 本機資料
def _o():
    return ctx.options()


def my_id():
    o = _o()
    sid = o.get("server_id")
    if not sid:
        sid = uuid.uuid4().hex[:12]
        ctx.base().set_options(dict(server_id=sid))
        ctx.invalidate()
    return sid


def my_name():
    o = _o()
    return (o.get("server_name") or "").strip() or (ctx.base().company().get("name") or "").strip() or socket.gethostname()


def peers():
    return dict(_o().get("peers") or {})


def _save_peers(p):
    ctx.base().set_options(dict(peers=p))
    ctx.invalidate()


def peer_port():
    return int(_o().get("peer_port") or 8022)


def addresses():
    from . import ftpserver
    try:
        return ftpserver.lan_addresses()
    except Exception:
        return []


# ================================================================ 配對碼
def pair_code(refresh=False):
    """目前這台的配對碼（固定碼模式回傳固定碼）。"""
    o = _o()
    if o.get("pair_mode") == "fixed" and len(str(o.get("pair_fixed") or "")) == 6:
        return dict(code=str(o["pair_fixed"]), mode="fixed", left=0)
    with _lock:
        if refresh or not STATE["code"] or time.time() - STATE["code_t"] > CODE_SECS:
            STATE["code"] = "%06d" % secrets.randbelow(1000000)
            STATE["code_t"] = time.time()
        return dict(code=STATE["code"], mode="random", left=int(CODE_SECS - (time.time() - STATE["code_t"])))


def _proof(code, nonce, sid):
    return hashlib.sha256(("%s|%s|%s" % (code, nonce, sid)).encode()).hexdigest()


# ================================================================ 狀態（廣播與觀測用）
def info():
    from . import ftpserver, space, uploads, webshare
    o = _o()
    d = space.STATE.get("disk") or space.disk()
    st = ftpserver.status()
    h = ftpserver.SPEED["hist"][-3:]
    up = int(sum(x[1] for x in h) / len(h)) if h else 0
    down = int(sum(x[2] for x in h) / len(h)) if h else 0
    db = ctx.DB["db"]
    imp = {"running": 0, "waiting": 0, "paused": 0, "scheduled": 0}
    left = 0
    try:
        for r in db.rows("SELECT status, COUNT(*) n FROM zf_import WHERE status IN ('running','waiting','paused','scheduled') GROUP BY status"):
            imp[r["status"]] = int(r["n"])
        left = int(db.value("SELECT COUNT(*) FROM zf_import_item i JOIN zf_import m ON m.id=i.import_id "
                            "WHERE m.status IN ('running','waiting','paused','scheduled') AND i.status='pending'") or 0)
    except Exception:
        pass
    tgt = redirect_target() if o.get("emergency") else None
    return dict(zf=1, id=my_id(), name=my_name(), ver=APP_VERSION, peer_port=peer_port(),
                ftp=bool(st.get("ftp")), web=bool(st.get("web")), ftp_port=int(o.get("ftp_port") or 2121),
                web_port=int(o.get("web_port") or 8021), pct=d.get("pct", 0), free=d.get("free", 0), total=d.get("total", 0),
                emergency=bool(o.get("emergency")), reason=o.get("emergency_reason", ""), warn_pct=o.get("disk_warn_pct") or 85,
                conns=len(ftpserver.connections()) + webshare.active_count(), max_cons=int(o.get("max_cons") or 60),
                up=up, down=down, scan_q=uploads.pending(), imp=imp, imp_left=left,
                redirect=dict(id=tgt["id"], name=tgt["name"]) if tgt else None, t=time.time())


# ================================================================ 自動發現（UDP 廣播）
def _bcast_targets():
    out = {"255.255.255.255"}
    for a in addresses():
        p = a.split(".")
        if len(p) == 4:
            out.add(".".join(p[:3] + ["255"]))
    return out


def _beacon_loop():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    while not STATE["stop"].is_set():
        try:
            if ctx.DB.get("db"):
                data = json.dumps(info(), ensure_ascii=False).encode()
                for t in _bcast_targets():
                    try:
                        s.sendto(data, (t, DISCO_PORT))
                    except OSError:
                        pass
        except Exception:
            pass
        _housekeeping()
        STATE["stop"].wait(BEACON_SECS)


def _listen_loop():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("", DISCO_PORT))
    except OSError as e:
        STATE["error"] = "收不到其他伺服器的廣播（UDP %d：%s）" % (DISCO_PORT, e)
        return
    s.settimeout(1.0)
    me = None
    while not STATE["stop"].is_set():
        try:
            data, (ip, _port) = s.recvfrom(65535)
        except socket.timeout:
            continue
        except OSError:
            continue
        try:
            b = json.loads(data.decode("utf-8"))
        except ValueError:
            continue
        if not isinstance(b, dict) or b.get("zf") != 1 or not b.get("id"):
            continue
        me = me or my_id()
        if b["id"] == me:
            continue
        b["ip"] = ip
        b["seen"] = time.time()
        with _lock:
            STATE["seen"][b["id"]] = b
        p = peers().get(b["id"])
        if p and (p.get("ip") != ip or p.get("port") != b.get("peer_port") or p.get("name") != b.get("name")):
            allp = peers()
            allp[b["id"]].update(ip=ip, port=b.get("peer_port"), name=b.get("name"))
            _save_peers(allp)


def _housekeeping():
    now = time.time()
    with _lock:
        for k in [k for k, v in STATE["nonces"].items() if now - v["t"] > 120]:
            STATE["nonces"].pop(k, None)
        for k in [k for k, v in STATE["seen"].items() if now - v["seen"] > 600]:
            STATE["seen"].pop(k, None)
    try:
        _auto_forward()
    except Exception:
        pass


def seen():
    now = time.time()
    with _lock:
        return [dict(v, online=now - v["seen"] < STALE_SECS) for v in STATE["seen"].values()]


# ================================================================ 伺服器之間的 HTTP（被呼叫端）
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ZMSFtpPeer"

    def log_message(self, *a):
        pass

    def _send(self, code, data):
        raw = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except OSError:
            pass

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}

    def _auth(self):
        pid = self.headers.get("X-ZF-From", "")
        tok = self.headers.get("X-ZF-Token", "")
        p = peers().get(pid)
        if not p or not tok or not secrets.compare_digest(str(p.get("tok_in") or ""), tok):
            raise PermissionError("尚未配對或配對已失效，請重新輸入對方的六碼")
        return pid, p

    def _route(self, method):
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            fn = ROUTES.get((method, u.path))
            if not fn:
                return self._send(404, {"ok": False, "error": "沒有這個功能"})
            data = fn(self, q)
            if data is not None:
                self._send(200, {"ok": True, "data": data})
        except PermissionError as e:
            self._send(403, {"ok": False, "error": str(e)})
        except BizError as e:
            self._send(400, {"ok": False, "error": str(e)})
        except Exception as e:
            self._send(500, {"ok": False, "error": "%s: %s" % (type(e).__name__, e)})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")


def p_hello(h, q):
    return dict(id=my_id(), name=my_name(), ver=APP_VERSION, mode=pair_code()["mode"])


def p_chal(h, q):
    ip = h.client_address[0]
    f = STATE["fails"].get(ip)
    if f and f["n"] >= MAX_FAILS and time.time() - f["t"] < LOCK_SECS:
        raise PermissionError("六碼錯太多次，請 %d 分鐘後再試" % max(1, int((LOCK_SECS - (time.time() - f["t"])) / 60)))
    n = secrets.token_hex(16)
    with _lock:
        STATE["nonces"][n] = dict(ip=ip, t=time.time())
    return dict(nonce=n, id=my_id(), name=my_name())


def p_pair(h, q):
    b = h._body()
    ip = h.client_address[0]
    with _lock:
        nn = STATE["nonces"].pop(b.get("nonce", ""), None)
    if not nn or nn["ip"] != ip:
        raise PermissionError("驗證逾時，請再試一次")
    code = pair_code()["code"]
    if not secrets.compare_digest(_proof(code, b["nonce"], my_id()), str(b.get("proof") or "")):
        f = STATE["fails"].setdefault(ip, dict(n=0, t=0))
        if time.time() - f["t"] > LOCK_SECS:
            f["n"] = 0
        f["n"] += 1
        f["t"] = time.time()
        ctx.event("⚠ %s（%s）輸入的六碼不正確（第 %d 次）" % (b.get("name") or "?", ip, f["n"]), "warn", "peer")
        raise PermissionError("六碼不正確" + ("，已錯 %d 次，暫停 10 分鐘" % f["n"] if f["n"] >= MAX_FAILS else "（還可以再試 %d 次）" % (MAX_FAILS - f["n"])))
    STATE["fails"].pop(ip, None)
    pid = str(b.get("id") or "")[:20]
    if not pid or not b.get("tok"):
        raise BizError("配對資料不完整")
    tok_in = secrets.token_urlsafe(24)
    allp = peers()
    allp[pid] = dict(name=str(b.get("name") or "")[:60], ip=ip, port=int(b.get("port") or 8022), tok_in=tok_in,
                     tok_out=str(b["tok"])[:80], paired_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    _save_peers(allp)
    if pair_code()["mode"] == "random":
        pair_code(refresh=True)                       # 隨機碼用過就換
    ctx.event("🔗 已和「%s」（%s）配對" % (allp[pid]["name"], ip), "info", "peer")
    return dict(id=my_id(), name=my_name(), tok=tok_in)


def p_info(h, q):
    h._auth()
    return info()


def p_monitor(h, q):
    h._auth()
    from . import ftpserver, uploads, webshare
    a = ctx.base()
    ev = a.events(80, int(q.get("since_event") or 0))
    xf = a.transfers(80, since_id=int(q.get("since_xfer") or 0))
    for r in ev + xf:
        r["at"] = str(r["at"])
    imps = a.db.rows("SELECT id, mark, name, status, total, done_n, bad_n, bytes, message, run_at FROM zf_import "
                     "WHERE status NOT IN ('done','cancelled') OR ended_at > NOW() - INTERVAL 1 DAY ORDER BY id DESC LIMIT 8")
    for r in imps:
        r["run_at"] = str(r["run_at"]) if r["run_at"] else None
    return dict(status=ftpserver.status(), conns=ftpserver.connections() + webshare.sessions(),
                speed=ftpserver.SPEED["hist"][-120:], events=ev, transfers=xf,
                totals=dict(up=ftpserver.SPEED["up_total"], down=ftpserver.SPEED["down_total"]),
                scanning=uploads.pending(), scan_note=uploads.STATE["last"], today=a.traffic_today(),
                info=info(), imports=imps)


def p_accounts(h, q):
    """收到轉過來的 FTP 帳號（密碼雜湊直接沿用，原本的帳號密碼就能登入這一台）。已有的帳號不覆蓋。"""
    pid, p = h._auth()
    rows = h._body().get("rows") or []
    db = ctx.DB["db"]
    n = 0
    for r in rows:
        un = str(r.get("uname") or "")
        if not un or db.value("SELECT 1 FROM zf_account WHERE uname=%s", (un,)):
            continue
        vals = dict(uname=un, name=str(r.get("name") or un)[:60], pw_hash=r.get("pw_hash") or "", pw_hint=r.get("pw_hint") or "",
                    perm=r.get("perm") or "upload", home=r.get("home") or "", grp=r.get("grp") or "", leader=int(r.get("leader") or 0),
                    quota_mb=int(r.get("quota_mb") or 0), speed_kb=int(r.get("speed_kb") or 0), expires_at=r.get("expires_at") or None,
                    active=1, note=("從「%s」轉過來" % p.get("name"))[:200], demo=0)
        db.exec("INSERT INTO zf_account (%s) VALUES (%s)" % (", ".join(vals), ", ".join(["%s"] * len(vals))), tuple(vals.values()))
        n += 1
    if n:
        ctx.event("👥 收到「%s」轉過來的 %d 個 FTP 帳號（原本的帳號密碼可以直接登入這一台）" % (p.get("name"), n), "info", "peer")
    return dict(added=n)


def p_file(h, q):
    """收一個檔案：先放暫存區，交給上傳掃毒流程（掃過沒問題才放進分享區）。回傳傳輸紀錄編號給對方查結果。"""
    from . import uploads
    pid, p = h._auth()
    o = _o()
    n = int(h.headers.get("Content-Length") or 0)
    if o.get("emergency"):
        h.rfile.read(n)
        raise BizError("這一台也在緊急控管（%s），不能收檔案" % (o.get("emergency_reason") or "空間不足"))
    parts = [x for x in str(q.get("path", "")).replace("\\", "/").split("/") if x and x not in (".", "..")]
    if not parts or parts[0].lower() == policy.STAGING.lower():
        h.rfile.read(n)
        raise BizError("路徑不正確")
    target = os.path.join(ctx.share_root(), *parts)
    st = os.path.join(policy.staging_dir(), "%s.zfpart" % uuid.uuid4().hex)
    t0 = time.time()
    left = n
    with open(st, "wb") as f:
        while left > 0:
            buf = h.rfile.read(min(1 << 20, left))
            if not buf:
                break
            f.write(buf)
            left -= len(buf)
    if left:
        os.remove(st)
        raise BizError("傳輸中斷")
    who = ("轉自:" + str(p.get("name") or pid))[:40]
    tid = uploads.submit(st, target, who, h.client_address[0], "peer", overwrite=False, size=n, secs=time.time() - t0)
    return dict(tid=tid)


def p_xfer(h, q):
    h._auth()
    ids = [int(x) for x in str(q.get("ids") or "").split(",") if x.strip().isdigit()][:500]
    if not ids:
        return []
    rows = ctx.DB["db"].rows("SELECT id, status, path, note FROM zf_transfer WHERE id IN (%s)" % ",".join(["%s"] * len(ids)), tuple(ids))
    return rows


def p_notice(h, q):
    pid, p = h._auth()
    b = h._body()
    ctx.event("📨 「%s」：%s" % (p.get("name") or pid, str(b.get("message") or "")[:300]), b.get("level") or "info", "peer")
    out = {}
    if b.get("start_service"):
        # 別台把 FTP 上傳轉到這一台：這台的 FTP／網頁分享沒開就自動開，使用者改連才連得上
        from . import ftpserver, webshare
        for name, mod in (("ftp", ftpserver), ("web", webshare)):
            try:
                if not mod.running():
                    mod.start()
                    ctx.event("▶ 「%s」把上傳轉到這一台，已自動開啟%s" % (p.get("name") or pid, "FTP" if name == "ftp" else "網頁分享"), "warn", "peer")
                out[name] = True
            except Exception as e:
                out[name] = False
                out[name + "_error"] = str(e)
    return out


ROUTES = {("GET", "/peer/hello"): p_hello, ("GET", "/peer/chal"): p_chal, ("POST", "/peer/pair"): p_pair,
          ("GET", "/peer/info"): p_info, ("GET", "/peer/monitor"): p_monitor, ("POST", "/peer/accounts"): p_accounts,
          ("PUT", "/peer/file"): p_file, ("GET", "/peer/xfer"): p_xfer, ("POST", "/peer/notice"): p_notice}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def start():
    """程式開啟時就啟動（和 FTP 開關無關）：伺服器之間的連接埠＋廣播。"""
    if STATE["server"]:
        return
    STATE["stop"].clear()
    p = peer_port()
    try:
        srv = Server(("0.0.0.0", p), H)
        STATE.update(server=srv, port=p, error="")
        threading.Thread(target=srv.serve_forever, name="zf-peer", daemon=True).start()
    except OSError as e:
        STATE["error"] = "伺服器之間的連接埠 %d 被佔用：%s" % (p, e)
    for fn in (_beacon_loop, _listen_loop):
        t = threading.Thread(target=fn, name="zf-" + fn.__name__, daemon=True)
        t.start()
        STATE["threads"].append(t)


def stop():
    STATE["stop"].set()
    srv = STATE["server"]
    if srv:
        STATE["server"] = None
        threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()


# ================================================================ 呼叫別台（呼叫端）
def _conn(ip, port, timeout):
    return http.client.HTTPConnection(ip, int(port), timeout=timeout)


def _req(ip, port, method, path, body=None, headers=None, timeout=15, raw=None):
    c = _conn(ip, port, timeout)
    try:
        hd = dict(headers or {})
        data = raw
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode()
            hd["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=hd)
        r = c.getresponse()
        txt = r.read().decode("utf-8", "replace")
    except OSError as e:
        raise BizError("連不到 %s:%s（%s）。對方的程式有開嗎？防火牆有允許嗎？" % (ip, port, e))
    finally:
        c.close()
    try:
        j = json.loads(txt)
    except ValueError:
        raise BizError("對方回應不正確（%s）" % txt[:80])
    if not j.get("ok"):
        raise BizError(j.get("error") or "對方拒絕")
    return j.get("data")


def _addr(pid):
    p = peers().get(pid)
    s = STATE["seen"].get(pid) or {}
    if not p and not s:
        raise BizError("找不到這台伺服器")
    ip = s.get("ip") or (p or {}).get("ip")
    port = s.get("peer_port") or (p or {}).get("port") or 8022
    return ip, port, p


def call(pid, method, path, body=None, timeout=15, raw=None, headers=None):
    ip, port, p = _addr(pid)
    if not p or not p.get("tok_out"):
        raise BizError("還沒和「%s」配對，請先輸入對方畫面上的六碼" % ((STATE["seen"].get(pid) or {}).get("name") or pid))
    hd = {"X-ZF-From": my_id(), "X-ZF-Token": p["tok_out"]}
    hd.update(headers or {})
    return _req(ip, port, method, path, body, hd, timeout, raw)


def pair(code, pid="", ip="", port=0):
    """輸入對方的六碼配對（也用來在搬移前重新驗證）。"""
    code = str(code or "").strip()
    if not (len(code) == 6 and code.isdigit()):
        raise BizError("請輸入對方畫面上的 6 位數字")
    if pid:
        ip, port, _ = _addr(pid)
    if not ip:
        raise BizError("請選擇伺服器或輸入位址")
    port = int(port or 8022)
    ch = _req(ip, port, "GET", "/peer/chal")
    tok_in = secrets.token_urlsafe(24)
    r = _req(ip, port, "POST", "/peer/pair", dict(id=my_id(), name=my_name(), port=peer_port(), nonce=ch["nonce"],
                                                  proof=_proof(code, ch["nonce"], ch["id"]), tok=tok_in))
    allp = peers()
    allp[r["id"]] = dict(name=r["name"], ip=ip, port=port, tok_in=tok_in, tok_out=r["tok"],
                         paired_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    _save_peers(allp)
    ctx.event("🔗 已和「%s」（%s）配對" % (r["name"], ip), "info", "peer")
    return dict(id=r["id"], name=r["name"])


def unpair(pid):
    allp = peers()
    x = allp.pop(pid, None)
    _save_peers(allp)
    o = _o()
    if o.get("redirect_to") == pid:
        ctx.base().set_options(dict(redirect_to=""))
        ctx.invalidate()
    return bool(x)


# ================================================================ 空間不足：轉移匯入點
def candidates():
    """可以接手的伺服器：已配對、在線、沒有緊急控管；剩餘空間多的優先。"""
    out = []
    pp = peers()
    for s in seen():
        if s["id"] in pp and s["online"] and not s.get("emergency"):
            out.append(s)
    return sorted(out, key=lambda s: -(s.get("free") or 0))


def redirect_target():
    o = _o()
    if o.get("redirect_auto") is False:
        return None
    c = candidates()
    want = o.get("redirect_to") or ""
    if want:
        c = [x for x in c if x["id"] == want] or []
    return c[0] if c else None


def moved_hint():
    """給 FTP／網頁使用者看的轉移訊息（含 ZF-MOVED 標記，小柯機器人FTP助手會解析）。沒有轉移時回傳空字串。"""
    o = _o()
    if not o.get("emergency"):
        return ""
    t = redirect_target()
    if not t:
        return ""
    url = "ftp://%s:%s" % (t["ip"], t.get("ftp_port") or 2121)
    return "本伺服器空間不足，上傳已轉到「%s」：%s（帳號密碼相同）ZF-MOVED %s %s" % (t["name"], url, url, t["name"])


def moved_info():
    t = redirect_target() if _o().get("emergency") else None
    if not t:
        return None
    return dict(name=t["name"], ftp="ftp://%s:%s" % (t["ip"], t.get("ftp_port") or 2121),
                web="http://%s:%s/" % (t["ip"], t.get("web_port") or 8021), ip=t["ip"])


def push_accounts(pid):
    rows = ctx.DB["db"].rows("SELECT uname, name, pw_hash, pw_hint, perm, home, grp, leader, quota_mb, speed_kb, expires_at "
                             "FROM zf_account WHERE active=1")
    for r in rows:
        r["expires_at"] = str(r["expires_at"]) if r["expires_at"] else None
    return call(pid, "POST", "/peer/accounts", dict(rows=rows))


_fwd = {"last": 0, "done": set()}


def _auto_forward():
    """緊急控管中：把因空間不足暫停的匯入改送到接手的伺服器，並把 FTP 帳號同步過去。"""
    o = _o()
    if not o.get("emergency") or o.get("redirect_auto") is False or time.time() - _fwd["last"] < 10:
        return
    _fwd["last"] = time.time()
    t = redirect_target()
    if not t:
        return
    if t["id"] not in _fwd["done"]:
        try:
            push_accounts(t["id"])
            r = call(t["id"], "POST", "/peer/notice", dict(message="空間不足，FTP 上傳與匯入轉到這一台（帳號已同步）", level="warn", start_service=True)) or {}
            if r.get("ftp") is False:
                ctx.event("⚠ 「%s」的 FTP 開不起來：%s" % (t["name"], r.get("ftp_error") or ""), "error", "peer")
            _fwd["done"].add(t["id"])
            ctx.event("↪ 空間不足：上傳與匯入轉到「%s」（%s），FTP 帳號已同步過去" % (t["name"], t["ip"]), "warn", "peer")
        except Exception as e:
            ctx.event("轉移到「%s」失敗：%s" % (t["name"], e), "error", "peer")
            return
    db = ctx.DB["db"]
    for r in db.rows("SELECT id, mark, options FROM zf_import WHERE status='paused' AND message LIKE '緊急控管%%'"):
        forward_import(r["id"], t["id"], auto=True)


def forward_import(iid, pid, auto=False, who="system"):
    """把一批匯入改送到別台（還沒匯入的檔案由這台讀來源、掃毒後傳過去）。"""
    db = ctx.DB["db"]
    r = db.row("SELECT * FROM zf_import WHERE id=%s OR mark=%s", (iid, str(iid)))
    if not r:
        raise BizError("找不到這批匯入")
    if r["status"] in ("done", "cancelled"):
        raise BizError("這批匯入已經結束")
    ip, port, p = _addr(pid)
    if not p:
        raise BizError("還沒和這台配對")
    o = json.loads(r["options"] or "{}")
    o["forward_to"] = pid
    o["forward_name"] = p.get("name")
    db.exec("UPDATE zf_import SET options=%s, status='scheduled', run_at=NULL, message=%s WHERE id=%s",
            (json.dumps(o, ensure_ascii=False), "↪ 匯入點轉到「%s」（%s）" % (p.get("name"), "空間不足自動轉移" if auto else who), r["id"]))
    ctx.event("↪ 匯入 %s 轉到「%s」%s" % (r["mark"], p.get("name"), "（空間不足自動轉移）" if auto else ""), "warn", "import")
    try:
        call(pid, "POST", "/peer/notice", dict(message="匯入 %s「%s」轉到這一台" % (r["mark"], r["name"])))
    except Exception:
        pass
    return dict(mark=r["mark"], to=p.get("name"))


def send_file(pid, src, rel):
    """把一個檔案送到別台（回傳對方的傳輸紀錄編號）。"""
    ip, port, p = _addr(pid)
    if not p:
        raise BizError("還沒和這台配對")
    size = os.path.getsize(src)
    c = _conn(ip, port, 120)
    try:
        c.putrequest("PUT", "/peer/file?path=" + urllib.parse.quote(rel))
        c.putheader("Content-Length", str(size))
        c.putheader("X-ZF-From", my_id())
        c.putheader("X-ZF-Token", p["tok_out"])
        c.endheaders()
        with open(src, "rb") as f:
            while True:
                buf = f.read(1 << 20)
                if not buf:
                    break
                c.send(buf)
        r = c.getresponse()
        j = json.loads(r.read().decode("utf-8", "replace") or "{}")
    except OSError as e:
        raise BizError("傳到「%s」失敗：%s" % (p.get("name"), e))
    finally:
        c.close()
    if not j.get("ok"):
        raise BizError(j.get("error") or "對方拒絕")
    return j["data"]["tid"]


def wait_results(pid, tids, timeout=180):
    """等對方掃毒完：回傳 {tid: (status, note)}；ok 表示已放進對方的分享區。"""
    out = {}
    t0 = time.time()
    left = list(tids)
    while left and time.time() - t0 < timeout:
        rows = call(pid, "GET", "/peer/xfer?ids=" + ",".join(str(x) for x in left))
        for r in rows or []:
            if r["status"] != "scanning":
                out[r["id"]] = (r["status"], r.get("note") or "")
        left = [x for x in left if x not in out]
        if left:
            time.sleep(1.5)
    for x in left:
        out[x] = ("timeout", "對方還在掃毒，稍後在對方的觀測視窗確認")
    return out


# ================================================================ 搬移已匯入的檔案
def start_move(pid, code, paths, mode="move", dest="", who="admin"):
    """驗證六碼後在背景搬移。paths：分享區內路徑（/講義/a.pdf、/照片）。"""
    pair(code, pid=pid)                                   # 每次搬移都要重新驗證六碼
    root = ctx.share_root()
    files = []
    for rp in paths or []:
        parts = [x for x in str(rp).replace("\\", "/").split("/") if x and x not in (".", "..")]
        if not parts or parts[0].lower() == policy.STAGING.lower():
            continue
        full = os.path.join(root, *parts)
        if os.path.isfile(full):
            if parts[-1].lower() not in policy.HIDDEN:
                files.append(full)
        elif os.path.isdir(full):
            for r, ds, fs in os.walk(full):
                ds[:] = [d for d in ds if d.lower() != policy.STAGING.lower()]
                files += [os.path.join(r, f) for f in fs if not f.endswith(".zfpart") and f.lower() not in policy.HIDDEN]
    if not files:
        raise BizError("沒有可以搬的檔案")
    jid = uuid.uuid4().hex[:8]
    p = peers()[pid]
    job = dict(id=jid, peer=pid, peer_name=p.get("name"), mode=mode, total=len(files), done=0, bad=0,
               bytes=sum(os.path.getsize(f) for f in files), sent=0, freed=0, status="running", message="準備中",
               items=[], started=time.strftime("%H:%M:%S"), who=who, dest=(dest or "").strip("/"))
    JOBS[jid] = job
    threading.Thread(target=_move_run, args=(job, files), name="zf-move", daemon=True).start()
    ctx.event("📦 開始%s %d 個檔案到「%s」" % ("搬移" if mode == "move" else "複製", len(files), p.get("name")), "info", "peer")
    return job


def _move_run(job, files):
    from . import ftpserver
    root = ctx.share_root()
    pid = job["peer"]
    a = ctx.base(job["who"])
    try:
        for i in range(0, len(files), 10):
            if job["status"] == "cancel":
                job["status"], job["message"] = "cancelled", "已取消（已搬的保留在對方）"
                break
            batch = files[i:i + 10]
            sent = {}
            for f in batch:
                rel = os.path.relpath(f, root).replace("\\", "/")
                if job["dest"]:
                    rel = job["dest"] + "/" + rel
                it = dict(path="/" + os.path.relpath(f, root).replace("\\", "/"), size=os.path.getsize(f), status="sending", note="")
                job["items"].append(it)
                job["message"] = "傳送 " + it["path"]
                try:
                    tid = send_file(pid, f, rel)
                    sent[tid] = (f, it)
                    job["sent"] += it["size"]
                    it["status"] = "scanning"
                    it["note"] = "對方掃毒中"
                except Exception as e:
                    it["status"], it["note"] = "failed", str(e)
                    job["bad"] += 1
            if not sent:
                continue
            res = wait_results(pid, list(sent))
            for tid, (f, it) in sent.items():
                st, note = res.get(tid, ("timeout", ""))
                if st == "ok":
                    if job["mode"] == "move":
                        try:
                            os.remove(f)
                            job["freed"] += it["size"]
                            it["status"], it["note"] = "moved", "已搬到對方並刪除這台的檔案"
                        except OSError as e:
                            it["status"], it["note"] = "copied", "對方已收到，但這台刪除失敗：%s" % e
                    else:
                        it["status"], it["note"] = "copied", "已複製到對方"
                    job["done"] += 1
                    a.transfer(("搬到:" + job["peer_name"])[:40], "本機", "upload", it["path"], it["size"], 0, "ok",
                               "搬移" if job["mode"] == "move" else "複製", "peer")
                else:
                    it["status"], it["note"] = ("infected" if st in ("infected", "blocked") else "failed"), (
                        "對方掃毒發現問題，這台的檔案保留：" if st in ("infected", "blocked") else "對方沒有確認收到，這台的檔案保留：") + note
                    job["bad"] += 1
            if len(job["items"]) > 300:
                del job["items"][:-300]
        if job["mode"] == "move":
            _prune_empty(root)
        if job["status"] == "running":
            job["status"] = "done" if not job["bad"] else "partial"
            job["message"] = "完成：%s %d 個、%d 個沒有搬（檔案保留在這台）、空出 %s" % (
                "搬移" if job["mode"] == "move" else "複製", job["done"], job["bad"], _fmt(job["freed"]))
        ctx.event("📦 %s → 「%s」%s" % ("搬移" if job["mode"] == "move" else "複製", job["peer_name"], job["message"]),
                  "warn" if job["bad"] else "info", "peer")
        try:
            call(pid, "POST", "/peer/notice", dict(message="收到%s過來的 %d 個檔案" % ("搬" if job["mode"] == "move" else "複製", job["done"])))
        except Exception:
            pass
        from . import space
        try:
            space.STATE["disk"] = space.disk()
        except Exception:
            pass
        _ = ftpserver
    except Exception as e:
        job["status"], job["message"] = "failed", "搬移中斷：%s" % e
        ctx.event("搬移到「%s」中斷：%s" % (job["peer_name"], e), "error", "peer")


def _prune_empty(root):
    for r, ds, fs in os.walk(root, topdown=False):
        if os.path.normcase(r) == os.path.normcase(root) or policy.STAGING.lower() in r.lower():
            continue
        try:
            if not os.listdir(r):
                os.rmdir(r)
        except OSError:
            pass


def _fmt(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" if u == "B" else "%.1f %s") % (n, u)
        n /= 1024


# ================================================================ 瓶頸分析
def analyze(rows):
    """找出各台的瓶頸，回傳 (每台的問題清單, 依嚴重度排序的建議)。分數越高越需要先處理。"""
    issues = {}
    tips = []
    healthy = sorted([r for r in rows if r.get("online", True) and not r.get("emergency")], key=lambda r: -(r.get("free") or 0))
    for r in rows:
        out = []
        if not r.get("online", True):
            out.append(dict(score=50, kind="offline", text="沒有回應（關機、離開網路或防火牆擋住）"))
        if r.get("emergency"):
            out.append(dict(score=100, kind="space", text="緊急控管中：" + (r.get("reason") or "空間不足")))
        elif (r.get("pct") or 0) >= float(r.get("warn_pct") or 85):
            out.append(dict(score=70, kind="space", text="空間快滿（已用 %.0f%%，剩 %s）" % (r.get("pct") or 0, _fmt(r.get("free")))))
        imp = r.get("imp") or {}
        if imp.get("waiting"):
            out.append(dict(score=65, kind="source", text="%d 批匯入在等待來源（網路磁碟或隨身碟斷線）" % imp["waiting"]))
        if imp.get("paused"):
            out.append(dict(score=60, kind="import", text="%d 批匯入暫停中" % imp["paused"]))
        if (r.get("imp_left") or 0) >= 200:
            out.append(dict(score=45, kind="import", text="匯入佇列還有 %d 個檔案" % r["imp_left"]))
        if (r.get("scan_q") or 0) >= 20:
            out.append(dict(score=55, kind="scan", text="掃毒佇列 %d 個（掃毒跟不上上傳速度）" % r["scan_q"]))
        mc = r.get("max_cons") or 60
        if (r.get("conns") or 0) >= mc * 0.8:
            out.append(dict(score=50, kind="conns", text="連線數 %d／%d 接近上限" % (r.get("conns") or 0, mc)))
        issues[r["id"]] = sorted(out, key=lambda x: -x["score"])
        others = [h for h in healthy if h["id"] != r["id"]]
        for x in out:
            if x["kind"] == "space" and others:
                tips.append(dict(score=x["score"], id=r["id"], name=r["name"], action="forward", to=others[0]["id"], to_name=others[0]["name"],
                                 text="「%s」%s → 建議把匯入點轉到「%s」（剩 %s），並把舊檔案搬過去空出空間" % (
                                     r["name"], x["text"], others[0]["name"], _fmt(others[0].get("free")))))
            elif x["kind"] == "scan":
                tips.append(dict(score=x["score"], id=r["id"], name=r["name"], action="scan",
                                 text="「%s」%s → 可以先關掉 KicomAV 只留 Defender，或把部分人改連別台" % (r["name"], x["text"])))
            elif x["kind"] == "source":
                tips.append(dict(score=x["score"], id=r["id"], name=r["name"], action="source",
                                 text="「%s」%s → 請檢查來源的網路磁碟或隨身碟" % (r["name"], x["text"])))
            elif x["kind"] == "conns" and others:
                tips.append(dict(score=x["score"], id=r["id"], name=r["name"], action="conns", to=others[0]["id"], to_name=others[0]["name"],
                                 text="「%s」%s → 請部分人改連「%s」" % (r["name"], x["text"], others[0]["name"])))
            elif x["kind"] in ("import", "offline"):
                tips.append(dict(score=x["score"], id=r["id"], name=r["name"], action=x["kind"], text="「%s」%s" % (r["name"], x["text"])))
    return issues, sorted(tips, key=lambda t: -t["score"])


def overview():
    """本機＋同網域其他台（觀測總表用）。"""
    me = dict(info(), ip=(addresses() or ["127.0.0.1"])[0], online=True, me=True, paired=True)
    pp = peers()
    rows = [me]
    ids = set()
    for s in seen():
        ids.add(s["id"])
        rows.append(dict(s, me=False, paired=s["id"] in pp))
    for pid, p in pp.items():                         # 配對過但目前沒收到廣播的
        if pid not in ids:
            rows.append(dict(id=pid, name=p.get("name"), ip=p.get("ip"), online=False, me=False, paired=True))
    issues, tips = analyze(rows)
    for r in rows:
        r["issues"] = issues.get(r["id"], [])
        r["score"] = r["issues"][0]["score"] if r["issues"] else 0
    o = _o()
    return dict(rows=rows, tips=tips, code=pair_code(), my_id=my_id(), my_name=my_name(), peer_port=STATE["port"] or peer_port(),
                error=STATE["error"], redirect_auto=o.get("redirect_auto") is not False, redirect_to=o.get("redirect_to") or "",
                target=(redirect_target() or {}).get("id"), jobs=list(JOBS.values())[-10:][::-1])
