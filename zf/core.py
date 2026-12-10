"""服務層：登入與權限、使用者、操作紀錄、公司設定、FTP 帳號、傳輸紀錄、事件、掃毒紀錄。

所有規則都在服務層檢查（畫面只負責顯示），FTP 伺服器、網頁分享、匯入排程也共用同一套。
"""
import datetime
import json

from . import passwords
from .seed import FUNC_NAMES, FUNCS, LEVEL_NAMES, ROLES


def _documents():
    import os
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    od = os.path.join(os.path.expanduser("~"), "OneDrive", "Documents")
    if os.path.isdir(od) and not os.path.isdir(docs):
        docs = od
    return docs


class BizError(Exception):
    """可以直接顯示給使用者看的錯誤。"""


class Base:
    def __init__(self, db):
        self.db = db
        self.user = None
        self.perms = {}

    # ================================================================ 登入、權限、紀錄
    @property
    def uid(self):
        return self.user["uid"] if self.user else ""

    def has_users(self) -> bool:
        return bool(self.db.value("SELECT COUNT(*) FROM sys_user"))

    def login(self, uid, pw):
        u = self.db.row("SELECT * FROM sys_user WHERE uid=%s", ((uid or "").strip(),))
        if not u or not passwords.verify(pw, u["pw_hash"]):
            self.db.exec("INSERT INTO sys_audit_log (uid, action, detail) VALUES (%s, 'login_fail', '')", (uid or "",))
            raise BizError("帳號或密碼錯誤")
        if not u["active"]:
            raise BizError("此帳號已停用，請洽系統管理員")
        self.user = u
        self.perms = {r["func"]: r["lvl"] for r in self.db.rows("SELECT func, lvl FROM sys_user_perm WHERE uid=%s",
                                                                 (u["uid"],))}
        self.db.exec("UPDATE sys_user SET last_login=NOW() WHERE uid=%s", (u["uid"],))
        self.log("login", u["uid"])
        return u

    def logout(self):
        if self.user:
            self.log("logout", self.uid)
        self.user, self.perms = None, {}

    def level(self, func) -> int:
        if not self.user:
            return 0
        if self.user["is_admin"]:
            return 2
        return int(self.perms.get(func, 0))

    def can(self, func, lvl=1) -> bool:
        return self.level(func) >= lvl

    def need(self, func, lvl=2):
        if not self.can(func, lvl):
            raise BizError("您沒有「%s」的%s權限" % (FUNC_NAMES.get(func, func), LEVEL_NAMES.get(lvl, "")))

    def log(self, action, target="", detail=""):
        try:
            self.db.exec("INSERT INTO sys_audit_log (uid, action, target, detail) VALUES (%s, %s, %s, %s)",
                         (self.uid, action, str(target)[:80], str(detail)[:1000]))
        except Exception:
            pass

    # ================================================================ 使用者
    def users(self):
        rows = self.db.rows("SELECT uid, name, role, dept, is_admin, active, demo, last_login FROM sys_user ORDER BY demo, uid")
        perms = self.db.rows("SELECT uid, func, lvl FROM sys_user_perm")
        for u in rows:
            u["perms"] = {p["func"]: p["lvl"] for p in perms if p["uid"] == u["uid"]}
        return rows

    def user_options(self):
        return [(r["uid"], r["name"]) for r in
                self.db.rows("SELECT uid, name FROM sys_user WHERE active=1 ORDER BY uid")]

    def create_first_admin(self, uid, name, pw):
        if self.has_users():
            raise BizError("系統已有使用者")
        self._check_new_password(pw)
        self._insert_user(uid, name, pw, "系統管理員", True)

    def save_user(self, uid, name, role, is_admin, active, perms, pw=None, is_new=False, dept=""):
        self.need("SYS")
        uid = (uid or "").strip()
        if not uid or not (name or "").strip():
            raise BizError("帳號與姓名必填")
        if is_new:
            if self.db.value("SELECT 1 FROM sys_user WHERE uid=%s", (uid,)):
                raise BizError("帳號 %s 已存在" % uid)
            self._check_new_password(pw)
            self._insert_user(uid, name, pw, role, is_admin, perms, dept)
        else:
            if uid == self.uid and (not is_admin or not active) and self.user["is_admin"]:
                raise BizError("不能取消自己的管理員身分或停用自己")
            if (not is_admin or not active) and not self.db.value(
                    "SELECT COUNT(*) FROM sys_user WHERE is_admin=1 AND active=1 AND uid<>%s", (uid,)):
                raise BizError("至少要保留一位啟用中的系統管理員")
            self.db.exec("UPDATE sys_user SET name=%s, role=%s, dept=%s, is_admin=%s, active=%s WHERE uid=%s",
                         (name.strip(), role, dept or "", int(bool(is_admin)), int(bool(active)), uid))
            self._write_perms(uid, perms)
            if pw:
                self._check_new_password(pw)
                self.db.exec("UPDATE sys_user SET pw_hash=%s WHERE uid=%s", (passwords.make(pw), uid))
        self.log("user_save", uid, json.dumps({"role": role, "admin": bool(is_admin), "perms": perms},
                                               ensure_ascii=False))

    def _insert_user(self, uid, name, pw, role, is_admin, perms=None, dept=""):
        uid = (uid or "").strip()
        if not uid:
            raise BizError("請輸入帳號")
        self.db.exec("INSERT INTO sys_user (uid, name, pw_hash, role, dept, is_admin) VALUES (%s, %s, %s, %s, %s, %s)",
                     (uid, (name or uid).strip(), passwords.make(pw), role, dept or "", int(bool(is_admin))))
        self._write_perms(uid, perms if perms is not None else ROLES.get(role, {}))

    def _write_perms(self, uid, perms):
        self.db.exec("DELETE FROM sys_user_perm WHERE uid=%s", (uid,))
        self.db.exec_many("INSERT INTO sys_user_perm (uid, func, lvl) VALUES (%s, %s, %s)",
                          [(uid, f, int((perms or {}).get(f, 0))) for f, _, _ in FUNCS])

    @staticmethod
    def _check_new_password(pw):
        if len(pw or "") < 6:
            raise BizError("密碼至少 6 個字")

    def change_password(self, old, new):
        if not passwords.verify(old, self.db.value("SELECT pw_hash FROM sys_user WHERE uid=%s", (self.uid,))):
            raise BizError("舊密碼不正確")
        self._check_new_password(new)
        self.db.exec("UPDATE sys_user SET pw_hash=%s WHERE uid=%s", (passwords.make(new), self.uid))
        self.log("password", self.uid)

    def delete_user(self, uid):
        self.need("SYS")
        if uid == self.uid:
            raise BizError("不能刪除自己")
        if self.db.value("SELECT 1 FROM sys_audit_log WHERE uid=%s AND action NOT IN ('login','logout','login_fail') "
                         "LIMIT 1", (uid,)):
            raise BizError("此帳號已有操作紀錄，請改為「停用」以保留稽核軌跡")
        self.db.exec("DELETE FROM sys_user_perm WHERE uid=%s", (uid,))
        self.db.exec("DELETE FROM sys_user WHERE uid=%s", (uid,))
        self.log("user_delete", uid)

    def audit(self, limit=500, uid="", target=""):
        where, args = [], []
        if uid:
            where.append("uid=%s")
            args.append(uid)
        if target:
            where.append("target LIKE %s")
            args.append("%" + target + "%")
        sql = "SELECT * FROM sys_audit_log%s ORDER BY id DESC LIMIT %%s" % (
            (" WHERE " + " AND ".join(where)) if where else "")
        return self.db.rows(sql, tuple(args) + (limit,))



    # ================================================================ 公司設定、個人偏好
    def company(self):
        return self.db.row("SELECT * FROM sys_company WHERE id=1") or {}

    def options(self):
        from .seed import DEFAULT_OPTIONS
        c = self.company()
        try:
            o = json.loads(c.get("options") or "{}")
        except ValueError:
            o = {}
        return dict(DEFAULT_OPTIONS, **o)

    def save_company(self, name=None, out_dir=None, options=None):
        self.need("SYS")
        vals = {}
        if name is not None:
            vals["name"] = (name or "").strip()[:120]
        if out_dir is not None:
            vals["out_dir"] = (out_dir or "").strip()[:400]
        if options is not None:
            o = self.options()
            o.update({k: v for k, v in options.items() if k in o})
            vals["options"] = json.dumps(o, ensure_ascii=False)
        if vals:
            self.db.exec("UPDATE sys_company SET %s WHERE id=1" % ", ".join("%s=%%s" % k for k in vals),
                         tuple(vals.values()))
        self.log("company", "", json.dumps({k: v for k, v in vals.items()}, ensure_ascii=False)[:900])

    def save_scan_policy(self, options):
        """掃毒政策：防毒中心維護等級即可修改。"""
        self.need("SCAN", 2)
        keys = ("scan_uploads", "scan_before_import", "scan_after_import", "block_suspicious", "engines")
        o = self.options()
        o.update({k: options[k] for k in keys if k in options})
        self.db.exec("UPDATE sys_company SET options=%s WHERE id=1", (json.dumps(o, ensure_ascii=False),))
        self.log("scan_policy", "", json.dumps({k: o[k] for k in keys}, ensure_ascii=False))
        return o

    def set_options(self, patch):
        """系統內部（伺服器、空間監控）直接寫設定，不檢查權限。"""
        o = self.options()
        o.update(patch)
        self.db.exec("UPDATE sys_company SET options=%s WHERE id=1", (json.dumps(o, ensure_ascii=False),))
        return o

    def share_root(self):
        """分享區根資料夾：設定值，或「文件\\資料助秘FTP分享區」。"""
        import os
        d = (self.options().get("share_root") or "").strip()
        if not d:
            d = os.path.join(_documents(), "資料助秘FTP分享區")
        os.makedirs(d, exist_ok=True)
        return os.path.abspath(d)

    def out_dir(self):
        """匯出檔案（密碼庫匯出、報表）的資料夾：文件\\資料助秘FTP伺服器。"""
        import os
        d = (self.company().get("out_dir") or "").strip()
        if not d:
            d = os.path.join(_documents(), "資料助秘FTP伺服器")
        os.makedirs(d, exist_ok=True)
        return d

    def pref(self, patch=None):
        r = self.db.row("SELECT data FROM zf_pref WHERE uid=%s", (self.uid,))
        cur = json.loads(r["data"]) if r and r["data"] else {}
        if patch:
            cur.update(patch)
            self.db.exec("REPLACE INTO zf_pref (uid, data) VALUES (%s, %s)", (self.uid, json.dumps(cur, ensure_ascii=False)))
        return cur

    # ================================================================ 這台電腦記住我
    def remember_token(self):
        import hashlib
        import secrets
        tok = secrets.token_urlsafe(24)
        self.db.exec("UPDATE sys_user SET remember=%s WHERE uid=%s", (hashlib.sha256(tok.encode()).hexdigest(), self.uid))
        return tok

    def login_token(self, uid, tok):
        import hashlib
        u = self.db.row("SELECT * FROM sys_user WHERE uid=%s", (uid or "",))
        if not u or not tok or not u["active"] or u["remember"] != hashlib.sha256(tok.encode()).hexdigest():
            raise BizError("自動登入已失效，請重新登入")
        self.user = u
        self.perms = {r["func"]: r["lvl"] for r in self.db.rows("SELECT func, lvl FROM sys_user_perm WHERE uid=%s",
                                                                 (u["uid"],))}
        self.db.exec("UPDATE sys_user SET last_login=NOW() WHERE uid=%s", (u["uid"],))
        self.log("login_auto", u["uid"])
        return u

    def forget_token(self):
        self.db.exec("UPDATE sys_user SET remember='' WHERE uid=%s", (self.uid,))


    # ================================================================ FTP 帳號
    def accounts(self, grp=""):
        sql = ("SELECT uname, name, pw_hint, perm, home, grp, leader, quota_mb, speed_kb, expires_at, active, note, last_login, "
               "last_ip, demo, created_at FROM zf_account")
        args = ()
        if grp:
            sql += " WHERE grp=%s"
            args = (grp,)
        return self.db.rows(sql + " ORDER BY grp, uname", args)

    def account_groups(self):
        return [r["grp"] for r in self.db.rows("SELECT DISTINCT grp FROM zf_account WHERE grp<>'' ORDER BY grp")]

    def account_save(self, data, is_new=False):
        """新增或修改 FTP 帳號。data：uname, name, pw, show_pw, perm, home, grp, quota_mb, speed_kb, expires_at, active, note"""
        from .seed import ACCOUNT_PERMS
        self.need("ACC", 2)
        un = (data.get("uname") or "").strip()
        if not un or not all(c.isalnum() or c in "._-@" for c in un):
            raise BizError("帳號只能用英文、數字和 . _ - @")
        if un.lower() == "anonymous":
            raise BizError("anonymous 是保留的訪客帳號，請在「伺服器設定」開關訪客")
        perm = data.get("perm") or "read"
        if perm not in ACCOUNT_PERMS:
            raise BizError("權限範本不正確")
        home = _clean_rel(data.get("home") or "")
        exp = (data.get("expires_at") or "").strip().replace("T", " ") or None
        vals = dict(name=(data.get("name") or un).strip()[:60], perm=perm, home=home, grp=(data.get("grp") or "").strip()[:40],
                    quota_mb=int(data.get("quota_mb") or 0), speed_kb=int(data.get("speed_kb") or 0), expires_at=exp,
                    active=int(bool(data.get("active", 1))), note=(data.get("note") or "")[:200],
                    leader=int(bool(data.get("leader"))))
        pw = data.get("pw") or ""
        exists = self.db.value("SELECT 1 FROM zf_account WHERE uname=%s", (un,))
        if is_new:
            if exists:
                raise BizError("帳號 %s 已存在" % un)
            if len(pw) < 4:
                raise BizError("FTP 密碼至少 4 個字")
            vals.update(uname=un, pw_hash=passwords.make(pw, 30000), pw_hint=pw if data.get("show_pw") else "",
                        demo=int(bool(data.get("demo"))))
            self.db.exec("INSERT INTO zf_account (%s) VALUES (%s)" % (", ".join(vals), ", ".join(["%s"] * len(vals))),
                         tuple(vals.values()))
        else:
            if not exists:
                raise BizError("找不到帳號 %s" % un)
            if pw:
                if len(pw) < 4:
                    raise BizError("FTP 密碼至少 4 個字")
                vals.update(pw_hash=passwords.make(pw, 30000), pw_hint=pw if data.get("show_pw") else "")
            self.db.exec("UPDATE zf_account SET %s WHERE uname=%%s" % ", ".join("%s=%%s" % k for k in vals),
                         tuple(vals.values()) + (un,))
        self.log("account_new" if is_new else "account_save", un, json.dumps(
            {k: str(v) for k, v in vals.items() if k not in ("pw_hash", "pw_hint")}, ensure_ascii=False))
        return un

    def account_batch(self, prefix, count, start=1, perm="upload", home="", grp="", quota_mb=0, expires_at=None,
                      pw_mode="digits", demo=0, name_fmt=""):
        """批次建立臨時帳號（例如 student01～student30），密碼是 4 位數字，會顯示給管理者發給大家。"""
        import secrets
        self.need("ACC", 2)
        count = max(1, min(200, int(count or 1)))
        prefix = (prefix or "user").strip()
        width = max(2, len(str(int(start) + count - 1)))
        out = []
        for i in range(int(start), int(start) + count):
            un = "%s%0*d" % (prefix, width, i)
            if self.db.value("SELECT 1 FROM zf_account WHERE uname=%s", (un,)):
                continue
            pw = "%04d" % secrets.randbelow(10000) if pw_mode == "digits" else secrets.token_urlsafe(5)
            self.account_save(dict(uname=un, name=(name_fmt or "").replace("{n}", str(i)) or un, pw=pw, show_pw=True, perm=perm,
                                   home=(home or "").replace("{u}", un), grp=grp, quota_mb=quota_mb,
                                   expires_at=expires_at, demo=demo), is_new=True)
            out.append(dict(uname=un, pw=pw))
        return out

    def account_delete(self, unames):
        self.need("ACC", 2)
        n = 0
        for un in unames or []:
            n += self.db.exec("DELETE FROM zf_account WHERE uname=%s", (un,))
            self.log("account_delete", un)
        return n

    def account_set_active(self, unames, on):
        self.need("ACC", 2)
        for un in unames or []:
            self.db.exec("UPDATE zf_account SET active=%s WHERE uname=%s", (int(bool(on)), un))
        self.log("account_active", ",".join(unames or [])[:80], "啟用" if on else "停用")

    def account_check(self, uname, pw):
        """FTP／網頁分享登入：回傳帳號資料，失敗丟 BizError（不需要管理程式登入）。"""
        a = self.db.row("SELECT * FROM zf_account WHERE uname=%s", ((uname or "").strip(),))
        if not a or not passwords.verify(pw or "", a["pw_hash"]):
            raise BizError("帳號或密碼錯誤")
        if not a["active"]:
            raise BizError("此帳號已停用")
        if a["expires_at"] and a["expires_at"] < datetime.datetime.now():
            raise BizError("此帳號已到期")
        return a

    def account_touch(self, uname, ip):
        self.db.exec("UPDATE zf_account SET last_login=NOW(), last_ip=%s WHERE uname=%s", (ip or "", uname))

    # ================================================================ 傳輸紀錄、事件
    def transfer(self, account, ip, op, path="", size=0, secs=0.0, status="ok", note="", via="ftp", demo=0):
        try:
            return self.db.exec("INSERT INTO zf_transfer (account, ip, via, op, path, size, secs, status, note, demo) "
                                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                                (account or "", ip or "", via, op, (path or "")[:500], int(size or 0), float(secs or 0),
                                 status, (note or "")[:300], demo))
        except Exception:
            return 0

    def transfers(self, limit=300, account="", op="", since_id=0):
        where, args = [], []
        if account:
            where.append("account=%s")
            args.append(account)
        if op:
            where.append("op=%s")
            args.append(op)
        if since_id:
            where.append("id>%s")
            args.append(int(since_id))
        sql = "SELECT * FROM zf_transfer%s ORDER BY id DESC LIMIT %%s" % ((" WHERE " + " AND ".join(where)) if where else "")
        return self.db.rows(sql, tuple(args) + (int(limit),))

    def event(self, message, level="info", kind="server"):
        try:
            self.db.exec("INSERT INTO zf_event (level, kind, message) VALUES (%s, %s, %s)", (level, kind, message[:500]))
        except Exception:
            pass

    def events(self, limit=100, since_id=0):
        return self.db.rows("SELECT * FROM zf_event WHERE id>%s ORDER BY id DESC LIMIT %s", (int(since_id), int(limit)))

    def traffic_today(self):
        r = self.db.row("SELECT SUM(op='upload' AND status='ok') AS up_n, SUM(IF(op='upload' AND status='ok', size, 0)) AS up_b, "
                        "SUM(op='download' AND status='ok') AS down_n, SUM(IF(op='download' AND status='ok', size, 0)) AS down_b, "
                        "SUM(op='login') AS logins, SUM(op='fail') AS fails, SUM(status IN ('infected','blocked')) AS bad "
                        "FROM zf_transfer WHERE at>=CURDATE()") or {}
        return {k: int(v or 0) for k, v in r.items()}

    # ================================================================ 掃毒紀錄、待決定
    def scan_log(self, phase, target, res, decision="", hold="", dest="", import_item=0, who=""):
        return self.db.exec("INSERT INTO zf_scan_log (uid, phase, target, status, threats, detail, decision, hold, dest, import_item) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            (who or self.uid, phase, (target or "")[:600], res["status"], len(res.get("threats", [])),
                             json.dumps(res, ensure_ascii=False, default=str)[:60000], decision, (hold or "")[:600],
                             (dest or "")[:600], int(import_item or 0)))

    def scan_logs(self, limit=200, status="", decision=""):
        where, args = [], []
        if status:
            where.append("status=%s")
            args.append(status)
        if decision:
            where.append("decision=%s")
            args.append(decision)
        sql = "SELECT * FROM zf_scan_log%s ORDER BY id DESC LIMIT %%s" % ((" WHERE " + " AND ".join(where)) if where else "")
        rows = self.db.rows(sql, tuple(args) + (int(limit),))
        for r in rows:
            try:
                d = json.loads(r["detail"] or "{}")
            except ValueError:
                d = {}
            r["threat_list"] = d.get("threats", [])[:20]
            r["warning_list"] = d.get("warnings", [])[:20]
            r.pop("detail", None)
        return rows

    def scan_pending(self):
        return self.scan_logs(200, decision="pending")


def _clean_rel(p):
    """分享區內的相對路徑：統一用 /，去掉 ..、開頭的 /。"""
    parts = [x for x in str(p or "").replace("\\", "/").split("/") if x and x not in (".", "..")]
    return "/".join(parts)
