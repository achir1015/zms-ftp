"""虛擬測試範例（學習與測試用，一鍵建立、一鍵清除）：

* 帳號：老師 teacher、學生 student01～05（密碼都是 1234），訪客關閉。
* 分享區資料夾：示範-講義（唯讀）、示範-作業繳交（私人）、示範-大家的照片，放一些範例檔。
* 匯入排程：兩批（一批乾淨的照片、一批夾帶防毒測試檔 EICAR，示範「匯入前擋下」）。
* 歷史紀錄：過去幾天的傳輸紀錄與事件，觀測視窗與統計一開始就有東西看。
* 模擬連線：虛擬學生用 FTP 與網頁分享上傳、下載，觀測視窗即時看到連線與速度；可以選擇夾帶測試病毒。
"""
import datetime
import ftplib
import io
import json
import os
import random
import shutil
import threading
import time
import urllib.parse
import urllib.request

from . import ctx, importer
from .settings import data_dir

DEMO_DIRS = {"示範-講義": "readonly", "示範-作業繳交": "private", "示範-大家的照片": ""}
PW = "1234"
SIM = {"stop": False, "thread": None, "log": []}
# EICAR 防毒測試碼（國際標準的「假病毒」，所有防毒軟體都會報、但完全無害）；分段放，免得原始碼本身被誤判
_E = ["X5O!P%@AP[4\\PZX54(P^)7CC)7}$", "EICAR-STANDARD-ANTIVIRUS-", "TEST-FILE!$H+H*"]


def eicar_bytes():
    return "".join(_E).encode("ascii")


def _img(text, color, w=640, h=420):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (w, h), color)
    d = ImageDraw.Draw(im)
    for i in range(0, w, 40):
        d.line([(i, 0), (i - 200, h)], fill=tuple(min(255, c + 25) for c in color), width=8)
    try:
        f = ImageFont.truetype(r"C:\Windows\Fonts\msjhbd.ttc", 44)
    except Exception:
        f = ImageFont.load_default()
    d.text((w / 2, h / 2), text, font=f, fill=(255, 255, 255), anchor="mm")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _source_dir():
    d = os.path.join(data_dir(), "demo-source")
    os.makedirs(d, exist_ok=True)
    return d


def make(a):
    root = a.share_root()
    o = a.options()
    ro, pv = list(o.get("readonly_dirs") or []), list(o.get("private_dirs") or [])
    for d, rule in DEMO_DIRS.items():
        os.makedirs(os.path.join(root, d), exist_ok=True)
        open(os.path.join(root, d, ".zfdemo"), "w").close()
        if rule == "readonly" and d not in ro:
            ro.append(d)
        if rule == "private" and d not in pv:
            pv.append(d)
    a.set_options(dict(readonly_dirs=ro, private_dirs=pv))
    ctx.invalidate()
    files = {
        "示範-講義/第一週-認識FTP.txt": "第一週：認識 FTP\r\n\r\n1. FTP 是在電腦之間傳檔案的方法。\r\n2. 連線需要：位址、連接埠、帳號、密碼。\r\n"
                                       "3. 用「小柯機器人FTP助手」或瀏覽器的網頁分享都可以連線。\r\n".encode("utf-8"),
        "示範-講義/課程表.csv": "\ufeff週次,主題,作業\r\n1,認識 FTP,上傳自我介紹\r\n2,檔案整理,上傳照片三張\r\n3,資訊安全,病毒防護心得\r\n".encode("utf-8"),
        "示範-講義/校園地圖.jpg": _img("校園地圖（示範）", (40, 110, 170)),
        "示範-大家的照片/第一天-出發.jpg": _img("第一天 出發！", (220, 120, 40)),
        "示範-大家的照片/第一天-午餐.jpg": _img("午餐時間", (60, 150, 80)),
    }
    for rel, data in files.items():
        p = os.path.join(root, *rel.split("/"))
        with open(p, "wb") as f:
            f.write(data)
    # 帳號（密碼都是 1234，方便練習）
    exp = (datetime.datetime.now() + datetime.timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
    accounts = [("teacher", "王老師（示範）", "full", 1)] + [("student%02d" % i, "學生 %d 號（示範）" % i, "upload", 0)
                                                          for i in range(1, 6)]
    made = []
    for un, name, perm, leader in accounts:
        if a.db.value("SELECT 1 FROM zf_account WHERE uname=%s", (un,)):
            continue
        a.account_save(dict(uname=un, name=name, pw=PW, show_pw=True, perm=perm, grp="示範班級", leader=leader,
                            quota_mb=0 if leader else 100, expires_at=exp, demo=1), is_new=True)
        made.append(un)
    # 匯入排程的來源（一批乾淨照片、一批夾帶測試病毒）
    src = _source_dir()
    clean = os.path.join(src, "畢業旅行照片")
    bad = os.path.join(src, "來路不明的檔案")
    os.makedirs(clean, exist_ok=True)
    os.makedirs(bad, exist_ok=True)
    for i, (t, c) in enumerate([("日月潭", (30, 120, 160)), ("阿里山", (40, 130, 70)), ("墾丁", (200, 140, 40)),
                                ("夜市", (150, 60, 120))]):
        with open(os.path.join(clean, "%02d-%s.jpg" % (i + 1, t)), "wb") as f:
            f.write(_img(t, c))
    with open(os.path.join(bad, "說明.txt"), "w", encoding="utf-8") as f:
        f.write("這個資料夾示範「匯入前掃毒」：裡面的 免費遊戲.com 是防毒測試檔（EICAR），完全無害，但會被當成病毒擋下。")
    try:
        with open(os.path.join(bad, "免費遊戲.com"), "wb") as f:
            f.write(eicar_bytes())
    except OSError:
        pass                     # Windows 即時保護可能馬上把它移走，這也是一種示範
    imps = []
    run1 = (datetime.datetime.now() + datetime.timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M")
    for name, s, t, run, step in (("示範：畢業旅行照片（兩分鐘後自動匯入）", clean, "示範-大家的照片", run1, False),
                                  ("示範：來路不明的檔案（逐步模式）", bad, "示範-講義", None, True)):
        try:
            r = importer.create(a, [s], t, run, dict(step=step), name, demo=1)
            imps.append(r["mark"])
        except Exception as e:
            imps.append("（失敗：%s）" % e)
    # 歷史傳輸紀錄
    now = datetime.datetime.now()
    rows = []
    names = ["第一週作業.docx", "自我介紹.pptx", "照片01.jpg", "照片02.jpg", "心得.txt", "課程表.csv"]
    for i in range(80):
        t = now - datetime.timedelta(minutes=random.randint(10, 60 * 24 * 5))
        un = "student%02d" % random.randint(1, 5)
        op = random.choice(["upload", "upload", "download", "download", "download", "login", "fail"])
        nm = random.choice(names)
        path = ("/示範-作業繳交/%s/%s" % (un, nm)) if op == "upload" else ("/示範-講義/%s" % nm if op == "download" else "")
        rows.append((t, un, "192.168.1.%d" % random.randint(20, 80), random.choice(["ftp", "web"]), op, path,
                     random.randint(20000, 4000000) if op in ("upload", "download") else 0,
                     round(random.uniform(0.2, 8), 1) if op in ("upload", "download") else 0,
                     "ok", "示範紀錄" if op != "fail" else "帳號或密碼錯誤", 1))
    a.db.exec_many("INSERT INTO zf_transfer (at, account, ip, via, op, path, size, secs, status, note, demo) "
                   "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", rows)
    ctx.event("已建立虛擬範例：%d 個帳號、%d 批匯入排程" % (len(made), len(imps)), kind="account")
    a.log("demo_make", "", json.dumps(dict(accounts=made, imports=imps), ensure_ascii=False))
    return dict(accounts=[dict(uname=u, pw=PW) for u in made], imports=imps, root=root, password=PW,
                folders=list(DEMO_DIRS))


def clear(a):
    SIM["stop"] = True
    db = a.db
    n_acc = db.exec("DELETE FROM zf_account WHERE demo=1")
    ids = [r["id"] for r in db.rows("SELECT id FROM zf_import WHERE demo=1")]
    for i in ids:
        db.exec("DELETE FROM zf_import_item WHERE import_id=%s", (i,))
    db.exec("DELETE FROM zf_import WHERE demo=1")
    n_x = db.exec("DELETE FROM zf_transfer WHERE demo=1")
    root = a.share_root()
    removed = []
    for d in DEMO_DIRS:
        p = os.path.join(root, d)
        if os.path.isfile(os.path.join(p, ".zfdemo")):
            shutil.rmtree(p, ignore_errors=True)
            removed.append(d)
    o = a.options()
    a.set_options(dict(readonly_dirs=[x for x in o.get("readonly_dirs") or [] if x not in DEMO_DIRS],
                       private_dirs=[x for x in o.get("private_dirs") or [] if x not in DEMO_DIRS]))
    ctx.invalidate()
    shutil.rmtree(_source_dir(), ignore_errors=True)
    a.log("demo_clear", "", "帳號 %d、匯入 %d、紀錄 %d" % (n_acc, len(ids), n_x))
    return dict(accounts=n_acc, imports=len(ids), transfers=n_x, folders=removed)


# ================================================================ 模擬連線
def simulate(minutes=2, virus=False):
    from . import ftpserver, webshare
    if SIM["thread"] and SIM["thread"].is_alive():
        return SIM["thread"]
    if not ctx.DB["db"].value("SELECT 1 FROM zf_account WHERE uname='student01'"):
        raise RuntimeError("請先在「系統 → 虛擬範例」建立範例帳號")
    if not ftpserver.running():
        ftpserver.start()
    if not webshare.running():
        try:
            webshare.start()
        except Exception:
            pass
    SIM["stop"] = False
    t = threading.Thread(target=_sim_loop, args=(minutes, virus), name="zf-sim", daemon=True)
    SIM["thread"] = t
    t.start()
    ctx.event("開始模擬連線 %d 分鐘（虛擬學生上傳、下載）" % minutes, kind="server")
    return t


def _sim_loop(minutes, virus):
    from . import ftpserver, webshare
    end = time.time() + minutes * 60
    sent_virus = False
    workers = []

    def one(k):
        while time.time() < end and not SIM["stop"]:
            un = "student%02d" % random.randint(1, 5)
            try:
                if random.random() < 0.6 and ftpserver.running():
                    _sim_ftp(un, ftpserver.SRV["port"])
                elif webshare.running():
                    _sim_web(un, webshare.port())
            except Exception as e:
                SIM["log"].append("%s：%s" % (un, e))
            time.sleep(random.uniform(1.5, 5))

    for k in range(3):
        t = threading.Thread(target=one, args=(k,), daemon=True)
        t.start()
        workers.append(t)
    while time.time() < end and not SIM["stop"]:
        if virus and not sent_virus and time.time() > end - minutes * 60 + 15:
            sent_virus = True
            try:
                _sim_ftp("student03", ftpserver.SRV["port"], payload=("好玩的小遊戲.com", eicar_bytes()))
            except Exception as e:
                SIM["log"].append("virus：%s" % e)
        time.sleep(1)
    SIM["stop"] = True
    for t in workers:
        t.join(timeout=20)
    ctx.event("模擬連線結束", kind="server")
    try:
        ctx.DB["db"].close()
    except Exception:
        pass


def _payload():
    kind = random.choice(["jpg", "jpg", "txt", "bin"])
    if kind == "jpg":
        return "照片%03d.jpg" % random.randint(1, 999), _img("照片 %d" % random.randint(1, 99),
                                                            (random.randint(30, 200), random.randint(30, 200), random.randint(30, 200)))
    if kind == "txt":
        return "心得%03d.txt" % random.randint(1, 999), ("今天學到 FTP！" * random.randint(50, 400)).encode("utf-8")
    return "作業%03d.pdf" % random.randint(1, 999), os.urandom(random.randint(200, 3000) * 1024)


def _sim_ftp(un, port, payload=None):
    f = ftplib.FTP()
    f.encoding = "utf-8"
    f.connect("127.0.0.1", port, timeout=20)
    f.login(un, PW)
    try:
        f.cwd("/示範-作業繳交/" + un)
        name, data = payload or _payload()
        f.storbinary("STOR " + name, io.BytesIO(data), blocksize=32 * 1024)
        f.cwd("/示範-講義")
        names = [n for n in f.nlst() if "." in n]
        if names:
            buf = io.BytesIO()
            f.retrbinary("RETR " + random.choice(names), buf.write)
        time.sleep(random.uniform(0.5, 3))
        f.quit()
    except Exception:
        f.close()
        raise


def _sim_web(un, port):
    base = "http://127.0.0.1:%d/s/" % port

    def call(name, body=None, tok=None, method=None, data=None, q=""):
        req = urllib.request.Request(base + name + q, data=data if data is not None else (json.dumps(body).encode() if body else None),
                                     method=method or ("POST" if body or data is not None else "GET"),
                                     headers={"Content-Type": "application/json", "X-Token": tok or ""})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            try:
                return json.loads(raw.decode("utf-8")).get("data")
            except ValueError:
                return raw

    tok = call("login", dict(uname=un, pw=PW))["token"]
    name, data = _payload()
    call("up", tok=tok, method="PUT", data=data,
         q="?" + urllib.parse.urlencode(dict(path="/示範-大家的照片", name=un + "-" + name)))
    lst = call("list", tok=tok, q="?" + urllib.parse.urlencode(dict(path="/示範-講義")))
    files = [x["name"] for x in (lst or {}).get("items", []) if not x["dir"]]
    if files:
        call("dl", tok=tok, q="?" + urllib.parse.urlencode(dict(path="/示範-講義/" + random.choice(files))))
    call("logout", {"x": 1}, tok=tok)
