"""MCP 伺服器（stdio，JSON-RPC 2.0）：讓 Claude 等 AI 助理用自然語言管理資料助秘FTP伺服器。

兩類工具：
1. 管理本機的 FTP 伺服器（啟動停止、帳號、情境、分享區檔案、匯入排程、掃毒決定、空間控管）
   → 讀資料夾的 mcp.json（程式開著時寫入：連接埠＋MCP 權杖）轉給程式執行；程式沒開會自動打開。
2. 通用 FTP 用戶端（ftp_client_*）：連任何 FTP 伺服器列出、下載、上傳（直接在這支程式裡執行）。
只用 Python 標準函式庫。
"""
import ftplib
import json
import os
import subprocess
import sys
import time
import urllib.request

from . import APP_NAME, APP_VERSION
from .settings import data_dir, program_dir

PROTOCOL = "2025-06-18"


def _p(desc="", req=None, **props):
    d = {"type": "object", "properties": props, "additionalProperties": False}
    if req:
        d["required"] = req
    return d


S = lambda d, **k: dict(type="string", description=d, **k)  # noqa: E731
N = lambda d: dict(type="number", description=d)  # noqa: E731
B = lambda d: dict(type="boolean", description=d)  # noqa: E731
A = lambda d: dict(type="array", description=d, items=dict(type="string"))  # noqa: E731
FTPARGS = dict(host=S("主機位址"), port=N("連接埠，預設 21"), user=S("帳號（空白＝anonymous）"), password=S("密碼"),
               encoding=S("檔名編碼 utf-8（預設）或 cp950"))

TOOLS = [
    ("server_status", "查看 FTP 伺服器與網頁分享是否啟動、連線網址（ftp:// 與 http://）、目前連線數、今日流量、緊急控管狀態。其他工具前先呼叫。", _p()),
    ("server_start", "啟動 FTP 伺服器與網頁分享。", _p()),
    ("server_stop", "停止 FTP 伺服器與網頁分享（所有連線會中斷）。", _p()),
    ("list_connections", "列出目前連線（帳號、位址、正在傳的檔案與速度）。", _p()),
    ("recent_transfers", "最近的傳輸紀錄（登入、上傳、下載、刪除、被擋）。", _p(limit=N("筆數，預設 50"), account=S("只看某帳號"),
                                                                     op=S("login／upload／download／delete／blocked／fail"))),
    ("list_accounts", "列出 FTP 帳號（權限、群組、配額、到期、最近登入；批次建立的帳號會附密碼）。", _p(group=S("只看某群組"))),
    ("create_account", "新增一個 FTP 帳號。", _p("", ["uname", "password"], uname=S("帳號（英數）"), password=S("密碼（至少 4 字）"),
                                               name=S("顯示名稱"), perm=S("read 只能下載／upload 上傳下載／dropbox 只能上傳／full 完整",
                                                                      enum=["read", "upload", "dropbox", "full"]),
                                               group=S("群組"), quota_mb=N("配額 MB，0 不限"), expires_at=S("到期 YYYY-MM-DD HH:MM"),
                                               leader=B("老師／領隊（可看所有私人資料夾、可寫唯讀資料夾）"))),
    ("batch_accounts", "批次建立臨時帳號（例如 student01～student30），密碼是隨機 4 位數字，回傳帳號密碼清單。",
     _p("", ["prefix", "count"], prefix=S("帳號開頭"), count=N("數量"), start=N("起始號碼，預設 1"),
        perm=S("權限範本", enum=["read", "upload", "dropbox", "full"]), group=S("群組"), quota_mb=N("配額 MB"),
        expires_at=S("到期時間"))),
    ("apply_scenario", "一鍵套用情境：class 上課教學、bus 遊覽車分享、camp 營隊戶外活動（建立資料夾規則、老師／領隊與成員帳號）。",
     _p("", ["scenario"], scenario=S("情境", enum=["class", "bus", "camp"]), count=N("成員人數"), group=S("群組名稱"))),
    ("set_account_active", "啟用或停用帳號。", _p("", ["uname", "active"], uname=S("帳號"), active=B("true 啟用、false 停用"))),
    ("list_files", "列出分享區的資料夾內容。", _p(path=S("分享區內路徑，例如 /講義"))),
    ("read_text_file", "讀分享區裡的文字檔。", _p("", ["path"], path=S("分享區內路徑"), max_bytes=N("最多讀幾個位元組"))),
    ("write_text_file", "在分享區建立文字檔（例如公告、行程表）；先經過掃毒才放進去。",
     _p("", ["path", "text"], path=S("分享區內路徑（含檔名）"), text=S("內容"), overwrite=B("同名時覆蓋，預設改名"))),
    ("schedule_import", "建立匯入排程：把電腦上（或網路磁碟）的檔案、資料夾匯入分享區，匯入前後都會掃毒，回傳匯入標記。",
     _p("", ["sources"], sources=A("來源完整路徑清單"), target=S("匯入到分享區哪個資料夾"), run_at=S("排定時間 YYYY-MM-DD HH:MM（空白＝立即）"),
        step=B("逐步模式（每個檔案完成後暫停）"), conflict=S("同名處理", enum=["rename", "skip", "overwrite"]), name=S("名稱"))),
    ("list_imports", "列出匯入排程（匯入標記、狀態、進度）。", _p()),
    ("import_status", "用匯入標記查一批的進度與每個檔案的逐步紀錄。", _p("", ["mark"], mark=S("匯入標記，例如 IMP-20261210-001"))),
    ("control_import", "用匯入標記控制一批：cancel 取消安排、pause 暫停、resume 繼續、next 逐步模式下一步、retry 重試失敗、run_now 立刻執行。",
     _p("", ["mark", "action"], mark=S("匯入標記"), action=S("動作", enum=["cancel", "pause", "resume", "next", "retry", "run_now"]))),
    ("scan_path", "用 Defender＋KicomAV＋內建規則掃描病毒與木馬（電腦上的完整路徑，或分享區內路徑）。", _p("", ["path"], path=S("路徑"))),
    ("pending_threats", "列出發現病毒、等待決定是否刪除的檔案。", _p()),
    ("decide_threat", "決定等待中的病毒檔：delete 刪除、keep 保留放回、quarantine 留在隔離區。請先問過使用者。",
     _p("", ["id", "action"], id=N("pending_threats 的 id"), action=S("動作", enum=["delete", "keep", "quarantine"]))),
    ("disk_usage", "查看分享區磁碟空間、警戒線、是否緊急控管；detail=true 另列大資料夾與大檔案。", _p(detail=B("列出明細"))),
    ("list_servers", "列出同一個網域的所有資料助秘FTP伺服器（me=true 是目前這台）：空間、連線、匯入佇列、掃毒佇列、是否配對，並分析瓶頸、給建議（tips 依嚴重度排序）。", _p()),
    ("forward_import", "把一批匯入（編號或匯入標記）的匯入點轉到另一台已配對的伺服器（server_id 從 list_servers 取得）。", _p("", ["import", "server_id"], **{"import": S("匯入編號或匯入標記"), "server_id": S("目標伺服器 id")})),
    ("set_emergency", "啟動或解除緊急控管（啟動後暫停所有上傳與匯入）。", _p("", ["on"], on=B("true 啟動"), reason=S("原因"))),
    ("ftp_client_list", "（通用 FTP 用戶端）連到任何 FTP 伺服器，列出資料夾。", _p("", ["host"], path=S("遠端路徑"), **FTPARGS)),
    ("ftp_client_download", "（通用 FTP 用戶端）從任何 FTP 伺服器下載檔案到這台電腦。",
     _p("", ["host", "remote", "local_dir"], remote=S("遠端檔案路徑"), local_dir=S("存到電腦的資料夾"), **FTPARGS)),
    ("ftp_client_upload", "（通用 FTP 用戶端）把這台電腦的檔案上傳到任何 FTP 伺服器。",
     _p("", ["host", "local", "remote_dir"], local=S("電腦上的檔案完整路徑"), remote_dir=S("遠端資料夾"), **FTPARGS)),
]


def _info():
    try:
        with open(os.path.join(data_dir(), "mcp.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _alive(info):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:%d/api/state?k=%s" % (info["port"], info["key"]), timeout=3)
        return r.status == 200
    except Exception:
        return False


def _launch():
    if getattr(sys, "frozen", False) and sys.platform == "darwin":
        app = os.path.abspath(os.path.join(program_dir(), "..", ".."))      # …/資料助秘FTP伺服器.app
        cmd = ["open", app] if app.endswith(".app") else [os.path.join(program_dir(), "ZMSFtp")]
    elif getattr(sys, "frozen", False):
        cmd = [os.path.join(program_dir(), "ZMSFtp.exe")]
    else:
        w = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        cmd = [w if os.path.isfile(w) else sys.executable, os.path.join(program_dir(), "main.py")]
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0
    subprocess.Popen(cmd, cwd=program_dir(), creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def _connect(wait=90):
    info = _info()
    if info and _alive(info):
        return info
    _launch()
    t = time.time()
    while time.time() - t < wait:
        time.sleep(1)
        info = _info()
        if info and _alive(info):
            return info
    raise RuntimeError("無法打開「%s」，請手動打開程式後再試一次" % APP_NAME)


def call_app(tool, args):
    for k in range(30):
        info = _connect()
        req = urllib.request.Request("http://127.0.0.1:%d/mcp/call" % info["port"],
                                     data=json.dumps({"tool": tool, "args": args}).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "X-MCP-Token": info["token"]})
        with urllib.request.urlopen(req, timeout=600) as r:
            j = json.loads(r.read().decode("utf-8"))
        if j.get("ok"):
            return j.get("data")
        if "資料庫啟動中" in (j.get("error") or "") and k < 29:
            time.sleep(2)
            continue
        raise RuntimeError(j.get("error") or "失敗")


# ------------------------------------------------------------ 通用 FTP 用戶端
def _ftp(a):
    f = ftplib.FTP()
    f.encoding = a.get("encoding") or "utf-8"
    f.connect(a["host"], int(a.get("port") or 21), timeout=30)
    f.login(a.get("user") or "anonymous", a.get("password") or "")
    return f


def ftp_client(tool, a):
    f = _ftp(a)
    try:
        if tool == "ftp_client_list":
            if a.get("path"):
                f.cwd(a["path"])
            items = []
            try:
                for name, facts in f.mlsd():
                    if name in (".", ".."):
                        continue
                    items.append(dict(name=name, dir=facts.get("type") == "dir", size=int(facts.get("size") or 0),
                                      modify=facts.get("modify", "")))
            except ftplib.error_perm:
                lines = []
                f.retrlines("LIST", lines.append)
                items = [dict(line=x) for x in lines]
            return dict(path=f.pwd(), items=items)
        if tool == "ftp_client_download":
            os.makedirs(a["local_dir"], exist_ok=True)
            dst = os.path.join(a["local_dir"], os.path.basename(a["remote"].rstrip("/")))
            with open(dst, "wb") as w:
                f.retrbinary("RETR " + a["remote"], w.write)
            return dict(saved=dst, size=os.path.getsize(dst))
        if tool == "ftp_client_upload":
            if a.get("remote_dir"):
                f.cwd(a["remote_dir"])
            with open(a["local"], "rb") as r:
                resp = f.storbinary("STOR " + os.path.basename(a["local"]), r)
            return dict(uploaded=os.path.basename(a["local"]), reply=resp)
    finally:
        try:
            f.quit()
        except Exception:
            f.close()


def _result(data):
    return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=1, default=str)}]}


def handle(msg):
    m, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if m == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "zms-ftp", "title": APP_NAME, "version": APP_VERSION},
                "instructions": "資料助秘FTP伺服器：給上課、遊覽車、營隊等少數人臨時使用的區網 FTP 伺服器。流程：server_status → "
                                "apply_scenario 或 create_account → server_start → 把 ftp_urls／web_urls 與帳號密碼告訴使用者。"
                                "匯入檔案用 schedule_import（會回傳匯入標記，可用 control_import 取消）。發現病毒時 decide_threat 前要先問使用者。"
                                "搭配用戶端「小柯機器人FTP助手」：https://github.com/achir1015/xiaoke-ftp/releases/latest 。所有文字請用繁體中文。"}
    if m == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s in TOOLS]}
    if m == "tools/call":
        name = params.get("name")
        if name not in {t[0] for t in TOOLS}:
            return {"content": [{"type": "text", "text": "沒有這個工具：%s" % name}], "isError": True}
        try:
            args = params.get("arguments") or {}
            if name.startswith("ftp_client_"):
                return _result(ftp_client(name, args))
            return _result(call_app(name, args))
        except Exception as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    if m == "ping":
        return {}
    if mid is not None:
        raise KeyError(m)
    return None


def main():
    stdin = sys.stdin.buffer
    out = sys.stdout.buffer
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is None:
                continue
            resp = {"jsonrpc": "2.0", "id": mid, "result": res}
        except KeyError as e:
            resp = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found: %s" % e}}
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
        out.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
        out.flush()
