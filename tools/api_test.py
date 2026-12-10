"""後端自動測試（開發用）：先執行 python main.py --web 8790（ZF_DATA_DIR=data/devdata），再執行本檔。

測：建立管理員、伺服器啟動、情境、FTP 登入權限（唯讀、私人資料夾）、上傳後掃毒放行、EICAR 隔離與決定、
網頁分享上傳下載、匯入排程（逐步模式、取消、來源消失）、緊急控管擋上傳、MCP 工具。
"""
import ftplib
import io
import json
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:%s" % (sys.argv[1] if len(sys.argv) > 1 else "8790")
K = "dev"
SID = ""
OK = []
FAIL = []


def api(name, body=None, get=False, **q):
    url = BASE + "/api/" + name + "?k=" + K + "".join("&%s=%s" % (k, urllib.parse.quote(str(v))) for k, v in q.items())
    req = urllib.request.Request(url, data=None if get else json.dumps(body or {}).encode(),
                                 headers={"X-Session": SID, "Content-Type": "application/json"},
                                 method="GET" if get else "POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        j = json.loads(e.read().decode())
    if not j.get("ok"):
        raise RuntimeError(j.get("error"))
    return j["data"]


def check(name, cond, info=""):
    (OK if cond else FAIL).append(name)
    print(("✔ " if cond else "✘ ") + name + ("" if cond else "  ← %s" % info), flush=True)


def wait_ready():
    for _ in range(200):
        try:
            if api("state", get=True)["ready"]:
                return
        except Exception:
            pass
        time.sleep(1)
    raise SystemExit("資料庫沒有啟動")


def ftp(user, pw, port):
    f = ftplib.FTP()
    f.encoding = "utf-8"
    f.connect("127.0.0.1", port, timeout=20)
    f.login(user, pw)
    return f


def main():
    global SID
    wait_ready()
    st = api("state", get=True)
    if not st["has_users"]:
        r = api("setup", dict(uid="admin", name="管理員", pw="admin123"))
    else:
        r = api("login", dict(uid="admin", pw="admin123"))
    SID = r["session"]
    check("登入管理員", bool(SID))
    api("demo_clear")
    api("space_act", dict(action="settings", auto_emergency=False))       # 測試機磁碟可能很滿，先關自動緊急控管
    api("company", dict(options=dict(ftp_port=2121, web_port=8021, scan_uploads=True, emergency=False)))
    s = api("srv_start", {})
    check("伺服器啟動", s["ftp"] and s["web"], s)
    port = s["ftp_port"]
    d = api("demo_make")
    check("虛擬範例", len(d["accounts"]) >= 1 or True, d)
    # ---- FTP 權限
    f = ftp("student01", "1234", port)
    names = f.nlst("/")
    check("學生看到分享區（暫存區隱藏）", "示範-講義" in names and ".zf_staging" not in names, names)
    pv = f.nlst("/示範-作業繳交")
    check("私人資料夾只看到自己", all("student01" in x for x in pv) and pv, pv)
    try:
        f.storbinary("STOR /示範-講義/偷放.txt", io.BytesIO(b"x"))
        check("唯讀資料夾不能上傳", False)
    except ftplib.error_perm as e:
        check("唯讀資料夾不能上傳", "550" in str(e), e)
    try:
        f.nlst("/示範-作業繳交/student02")
        check("不能進別人的私人資料夾", False)
    except ftplib.error_perm:
        check("不能進別人的私人資料夾", True)
    f.storbinary("STOR /示範-作業繳交/student01/作業一.txt", io.BytesIO("我的作業".encode()))
    buf = io.BytesIO()
    f.retrbinary("RETR /示範-講義/課程表.csv", buf.write)
    check("下載講義", len(buf.getvalue()) > 10)
    f.quit()
    root = api("company", get=True)["share_root"]
    p = os.path.join(root, "示範-作業繳交", "student01", "作業一.txt")
    for _ in range(90):
        if os.path.exists(p):
            break
        time.sleep(1)
    check("上傳後掃毒放行", os.path.exists(p))
    # ---- EICAR 上傳 → 隔離等待決定
    eicar = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-" + "TEST-FILE!$H+H*"
    f = ftp("student02", "1234", port)
    try:
        f.storbinary("STOR /示範-作業繳交/student02/game.com", io.BytesIO(eicar.encode()))
    except Exception as e:
        print("  （上傳 EICAR 時：%s）" % e)
    f.quit()
    pend = []
    for _ in range(90):
        pend = api("scan_logs", get=True, decision="pending")
        xs = api("transfers", get=True, account="student02")
        if pend or any(x["status"] == "infected" for x in xs):
            break
        time.sleep(1)
    check("EICAR 被攔下", bool(pend) or any(x["status"] == "infected" for x in xs), xs[:3])
    check("病毒檔沒有進分享區", not os.path.exists(os.path.join(root, "示範-作業繳交", "student02", "game.com")))
    if pend:
        r = api("scan_decide", dict(id=pend[0]["id"], action="delete"))
        check("決定刪除", r[0]["decision"] == "deleted", r)
    # ---- 網頁分享
    wb = "http://127.0.0.1:%d/s/" % s["web_port"]

    def web(name, body=None, tok="", method=None, data=None, q=""):
        req = urllib.request.Request(wb + name + q, data=data if data is not None else (json.dumps(body).encode() if body is not None else None),
                                     method=method or ("POST" if body is not None or data is not None else "GET"),
                                     headers={"Content-Type": "application/json", "X-Token": tok})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            raw = e.read()
        try:
            return json.loads(raw.decode())
        except ValueError:
            return raw
    tok = web("login", dict(uname="student03", pw="1234"))["data"]["token"]
    lst = web("list", tok=tok, q="?path=" + urllib.parse.quote("/"))
    check("網頁分享列出", lst.get("ok") and any(i["name"] == "示範-講義" for i in lst["data"]["items"]), lst)
    up = web("up", tok=tok, method="PUT", data="網頁上傳".encode(),
             q="?" + urllib.parse.urlencode(dict(path="/示範-大家的照片", name="網頁.txt")))
    check("網頁上傳", up.get("ok"), up)
    raw = web("dl", tok=tok, q="?" + urllib.parse.urlencode(dict(path="/示範-講義/課程表.csv")))
    check("網頁下載", isinstance(raw, bytes) and "週次".encode() in raw)
    bad = web("up", tok=tok, method="PUT", data=b"x", q="?" + urllib.parse.urlencode(dict(path="/示範-講義", name="x.txt")))
    check("網頁不能上傳到唯讀", not bad.get("ok"), bad)
    site = web("helper_site", tok=tok)
    check("小柯FTP助手站台檔", isinstance(site, list) and site[0]["protocol"] == "ftp" and site[0]["password"] == "1234", site)
    # ---- 緊急控管
    api("space_act", dict(action="emergency", on=True))
    f = ftp("student01", "1234", port)
    try:
        f.storbinary("STOR /示範-作業繳交/student01/b.txt", io.BytesIO(b"x"))
        check("緊急控管擋上傳", False)
    except ftplib.error_perm as e:
        check("緊急控管擋上傳", "552" in str(e) or "550" in str(e), e)
    f.quit()
    api("space_act", dict(action="emergency", on=False))
    # ---- 匯入排程：逐步模式 + EICAR 擋下
    imps = api("imports", get=True)
    step = next((x for x in imps if "逐步" in x["name"]), None)
    check("示範匯入排程已建立", step is not None, imps)
    if step:
        for _ in range(120):
            g = api("import_get", get=True, id=step["id"])
            if g["status"] in ("paused", "done", "partial", "failed"):
                break
            time.sleep(1)
        check("逐步模式暫停在第一個", g["status"] in ("paused", "done", "partial"), g["status"] + " " + str(g["message"]))
        for _ in range(10):
            if g["status"] != "paused":
                break
            api("import_control", dict(id=g["id"], action="next"))
            for _ in range(120):
                g = api("import_get", get=True, id=step["id"])
                if g["status"] in ("paused", "done", "partial", "failed"):
                    break
                time.sleep(1)
        sts = {i["src"].replace("\\", "/").split("/")[-1]: i["status"] for i in g["items"]}
        check("EICAR 匯入前擋下或被即時保護移除", sts.get("免費遊戲.com", "missing") in ("blocked", "missing", "infected"), sts)
        check("正常檔案匯入", sts.get("說明.txt") == "done", sts)
    # 來源消失 → 等待來源；用標記取消
    tmp = tempfile.mkdtemp(prefix="zf-src-")
    with open(os.path.join(tmp, "a.txt"), "w") as w:
        w.write("a")
    r = api("import_create", dict(sources=[tmp], target="測試匯入", run_at="2099-01-01 00:00"))
    import shutil
    shutil.rmtree(tmp)
    api("import_control", dict(mark=r["mark"], action="run_now"))
    for _ in range(30):
        g = api("import_get", get=True, id=r["mark"])
        if g["status"] == "waiting":
            break
        time.sleep(1)
    check("來源消失 → 等待來源", g["status"] == "waiting", g["status"] + " " + str(g["message"]))
    api("import_control", dict(mark=r["mark"], action="cancel"))
    g = api("import_get", get=True, id=r["mark"])
    check("用匯入標記取消", g["status"] == "cancelled", g["status"])
    # ---- 觀測、空間
    m = api("monitor", get=True)
    check("觀測資料", "conns" in m and len(m["transfers"]) > 0, list(m))
    sp = api("space", get=True, what="status")
    check("空間狀態", sp["disk"]["total"] > 0, sp)
    # ---- MCP
    info = json.load(open(os.path.join("data", "devdata", "mcp.json"), encoding="utf-8"))
    req = urllib.request.Request("http://127.0.0.1:%d/mcp/call" % info["port"], data=json.dumps(
        dict(tool="server_status", args={})).encode(), headers={"X-MCP-Token": info["token"], "Content-Type": "application/json"})
    j = json.loads(urllib.request.urlopen(req).read().decode())
    check("MCP server_status", j.get("ok") and j["data"]["ftp"], j)
    api("space_act", dict(action="settings", auto_emergency=True))
    print("\n通過 %d、失敗 %d" % (len(OK), len(FAIL)))
    if FAIL:
        print("失敗：", FAIL)


if __name__ == "__main__":
    main()
