"""MCP 工具的實作（在 FTP 伺服器程式裡執行；mcp_server.py 透過 /mcp/call 轉進來）。
身分是「AI 助理（MCP）」，所有動作都寫進操作紀錄。
"""
import datetime
import os
import uuid

from . import ctx, importer, policy, space, uploads
from . import scanner as S
from .core import BizError
from .seed import ACCOUNT_PERMS, SCENARIOS


def _b():
    return ctx.base("mcp", "AI 助理（MCP）")


def _dt(x):
    if isinstance(x, list):
        return [_dt(i) for i in x]
    if isinstance(x, dict):
        return {k: _dt(v) for k, v in x.items()}
    if isinstance(x, (datetime.datetime, datetime.date)):
        return x.strftime("%Y-%m-%d %H:%M:%S")
    return x


def _abs(rel):
    root = ctx.share_root()
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p and p not in (".", "..")]
    p = os.path.abspath(os.path.join(root, *parts)) if parts else root
    if p != root and not os.path.normcase(p).startswith(os.path.normcase(root) + os.sep):
        raise BizError("路徑不在分享區內")
    if parts and parts[0].lower() == policy.STAGING.lower():
        raise BizError("路徑不正確")
    return p


def call(tool, a, state):
    from . import ftpserver, webshare
    b = _b()
    if tool == "server_status":
        st = ftpserver.status()
        st["today"] = b.traffic_today()
        st["web_urls"] = ["http://%s:%d/" % (ip, st["web_port"]) for ip in st["addresses"]]
        st["ftp_urls"] = ["ftp://%s:%d/" % (ip, st["ftp_port"]) for ip in st["addresses"]]
        return st
    if tool == "server_start":
        errs = []
        for f in (ftpserver.start, webshare.start):
            try:
                f()
            except BizError as e:
                errs.append(str(e))
        b.log("server_start", "mcp")
        return dict(ftpserver.status(), errors=errs)
    if tool == "server_stop":
        ftpserver.stop()
        webshare.stop()
        b.log("server_stop", "mcp")
        return ftpserver.status()
    if tool == "list_connections":
        return ftpserver.connections() + webshare.sessions()
    if tool == "recent_transfers":
        return _dt(b.transfers(int(a.get("limit") or 50), a.get("account") or "", a.get("op") or ""))
    if tool == "list_accounts":
        rows = _dt(b.accounts(a.get("group") or ""))
        for r in rows:
            r["perm_name"] = ACCOUNT_PERMS.get(r["perm"], ("",))[0]
        return rows
    if tool == "create_account":
        un = b.account_save(dict(uname=a.get("uname"), name=a.get("name"), pw=a.get("password"), show_pw=True,
                                 perm=a.get("perm") or "upload", grp=a.get("group") or "", quota_mb=a.get("quota_mb") or 0,
                                 expires_at=a.get("expires_at") or None, leader=a.get("leader")), is_new=True)
        return dict(uname=un)
    if tool == "batch_accounts":
        return b.account_batch(a.get("prefix") or "user", int(a.get("count") or 10), int(a.get("start") or 1),
                               a.get("perm") or "upload", "", a.get("group") or "", int(a.get("quota_mb") or 0),
                               a.get("expires_at") or None)
    if tool == "apply_scenario":
        from .server import apply_scenario
        if a.get("scenario") not in SCENARIOS:
            raise BizError("情境只能是：" + "、".join(SCENARIOS))
        return apply_scenario(b, a["scenario"], int(a.get("count") or 0), a.get("group") or "")
    if tool == "set_account_active":
        b.account_set_active([a.get("uname")], bool(a.get("active")))
        return dict(uname=a.get("uname"), active=bool(a.get("active")))
    if tool == "list_files":
        d = _abs(a.get("path"))
        if not os.path.isdir(d):
            raise BizError("找不到資料夾")
        out = []
        for n in sorted(os.listdir(d)):
            if n.lower() in policy.HIDDEN or n.endswith(".zfpart"):
                continue
            p = os.path.join(d, n)
            out.append(dict(name=n, dir=os.path.isdir(p), size=0 if os.path.isdir(p) else os.path.getsize(p)))
        return dict(path=policy.rel(d), items=out)
    if tool == "read_text_file":
        p = _abs(a.get("path"))
        with open(p, "rb") as f:
            raw = f.read(int(a.get("max_bytes") or 200000))
        for enc in ("utf-8-sig", "cp950"):
            try:
                return dict(path=policy.rel(p), text=raw.decode(enc))
            except UnicodeDecodeError:
                pass
        return dict(path=policy.rel(p), text=raw.decode("utf-8", "replace"))
    if tool == "write_text_file":
        target = _abs(a.get("path"))
        st = os.path.join(policy.staging_dir(), "%s.zfpart" % uuid.uuid4().hex)
        with open(st, "w", encoding="utf-8") as f:
            f.write(a.get("text") or "")
        uploads.submit(st, target, "mcp", "本機", "mcp", overwrite=bool(a.get("overwrite")))
        return dict(path=policy.rel(target), message="已寫入暫存區，掃毒通過後放進分享區")
    if tool == "schedule_import":
        r = importer.create(b, a.get("sources") or [], a.get("target") or "", a.get("run_at") or None,
                            dict(step=bool(a.get("step")), conflict=a.get("conflict") or "rename"), a.get("name") or "")
        return r
    if tool == "import_status":
        r = importer.find(a.get("mark"))
        items = importer.items(r["id"], 500)
        return _dt(dict(mark=r["mark"], name=r["name"], status=r["status"], total=r["total"], done=r["done_n"],
                        bad=r["bad_n"], message=r["message"], run_at=r["run_at"],
                        items=[dict(src=i["src"], status=i["status"], steps=i["steps"]) for i in items]))
    if tool == "control_import":
        r = importer.control(b, a.get("mark"), a.get("action"))
        return dict(mark=r["mark"], status=r["status"], message=r["message"])
    if tool == "list_imports":
        return _dt([dict(mark=r["mark"], name=r["name"], status=r["status"], total=r["total"], done=r["done_n"],
                         bad=r["bad_n"], run_at=r["run_at"], message=r["message"]) for r in importer.imports(50)])
    if tool == "scan_path":
        p = a.get("path") or ""
        if not os.path.isabs(p):
            p = _abs(p)
        res = S.scan([p], engines=tuple(ctx.options().get("engines") or ("defender", "kicom", "builtin")))
        b.scan_log("manual", p, res)
        return dict(status=res["status"], files=res["files"], threats=res["threats"], warnings=res["warnings"],
                    engines=[dict(engine=r["engine"], status=r["status"], message=r["message"]) for r in res["results"]])
    if tool == "pending_threats":
        return _dt([dict(id=r["id"], at=r["at"], phase=r["phase"], target=r["target"], threats=r["threat_list"], who=r["uid"])
                    for r in b.scan_pending()])
    if tool == "decide_threat":
        if a.get("action") not in ("delete", "keep", "quarantine"):
            raise BizError("action 只能是 delete、keep、quarantine")
        return uploads.decide(a.get("id"), a["action"], "mcp")
    if tool == "disk_usage":
        st = space.status()
        st.pop("hist", None)
        if a.get("detail"):
            st["folders"] = space.by_folder()[:20]
            st["largest"] = space.largest(20)
        return st
    if tool == "set_emergency":
        space.set_emergency(bool(a.get("on")), a.get("reason") or "AI 助理（MCP）啟動")
        ctx.event("緊急控管%s（MCP）" % ("啟動" if a.get("on") else "解除"), "warn", "space")
        return dict(emergency=bool(a.get("on")))
    if tool == "list_servers":
        from . import peers
        d = peers.overview()
        d.pop("code", None)
        for r in d["rows"]:
            r.pop("tok_in", None)
            r.pop("tok_out", None)
        return d
    if tool == "forward_import":
        from . import peers
        return peers.forward_import(a.get("import"), a.get("server_id"), who="AI 助理（MCP）")
    raise BizError("沒有這個工具：%s" % tool)
