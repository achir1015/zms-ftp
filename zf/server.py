"""本機網頁伺服器：管理程式畫面＋ JSON API（只聽 127.0.0.1）。

每次開程式產生一組金鑰（KEY），API 要帶（網址 ?k= 或標頭 X-Key）；登入後另有工作階段代號（X-Session）。
FTP 伺服器（ftpserver.py）與給區網手機用的網頁分享（webshare.py）是另外的連接埠，聽 0.0.0.0。
MCP（mcp_server.py）用 /mcp/call＋ X-MCP-Token 呼叫這裡的同一套功能。
"""
import datetime
import json
import mimetypes
import os
import sys
import secrets
import subprocess
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import APP_NAME, APP_VERSION, CREDIT, ctx, maintenance, policy
from . import scanner as S
from .core import Base, BizError
from .seed import ACCOUNT_PERMS, FUNCS, ROLES, SCENARIOS
from .settings import data_dir, program_dir, resource_dir

KEY = os.environ.get("ZF_KEY") or secrets.token_urlsafe(18)
MCP_TOKEN = secrets.token_urlsafe(24)
STATE = {"db": None, "st": None, "ready": False, "error": "", "native": None, "shell": [], "sim": None}
SESSIONS = {}
SITE = os.path.join(resource_dir(), "site")
if not os.path.isdir(SITE):
    SITE = program_dir()
SITE_ALLOW = ("index.html", "manifest.webmanifest", "favicon.ico", "version.json", "css/", "js/", "vendor/", "icons/",
              "assets/", "share/")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
for ext, t in ((".js", "application/javascript"), (".css", "text/css"), (".webmanifest", "application/manifest+json"),
               (".svg", "image/svg+xml"), (".mp3", "audio/mpeg")):
    mimetypes.add_type(t, ext)


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def _sess(h, q):
    sid = h.headers.get("X-Session") or q.get("s", "")
    a = SESSIONS.get(sid)
    if not a or not a.user:
        raise ApiError("請先登入", 401)
    return a


def _need_ready():
    if not STATE["ready"]:
        raise ApiError(STATE["error"] or "資料庫啟動中，請稍候…", 503)


def _user_info(a):
    return dict(uid=a.uid, name=a.user["name"], role=a.user["role"], dept=a.user["dept"], is_admin=bool(a.user["is_admin"]),
                perms={f[0]: a.level(f[0]) for f in FUNCS})


def _new_session(a):
    sid = secrets.token_urlsafe(18)
    SESSIONS[sid] = a
    st = STATE["st"]
    if st:
        st.last_user = a.uid
        st.save()
    return sid


def _dt(rows, *keys):
    for r in rows:
        for k in keys:
            v = r.get(k)
            if isinstance(v, (datetime.datetime, datetime.date)):
                r[k] = v.strftime("%Y-%m-%d %H:%M:%S")
    return rows


# ==================================================================== 登入與帳號
def api_state(h, q, body):
    a = SESSIONS.get(h.headers.get("X-Session") or "")
    out = dict(ready=STATE["ready"], error=STATE["error"], app=APP_NAME, version=APP_VERSION, credit=CREDIT,
               native=bool(STATE["native"]), funcs=[dict(id=f[0], name=f[1], desc=f[2]) for f in FUNCS],
               roles=ROLES, last_user=STATE["st"].last_user if STATE["st"] else "",
               account_perms={k: v[0] for k, v in ACCOUNT_PERMS.items()},
               scenarios={k: dict(name=v["name"], icon=v["icon"], desc=v["desc"], count=v["count"], prefix=v["prefix"],
                                  hours=v["hours"]) for k, v in SCENARIOS.items()},
               helper_url=ctx.HELPER_URL, helper_ios=ctx.HELPER_IOS)
    if STATE["ready"]:
        b = Base(STATE["db"])
        out["has_users"] = b.has_users()
        out["company"] = dict(name=b.company().get("name", ""))
        out["remember_user"] = _remember_read()[0]
    if a and a.user:
        out["user"] = _user_info(a)
    return out


def _remember_file():
    return os.path.join(data_dir(), "remember.json")


def _remember_read():
    try:
        with open(_remember_file(), encoding="utf-8") as f:
            o = json.load(f)
        return o.get("uid", ""), o.get("token", "")
    except Exception:
        return "", ""


def api_setup(h, q, body):
    _need_ready()
    Base(STATE["db"]).create_first_admin(body.get("uid"), body.get("name"), body.get("pw"))
    return api_login(h, q, body)


def api_login(h, q, body):
    _need_ready()
    a = Base(STATE["db"])
    a.login(body.get("uid"), body.get("pw"))
    if body.get("remember"):
        with open(_remember_file(), "w", encoding="utf-8") as f:
            json.dump(dict(uid=a.uid, token=a.remember_token()), f)
    return dict(session=_new_session(a), user=_user_info(a))


def api_login_auto(h, q, body):
    _need_ready()
    uid, tok = _remember_read()
    if not uid:
        raise BizError("沒有記住的帳號")
    a = Base(STATE["db"])
    try:
        a.login_token(uid, tok)
    except BizError:
        try:
            os.remove(_remember_file())
        except OSError:
            pass
        raise
    return dict(session=_new_session(a), user=_user_info(a))


def api_logout(h, q, body):
    a = SESSIONS.pop(h.headers.get("X-Session") or "", None)
    if a:
        if body.get("forget"):
            a.forget_token()
            try:
                os.remove(_remember_file())
            except OSError:
                pass
        a.logout()
    return {}


def api_password(h, q, body):
    _sess(h, q).change_password(body.get("old"), body.get("new"))
    return {}


def api_users(h, q, body):
    a = _sess(h, q)
    a.need("SYS", 1)
    return _dt(a.users(), "last_login")


def api_user_save(h, q, body):
    _sess(h, q).save_user(body.get("uid"), body.get("name"), body.get("role", ""), body.get("is_admin"),
                          body.get("active", 1), body.get("perms") or {}, pw=body.get("pw") or None,
                          is_new=body.get("is_new"), dept=body.get("dept", ""))
    return {}


def api_user_delete(h, q, body):
    _sess(h, q).delete_user(body.get("uid"))
    return {}


def api_audit(h, q, body):
    a = _sess(h, q)
    a.need("SYS", 1)
    return _dt(a.audit(400), "at")


def api_company(h, q, body):
    """公司與伺服器設定。改了連接埠、分享區時，執行中的伺服器自動重新啟動。"""
    from . import ftpserver, webshare
    a = _sess(h, q)
    if body:
        before = a.options()
        o = body.get("options") or {}
        if "share_root" in o and o["share_root"]:
            os.makedirs(o["share_root"], exist_ok=True)
        for k in ("ftp_port", "web_port", "passive_from", "passive_to", "max_cons", "max_cons_per_ip", "disk_warn_pct",
                  "disk_emergency_pct", "min_free_mb", "max_upload_mb"):
            if k in o:
                o[k] = int(o[k] or 0)
        for k in ("readonly_dirs", "private_dirs"):
            if k in o and isinstance(o[k], str):
                o[k] = [x.strip() for x in o[k].replace("，", ",").split(",") if x.strip()]
        a.save_company(body.get("name"), body.get("out_dir"), o)
        ctx.invalidate()
        after = a.options()
        restart = [k for k in ("ftp_port", "passive_from", "passive_to", "share_root", "web_port", "banner")
                   if before.get(k) != after.get(k)]
        if restart:
            if ftpserver.running():
                ftpserver.stop()
                ftpserver.start()
            if webshare.running() and ("web_port" in restart or "share_root" in restart):
                webshare.stop()
                time.sleep(0.5)
                webshare.start()
    c = a.company()
    return dict(name=c.get("name", ""), out_dir=c.get("out_dir", ""), default_out=a.out_dir(), options=a.options(),
                share_root=a.share_root())


def api_pref(h, q, body):
    return _sess(h, q).pref(body or None)


# ==================================================================== 伺服器與觀測
def api_dashboard(h, q, body):
    from . import ftpserver, importer, space
    a = _sess(h, q)
    st = ftpserver.status()
    st["today"] = a.traffic_today()
    st["accounts"] = int(STATE["db"].value("SELECT COUNT(*) FROM zf_account WHERE active=1") or 0)
    st["pending_threats"] = int(STATE["db"].value("SELECT COUNT(*) FROM zf_scan_log WHERE decision='pending'") or 0)
    st["imports"] = _dt(STATE["db"].rows("SELECT id, mark, name, status, total, done_n, bad_n, run_at, message FROM zf_import "
                                         "WHERE status NOT IN ('done','cancelled') ORDER BY id DESC LIMIT 6"), "run_at")
    st["space"] = {k: v for k, v in space.status().items() if k != "hist"}
    st["import_running"] = importer.STATE["running"]
    st["sim"] = bool(STATE.get("sim") and STATE["sim"].is_alive())
    from . import peers
    st["server_name"] = peers.my_name()
    st["others"] = len([x for x in peers.seen() if x["online"]])
    st["paired"] = len(peers.peers())
    st["moved"] = peers.moved_info()
    return st


def api_srv_start(h, q, body):
    from . import ftpserver, webshare
    a = _sess(h, q)
    a.need("SRV", 2)
    errs = []
    o = a.options()
    if body.get("ftp", o.get("ftp_enabled", True)):
        try:
            ftpserver.start()
        except BizError as e:
            errs.append(str(e))
    if body.get("web", o.get("web_enabled", True)):
        try:
            webshare.start()
        except BizError as e:
            errs.append(str(e))
    a.log("server_start")
    r = ftpserver.status()
    r["errors"] = errs
    return r


def api_srv_stop(h, q, body):
    from . import ftpserver, webshare
    a = _sess(h, q)
    a.need("SRV", 2)
    ftpserver.stop()
    webshare.stop()
    a.log("server_stop")
    return ftpserver.status()


def api_monitor(h, q, body):
    """觀測視窗：連線、速度、事件、最近傳輸。since_event／since_xfer 只拿新的。"""
    from . import ftpserver, uploads, webshare
    a = _sess(h, q)
    a.need("SRV", 1)
    conns = ftpserver.connections() + webshare.sessions()
    ev = _dt(a.events(80, int(q.get("since_event") or 0)), "at")
    xf = _dt(a.transfers(80, since_id=int(q.get("since_xfer") or 0)), "at")
    st = ftpserver.status()
    return dict(status=st, conns=conns, speed=ftpserver.SPEED["hist"][-120:], events=ev, transfers=xf,
                totals=dict(up=ftpserver.SPEED["up_total"], down=ftpserver.SPEED["down_total"]),
                scanning=uploads.pending(), scan_note=uploads.STATE["last"], today=a.traffic_today())


def api_kick(h, q, body):
    from . import ftpserver, webshare
    a = _sess(h, q)
    a.need("SRV", 2)
    cid = str(body.get("id"))
    ok = webshare.kick(cid) if cid.startswith("web-") else ftpserver.kick(cid)
    a.log("kick", cid)
    return dict(ok=ok)


def api_transfers(h, q, body):
    a = _sess(h, q)
    a.need("SRV", 1)
    return _dt(a.transfers(int(q.get("limit") or 500), q.get("account", ""), q.get("op", "")), "at")


def api_qr(h, q, body):
    """QR Code（SVG）：手機掃描就打開網頁分享或帶入 FTP 位址。"""
    import io

    import qrcode
    import qrcode.image.svg
    img = qrcode.make(q.get("text") or body.get("text") or "", image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


def api_firewall(h, q, body):
    """Windows 防火牆：讓同一個網域的電腦、手機連得進來（需要按一次系統管理員同意）。"""
    a = _sess(h, q)
    if os.name != "nt":
        return dict(supported=False)
    name = "資料助秘FTP伺服器"
    if body.get("add"):
        a.need("SRV", 2)
        o = a.options()
        ports = "%d,%d-%d,%d,%d" % (o["ftp_port"], o["passive_from"], o["passive_to"], o["web_port"], int(o.get("peer_port") or 8022))
        prof = "any" if body.get("public") else "private,domain"
        from .peers import DISCO_PORT
        cmd = ('netsh advfirewall firewall delete rule name="{n}" & netsh advfirewall firewall add rule name="{n}" '
               'dir=in action=allow protocol=TCP localport={p} profile={pr} & '
               'netsh advfirewall firewall delete rule name="{n}（找伺服器）" & netsh advfirewall firewall add rule name="{n}（找伺服器）" '
               'dir=in action=allow protocol=UDP localport={u} profile={pr}').format(n=name, p=ports, pr=prof, u=DISCO_PORT)
        ps = "Start-Process cmd -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '/c %s'" % cmd.replace("'", "''")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           creationflags=NO_WINDOW, timeout=180)
        a.log("firewall", ports, prof)
        if r.returncode != 0:
            raise BizError("沒有完成（可能按了「否」）：%s" % (r.stderr.strip()[:200] or "未授權"))
    r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", "name=" + name], capture_output=True,
                       creationflags=NO_WINDOW, timeout=30)
    out = (r.stdout or b"").decode("cp950", "replace")
    return dict(supported=True, exists=r.returncode == 0, detail=out[-600:])


# ==================================================================== FTP 帳號
def api_accounts(h, q, body):
    a = _sess(h, q)
    a.need("ACC", 1)
    rows = _dt(a.accounts(q.get("grp", "")), "expires_at", "last_login", "created_at")
    for r in rows:
        r["perm_name"] = ACCOUNT_PERMS.get(r["perm"], ("",))[0]
        if not a.can("ACC", 2):
            r["pw_hint"] = ""
    return dict(rows=rows, groups=a.account_groups(), perms={k: v[0] for k, v in ACCOUNT_PERMS.items()})


def api_account_save(h, q, body):
    a = _sess(h, q)
    return dict(uname=a.account_save(body, bool(body.get("is_new"))))


def api_account_batch(h, q, body):
    a = _sess(h, q)
    return a.account_batch(body.get("prefix"), body.get("count"), int(body.get("start") or 1), body.get("perm") or "upload",
                           body.get("home") or "", body.get("grp") or "", int(body.get("quota_mb") or 0),
                           (body.get("expires_at") or "").replace("T", " ") or None, name_fmt=body.get("name_fmt") or "")


def api_account_delete(h, q, body):
    return dict(n=_sess(h, q).account_delete(body.get("unames") or []))


def api_account_active(h, q, body):
    _sess(h, q).account_set_active(body.get("unames") or [], body.get("on"))
    return {}


def api_scenario(h, q, body):
    """一鍵情境：上課教學／遊覽車分享／營隊戶外活動 → 建立資料夾、唯讀與私人資料夾規則、帳號。"""
    a = _sess(h, q)
    a.need("ACC", 2)
    return apply_scenario(a, body.get("id"), int(body.get("count") or 0), body.get("grp") or "", body.get("leader_pw") or "")


def apply_scenario(a, sid, count=0, grp="", leader_pw="", demo=0):
    sc = SCENARIOS.get(sid)
    if not sc:
        raise BizError("沒有這個情境")
    root = a.share_root()
    o = a.options()
    ro, pv = list(o.get("readonly_dirs") or []), list(o.get("private_dirs") or [])
    for d in (sc["readonly"], sc["private"], sc["shared"]):
        if d:
            os.makedirs(os.path.join(root, d), exist_ok=True)
    if sc["readonly"] and sc["readonly"] not in ro:
        ro.append(sc["readonly"])
    if sc["private"] and sc["private"] not in pv:
        pv.append(sc["private"])
    a.set_options(dict(readonly_dirs=ro, private_dirs=pv))
    ctx.invalidate()
    grp = grp or sc["name"]
    exp = (datetime.datetime.now() + datetime.timedelta(hours=sc["hours"])).strftime("%Y-%m-%d %H:%M")
    leader_un, leader_name = sc["leader"]
    import secrets as _s
    lpw = leader_pw or "%06d" % _s.randbelow(1000000)
    made_leader = None
    if not a.db.value("SELECT 1 FROM zf_account WHERE uname=%s", (leader_un,)):
        a.account_save(dict(uname=leader_un, name=leader_name, pw=lpw, show_pw=True, perm="full", grp=grp, leader=1,
                            expires_at=exp, demo=demo), is_new=True)
        made_leader = dict(uname=leader_un, pw=lpw)
    fmt = {"class": "學生 {n} 號", "bus": "{n} 號座位", "camp": "第 {n} 小隊"}.get(sid, "")
    made = a.account_batch(sc["prefix"], count or sc["count"], 1, sc["perm"], "", grp, sc["quota"], exp, demo=demo, name_fmt=fmt)
    a.log("scenario", sid, "%s：%d 個帳號" % (sc["name"], len(made)))
    ctx.event("套用情境「%s」：建立 %d 個帳號（到期 %s）" % (sc["name"], len(made), exp), kind="account")
    return dict(name=sc["name"], leader=made_leader, accounts=made, expires_at=exp, readonly=sc["readonly"],
                private=sc["private"], shared=sc["shared"])


def api_helper_sites(h, q, body):
    """匯出給「小柯機器人FTP助手」匯入的站台檔（每個帳號一個站台；有顯示密碼的帳號一起帶入）。"""
    from . import ftpserver
    a = _sess(h, q)
    a.need("ACC", 2)
    host = body.get("host") or ftpserver.lan_addresses()[0]
    port = int(a.options().get("ftp_port") or 2121)
    rows = [r for r in a.accounts() if not body.get("unames") or r["uname"] in body["unames"]]
    sites = [dict(name="%s（%s）" % (r["name"] or r["uname"], host), group=r["grp"] or "資料助秘FTP伺服器", protocol="ftp",
                  host=host, port=port, user=r["uname"], password=r["pw_hint"] or "", remotePath="/",
                  note="由資料助秘FTP伺服器產生") for r in rows]
    path = os.path.join(a.out_dir(), "小柯FTP助手站台-%s.json" % datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sites, f, ensure_ascii=False, indent=2)
    if STATE["native"]:
        STATE["native"].reveal(path)
    return dict(path=path, n=len(sites))


# ==================================================================== 分享區檔案（管理者）
def _share_abs(rel):
    root = ctx.share_root()
    parts = [x for x in str(rel or "").replace("\\", "/").split("/") if x and x not in (".", "..")]
    p = os.path.abspath(os.path.join(root, *parts)) if parts else root
    if p != root and not os.path.normcase(p).startswith(os.path.normcase(root) + os.sep):
        raise BizError("路徑不在分享區內")
    return p


def api_files(h, q, body):
    a = _sess(h, q)
    a.need("FILE", 1)
    d = _share_abs(q.get("path", ""))
    if not os.path.isdir(d):
        raise BizError("找不到這個資料夾")
    o = a.options()
    ro = {x.lower() for x in o.get("readonly_dirs") or []}
    pv = {x.lower() for x in o.get("private_dirs") or []}
    items = []
    for n in os.listdir(d):
        if n.lower() in policy.HIDDEN or n.endswith(".zfpart"):
            continue
        p = os.path.join(d, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        isdir = os.path.isdir(p)
        tag = ""
        if d == ctx.share_root() and isdir:
            tag = "readonly" if n.lower() in ro else ("private" if n.lower() in pv else "")
        items.append(dict(name=n, dir=isdir, size=0 if isdir else st.st_size, tag=tag,
                          mtime=time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))))
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return dict(path=policy.rel(d), abs=d, items=items, root=ctx.share_root())


def api_file_op(h, q, body):
    a = _sess(h, q)
    a.need("FILE", 2)
    op = body.get("op")
    if op == "mkdir":
        p = os.path.join(_share_abs(body.get("path")), os.path.basename(body.get("name") or "").strip())
        os.makedirs(p, exist_ok=True)
    elif op == "delete":
        import shutil
        for r in body.get("paths") or []:
            p = _share_abs(r)
            if p == ctx.share_root():
                continue
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    elif op == "rename":
        p = _share_abs(body.get("path"))
        os.rename(p, os.path.join(os.path.dirname(p), os.path.basename(body.get("name") or "").strip()))
    elif op == "dir_rule":
        # 把分享區第一層資料夾設成 唯讀／私人／一般
        o = a.options()
        n = os.path.basename(body.get("path") or "")
        ro = [x for x in o.get("readonly_dirs") or [] if x.lower() != n.lower()]
        pv = [x for x in o.get("private_dirs") or [] if x.lower() != n.lower()]
        if body.get("rule") == "readonly":
            ro.append(n)
        elif body.get("rule") == "private":
            pv.append(n)
        a.save_company(options=dict(readonly_dirs=ro, private_dirs=pv))
        ctx.invalidate()
    elif op == "reveal":
        if STATE["native"]:
            STATE["native"].reveal(_share_abs(body.get("path")))
    else:
        raise BizError("不支援的動作")
    a.log("file_" + op, str(body.get("path") or body.get("paths") or "")[:80])
    return {}


# ==================================================================== 匯入排程
def api_imports(h, q, body):
    from . import importer
    a = _sess(h, q)
    a.need("IMP", 1)
    return _dt(importer.imports(), "run_at", "created_at", "started_at", "ended_at")


def api_import_get(h, q, body):
    from . import importer
    a = _sess(h, q)
    a.need("IMP", 1)
    r = importer.find(q.get("id") or body.get("id"))
    _dt([r], "run_at", "created_at", "started_at", "ended_at")
    r["sources"] = json.loads(r["sources"] or "[]")
    r["options"] = json.loads(r["options"] or "{}")
    r["items"] = _dt(importer.items(r["id"]), "at")
    return r


def api_import_preview(h, q, body):
    from . import importer
    _sess(h, q).need("IMP", 2)
    files = importer.expand(body.get("sources") or [], 20000)
    return dict(n=len(files), size=sum(f[2] for f in files), sample=[f[1] for f in files[:30]])


def api_import_create(h, q, body):
    from . import importer
    a = _sess(h, q)
    r = importer.create(a, body.get("sources"), body.get("target") or "", body.get("run_at") or None,
                        body.get("options") or {}, body.get("name") or "")
    if a.options().get("emergency"):                     # 空間不足：新的匯入直接送到接手的伺服器
        from . import peers
        t = peers.redirect_target()
        if t:
            peers.forward_import(r["id"], t["id"], auto=True)
            r["forward"] = t["name"]
    return r


def api_import_control(h, q, body):
    from . import importer
    a = _sess(h, q)
    r = importer.control(a, body.get("id") or body.get("mark"), body.get("action"))
    return dict(status=r["status"], message=r["message"])


def api_import_delete(h, q, body):
    from . import importer
    importer.delete(_sess(h, q), body.get("id"))
    return {}


# ==================================================================== 防毒
def api_scan_status(h, q, body):
    a = _sess(h, q)
    a.need("SCAN", 1)
    o = a.options()
    return dict(engines=S.status(), policy={k: o.get(k) for k in ("scan_uploads", "scan_before_import", "scan_after_import",
                                                                  "block_suspicious", "engines")},
                quarantine=S.quarantine_list()[:300], pending=int(STATE["db"].value(
                    "SELECT COUNT(*) FROM zf_scan_log WHERE decision='pending'") or 0))


def api_scan_policy(h, q, body):
    o = _sess(h, q).save_scan_policy(body or {})
    ctx.invalidate()
    return o


def api_scan_logs(h, q, body):
    a = _sess(h, q)
    a.need("SCAN", 1)
    return _dt(a.scan_logs(300, q.get("status", ""), q.get("decision", "")), "at")


def api_scan_decide(h, q, body):
    from . import uploads
    a = _sess(h, q)
    a.need("SCAN", 2)
    out = []
    for i in body.get("ids") or [body.get("id")]:
        out.append(uploads.decide(i, body.get("action"), a.uid))
    return out


def api_scan_manual(h, q, body):
    a = _sess(h, q)
    a.need("SCAN", 1)
    paths = body.get("paths") or []
    if body.get("share"):
        paths = [_share_abs(p) for p in paths] or [ctx.share_root()]
    o = a.options()
    res = S.scan(paths, engines=tuple(o.get("engines") or ("defender", "kicom", "builtin")), phase="manual")
    a.scan_log("manual", "；".join(paths)[:600], res)
    return res


def api_kicom_update(h, q, body):
    a = _sess(h, q)
    a.need("SCAN", 2)
    try:
        r = S.kicom_update()
    except Exception as e:
        raise BizError(str(e))
    a.log("kicom_update", "", str(r))
    return r


def api_quarantine_act(h, q, body):
    a = _sess(h, q)
    a.need("SCAN", 2)
    qd = S.quarantine_dir()
    n = 0
    for fid in body.get("ids") or []:
        p = os.path.join(qd, os.path.basename(fid))
        if not os.path.isfile(p):
            continue
        if body.get("action") == "restore":
            S.restore(p)
        else:
            os.remove(p)
        n += 1
        STATE["db"].exec("UPDATE zf_scan_log SET decision=%s WHERE hold=%s",
                         ("kept" if body.get("action") == "restore" else "deleted", p))
    a.log("quarantine_" + str(body.get("action")), str(n))
    return dict(n=n)


# ==================================================================== 空間控管
def api_space(h, q, body):
    from . import space
    a = _sess(h, q)
    a.need("SPACE", 1)
    what = q.get("what") or body.get("what") or "status"
    if what == "status":
        return space.status()
    if what == "largest":
        return space.largest(int(q.get("n") or 100))
    if what == "oldest":
        return space.oldest(int(q.get("n") or 100), int(q.get("days") or 0))
    if what == "types":
        return space.by_type()
    if what == "folders":
        return space.by_folder()
    if what == "accounts":
        return space.by_account()
    raise BizError("不支援")


def api_space_act(h, q, body):
    from . import space
    a = _sess(h, q)
    a.need("SPACE", 2)
    act = body.get("action")
    try:
        if act == "emergency":
            space.set_emergency(bool(body.get("on")), body.get("reason") or "管理者 %s 手動啟動" % a.user["name"])
            ctx.event("緊急控管：%s（%s）" % ("啟動，暫停所有上傳" if body.get("on") else "解除，恢復上傳", a.user["name"]),
                      "warn" if body.get("on") else "info", "space")
            r = {}
        elif act == "delete":
            r = space.delete(body.get("paths"))
        elif act == "move":
            r = space.move_out(body.get("paths"), body.get("dest"))
        elif act == "clean_staging":
            r = space.clean_staging()
        elif act == "settings":
            keys = ("disk_warn_pct", "disk_emergency_pct", "min_free_mb", "auto_emergency", "max_upload_mb")
            a.set_options({k: body[k] for k in keys if k in body})
            ctx.invalidate()
            r = {}
        else:
            raise BizError("不支援的動作")
    except RuntimeError as e:
        raise BizError(str(e))
    a.log("space_" + act, "", json.dumps(r, ensure_ascii=False)[:300])
    space.check()
    return r


# ==================================================================== 右鍵選單、MCP
def api_shell_status(h, q, body):
    from . import shell
    _sess(h, q)
    return dict(installed=shell.installed(), supported=os.name == "nt", helper=shell.helper_exe(), platform=sys.platform)


def api_shell_install(h, q, body):
    from . import shell
    a = _sess(h, q)
    a.need("SYS", 1)
    try:
        shell.install() if body.get("on", True) else shell.uninstall()
    except Exception as e:
        raise BizError(str(e))
    a.log("shell_" + ("on" if body.get("on", True) else "off"))
    return dict(installed=shell.installed(), helper=shell.helper_exe())


def api_shell_cmd(h, q, body):
    """另一個程式實例（右鍵選單叫的）把動作交給已開著的視窗。"""
    STATE["shell"].append(dict(action=body.get("action"), paths=body.get("paths") or [], t=time.time()))
    if STATE["native"]:
        try:
            STATE["native"].bring_front()
        except Exception:
            pass
    return {}


def api_shell_poll(h, q, body):
    now = time.time()
    pend = STATE["shell"]
    if not pend or now - max(x["t"] for x in pend) < 1.5:
        return []
    STATE["shell"] = []
    groups = {}
    for x in pend:
        g = groups.setdefault(x["action"], [])
        for p in x["paths"]:
            if p not in g:
                g.append(p)
    return [dict(action=k, paths=v) for k, v in groups.items()]


def api_helper_launch(h, q, body):
    """打開「小柯機器人FTP助手」（沒裝就開下載頁）。"""
    from . import shell
    _sess(h, q)
    if shell.open_helper():
        return dict(launched=True)
    if STATE["native"]:
        STATE["native"].open_url(ctx.HELPER_URL)
    return dict(launched=False, url=ctx.HELPER_URL)


def api_mcp_info(h, q, body):
    _sess(h, q)
    import sys
    if getattr(sys, "frozen", False):
        cmd, args = os.path.join(program_dir(), "ZMSFtpMCP.exe" if os.name == "nt" else "ZMSFtpMCP"), []
    else:
        cmd, args = sys.executable, [os.path.join(program_dir(), "mcp_main.py")]
    cfg = {"mcpServers": {"zms-ftp": {"command": cmd, "args": args}}}
    from .mcp_server import TOOLS
    return dict(config=json.dumps(cfg, ensure_ascii=False, indent=2), command=cmd,
                tools=[dict(name=t[0], desc=t[1]) for t in TOOLS],
                claude_cmd="claude mcp add zms-ftp -- \"%s\"%s" % (cmd, "".join(' "%s"' % x for x in args)))


# ==================================================================== 電腦功能
def api_native(h, q, body):
    what = body.get("what")
    if what not in ("open_url", "fullscreen"):
        _sess(h, q)
    nat = STATE["native"]
    if not nat:
        raise BizError("這個功能只有電腦版才有")
    if what == "pick_file":
        return nat.pick_files(body.get("kind") or "any", bool(body.get("multiple", True)))
    if what == "pick_folder":
        return nat.pick_folder(body.get("start") or "")
    if what == "save_dialog":
        return nat.save_dialog(body.get("name") or "", body.get("start") or "")
    if what == "reveal":
        return nat.reveal(body.get("path") or "")
    if what == "open_path":
        p = body.get("path") or ""
        if os.path.isdir(p) and os.name == "nt":
            os.startfile(p)
            return True
        return nat.reveal(p)
    if what == "open_url":
        return nat.open_url(body.get("url") or "")
    if what == "fullscreen":
        return nat.set_fullscreen(bool(body.get("on")))
    if what == "mini_monitor":
        return nat.mini_monitor(body.get("peer") or "", body.get("name") or "")
    raise BizError("沒有這個功能")


def api_save_file(h, q, body):
    a = _sess(h, q)
    name = os.path.basename(body.get("name") or "file.txt")
    path = os.path.join(a.out_dir(), name)
    if body.get("b64"):
        import base64
        with open(path, "wb") as f:
            f.write(base64.b64decode(body["b64"]))
    else:
        with open(path, "w", encoding="utf-8-sig" if name.endswith(".csv") else "utf-8") as f:
            f.write(body.get("text") or "")
    if STATE["native"]:
        STATE["native"].reveal(path)
    return dict(path=path)


def api_update_check(h, q, body):
    import urllib.error
    try:
        info = maintenance.check_update()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return dict(latest=True, info=None, current=APP_VERSION, note="目前還沒有發佈到網路上的新版本，您使用的就是最新版。")
        raise ApiError("無法連到更新伺服器：%s" % e)
    except Exception as e:
        raise ApiError("無法連到更新伺服器：%s" % e)
    return dict(latest=info is None, info=info, current=APP_VERSION)


def api_update_install(h, q, body):
    a = _sess(h, q)
    a.need("SYS")
    info = maintenance.check_update()
    if not info or not info.get("name"):
        raise ApiError("找不到可以自動安裝的新版本，請到發佈頁下載")
    path = maintenance.download(info["url"])
    stop_all()
    maintenance.launch_installer(path)
    threading.Timer(1.5, lambda: STATE.get("quit") and STATE["quit"]()).start()
    return dict(ok=True)


def api_backup(h, q, body):
    a = _sess(h, q)
    a.need("SYS")
    folder = body.get("folder") or a.out_dir()
    path = os.path.join(folder, "FTP伺服器備份-%s.sql.gz" % datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    maintenance.backup(STATE["st"], path)
    a.log("backup", "", path)
    if STATE["native"]:
        STATE["native"].reveal(path)
    return dict(paths=[path])


def api_restore(h, q, body):
    a = _sess(h, q)
    a.need("SYS")
    p = body.get("path") or ""
    if not os.path.isfile(p):
        raise BizError("找不到備份檔")
    maintenance.restore(STATE["st"], p)
    a.log("restore", STATE["st"].database, p)
    return dict(target="FTP伺服器資料庫")


def api_shortcut(h, q, body):
    try:
        maintenance.create_desktop_shortcut()
    except RuntimeError as e:
        raise BizError(str(e))
    return {}


# ==================================================================== 虛擬範例
def api_demo_make(h, q, body):
    from . import demo
    a = _sess(h, q)
    a.need("SYS")
    return demo.make(a)


def api_demo_clear(h, q, body):
    from . import demo
    a = _sess(h, q)
    a.need("SYS")
    return demo.clear(a)


def api_demo_simulate(h, q, body):
    """模擬連線：虛擬學生／乘客用 FTP 與網頁分享上傳下載，觀測視窗就看得到動態。"""
    from . import demo
    a = _sess(h, q)
    a.need("SRV", 2)
    if body.get("stop"):
        demo.SIM["stop"] = True
        return dict(running=False)
    t = demo.simulate(int(body.get("minutes") or 2), bool(body.get("virus")))
    STATE["sim"] = t
    return dict(running=True)


# ==================================================================== MCP 呼叫（mcp_server.py → 這裡）
def mcp_call(tool, args):
    from . import mcp_tools
    return mcp_tools.call(tool, args or {}, STATE)


# ================================================================ 同網域多台伺服器
def api_cluster(h, q, body):
    """多台伺服器總表：各台狀態、瓶頸、建議、我的配對碼、搬移工作。"""
    from . import peers
    a = _sess(h, q)
    a.need("SRV", 1)
    d = peers.overview()
    if not a.can("SRV", 2):
        d["code"] = dict(code="??????", mode=d["code"]["mode"], left=0)
    return d


def api_peer_code(h, q, body):
    from . import peers
    a = _sess(h, q)
    a.need("SRV", 2)
    if body.get("mode") in ("random", "fixed"):
        fx = str(body.get("fixed") or "").strip()
        if body["mode"] == "fixed" and not (len(fx) == 6 and fx.isdigit()):
            raise BizError("固定六碼要是 6 位數字")
        a.set_options(dict(pair_mode=body["mode"], pair_fixed=fx if body["mode"] == "fixed" else ""))
        ctx.invalidate()
        a.log("peer_code", body["mode"])
    return peers.pair_code(refresh=bool(body.get("refresh")))


def api_peer_settings(h, q, body):
    a = _sess(h, q)
    a.need("SRV", 2)
    patch = {}
    if "server_name" in body:
        patch["server_name"] = str(body["server_name"] or "").strip()[:40]
    if "redirect_auto" in body:
        patch["redirect_auto"] = bool(body["redirect_auto"])
    if "redirect_to" in body:
        patch["redirect_to"] = str(body["redirect_to"] or "")
    a.set_options(patch)
    ctx.invalidate()
    a.log("peer_settings", "", json.dumps(patch, ensure_ascii=False))
    return {}


def api_peer_pair(h, q, body):
    from . import peers
    a = _sess(h, q)
    a.need("SRV", 2)
    r = peers.pair(body.get("code"), pid=body.get("id") or "", ip=(body.get("ip") or "").strip(), port=body.get("port") or 0)
    a.log("peer_pair", r["name"])
    return r


def api_peer_unpair(h, q, body):
    from . import peers
    a = _sess(h, q)
    a.need("SRV", 2)
    peers.unpair(body.get("id"))
    a.log("peer_unpair", body.get("id"))
    return {}


def api_peer_monitor(h, q, body):
    """看別台的觀測視窗（經過這台轉送，要先配對）。"""
    from . import peers
    a = _sess(h, q)
    a.need("SRV", 1)
    pid = q.get("id") or body.get("id")
    d = peers.call(pid, "GET", "/peer/monitor?since_event=%s&since_xfer=%s" % (int(q.get("since_event") or 0), int(q.get("since_xfer") or 0)))
    d["peer"] = dict(id=pid, name=(d.get("info") or {}).get("name"))
    return d


def api_peer_move(h, q, body):
    from . import peers
    a = _sess(h, q)
    a.need("FILE", 2)
    job = peers.start_move(body.get("id"), body.get("code"), body.get("paths") or [], body.get("mode") or "move",
                           body.get("dest") or "", a.user["uid"])
    a.log("peer_move", job["peer_name"], "%s %d 個檔案" % (job["mode"], job["total"]))
    return dict(id=job["id"], total=job["total"], peer_name=job["peer_name"])


def api_peer_jobs(h, q, body):
    from . import peers
    a = _sess(h, q)
    a.need("SRV", 1)
    if body.get("cancel") and body["cancel"] in peers.JOBS:
        peers.JOBS[body["cancel"]]["status"] = "cancel"
    return list(peers.JOBS.values())[-10:][::-1]


def api_import_forward(h, q, body):
    from . import peers
    a = _sess(h, q)
    a.need("IMP", 2)
    r = peers.forward_import(body.get("import"), body.get("id"), who=a.user["name"])
    a.log("import_forward", r["mark"], r["to"])
    return r


ROUTES = {n[4:]: f for n, f in globals().items() if n.startswith("api_") and callable(f)}
GET_OK = {"state", "users", "audit", "company", "pref", "dashboard", "monitor", "transfers", "qr", "accounts", "files",
          "imports", "import_get", "scan_status", "scan_logs", "space", "shell_status", "shell_poll", "update_check",
          "mcp_info", "firewall", "cluster", "peer_monitor", "peer_jobs"}
RAW = {"qr"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ZMSFtp"

    def log_message(self, *a):
        pass

    def _q(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def _send(self, code, data, ctype="application/json; charset=utf-8"):
        if not isinstance(data, (bytes, bytearray)):
            data = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _key_ok(self, q):
        return (self.headers.get("X-Key") or q.get("k")) == KEY

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path, q = self._q()
        if path.startswith("/api/"):
            return self._api(path[5:], q, None)
        return self._static(path)

    def do_POST(self):
        path, q = self._q()
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if path == "/mcp/call":
            return self._mcp(raw)
        if not path.startswith("/api/"):
            return self._send(404, {"error": "not found"})
        return self._api(path[5:], q, raw, post=True)

    def _mcp(self, raw):
        if self.headers.get("X-MCP-Token") != MCP_TOKEN:
            return self._send(403, {"ok": False, "error": "MCP 權杖不正確（請重新開啟程式）"})
        try:
            if not STATE["ready"]:
                raise BizError(STATE["error"] or "資料庫啟動中，請稍候再試")
            body = json.loads(raw.decode("utf-8")) if raw else {}
            return self._send(200, {"ok": True, "data": mcp_call(body.get("tool"), body.get("args"))})
        except (BizError, RuntimeError, PermissionError, OSError) as e:
            return self._send(200, {"ok": False, "error": str(e)})
        except Exception as e:
            traceback.print_exc()
            return self._send(200, {"ok": False, "error": "程式錯誤：%s" % e})
        finally:
            if STATE["db"]:
                STATE["db"].close()

    def _api(self, name, q, raw, post=False):
        if not self._key_ok(q):
            return self._send(403, {"ok": False, "error": "金鑰不正確"})
        f = ROUTES.get(name)
        if not f or (not post and name not in GET_OK):
            return self._send(404, {"ok": False, "error": "沒有這個功能：" + name})
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
            res = f(self, q, body)
            if STATE["db"]:
                STATE["db"].close()
            if name in RAW:
                return self._send(200, res.encode("utf-8"), "image/svg+xml; charset=utf-8")
            return self._send(200, {"ok": True, "data": res})
        except ApiError as e:
            return self._send(e.code, {"ok": False, "error": str(e)})
        except (BizError, RuntimeError, PermissionError, OSError) as e:
            return self._send(400, {"ok": False, "error": str(e)})
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"ok": False, "error": "程式錯誤：%s" % e})

    def _static(self, path):
        rel = urllib.parse.unquote(path).lstrip("/") or "index.html"
        if not (rel in SITE_ALLOW or any(rel.startswith(p) for p in SITE_ALLOW if p.endswith("/"))):
            return self._send(404, b"not found", "text/plain")
        fp = os.path.normpath(os.path.join(SITE, rel))
        if not fp.startswith(os.path.normpath(SITE)) or not os.path.isfile(fp):
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        with open(fp, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


DESKTOP_PORT = 47931     # 固定連接埠：網址不變，視窗內的設定（教學看過等）才會保留


def serve(port=0):
    if port is None:
        try:
            srv = Server(("127.0.0.1", DESKTOP_PORT), Handler)
        except OSError:
            srv = Server(("127.0.0.1", 0), Handler)
    else:
        srv = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with open(os.path.join(data_dir(), "mcp.json"), "w", encoding="utf-8") as f:
        json.dump(dict(port=srv.server_address[1], key=KEY, token=MCP_TOKEN, pid=os.getpid()), f)
    return srv


def start_database(st=None):
    """啟動內建資料庫並建表，啟動匯入排程、空間監控；設定為自動啟動時順便開伺服器。"""
    from .database import DB
    from .dbserver import LocalDatabaseServer
    from .settings import Settings
    try:
        S._kicom_env()
        st = st or Settings.load()
        STATE["st"] = st
        if st.mode == "embedded":
            srv = LocalDatabaseServer(st)
            STATE["dbserver"] = srv
            srv.start()
            st.save()
        db = DB(st)
        db.prepare()
        db.close()
        ctx.DB["db"] = db
        STATE["db"], STATE["ready"] = db, True
        from . import importer, space, uploads
        uploads.start()
        importer.start()
        space.start()
        if not os.environ.get("ZF_NO_PEERS"):
            from . import peers
            peers.start()
        ctx.event("資料助秘FTP伺服器 %s 已開啟，分享區：%s" % (APP_VERSION, ctx.share_root()))
        if ctx.options().get("autostart_server"):
            from . import ftpserver, webshare
            for f in (ftpserver.start, webshare.start):
                try:
                    f()
                except Exception as e:
                    ctx.event(str(e), "error")
    except Exception as e:
        traceback.print_exc()
        STATE["error"] = "資料庫啟動失敗：%s" % e


def stop_all():
    try:
        from . import demo, ftpserver, importer, peers, space, uploads, webshare
        demo.SIM["stop"] = True
        peers.stop()
        ftpserver.stop()
        webshare.stop()
        importer.stop()
        space.stop()
        uploads.stop()
    except Exception:
        traceback.print_exc()


def stop_database():
    stop_all()
    srv = STATE.get("dbserver")
    if srv:
        srv.stop()
    try:
        os.remove(os.path.join(data_dir(), "mcp.json"))
    except OSError:
        pass
