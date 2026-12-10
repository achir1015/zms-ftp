"""網頁分享（同一個網域的手機、平板、筆電用瀏覽器就能上傳下載，不用裝 FTP 程式）。

聽 0.0.0.0:web_port；用 FTP 帳號登入（權限、配額、緊急控管、上傳後掃毒都和 FTP 一樣）。
畫面在 share/（手機版面），也提供「小柯機器人FTP助手」下載連結與站台設定檔。
"""
import json
import mimetypes
import os
import secrets
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import APP_NAME, APP_VERSION, ctx, policy, uploads
from .core import BizError
from .settings import program_dir, resource_dir

SRV = {"server": None, "error": "", "port": 0}
TOKENS = {}                   # token → dict(acc, ip, t, pw)
_cnt = {"up": 0, "down": 0, "active": 0}
_lock = threading.Lock()
SITE = os.path.join(resource_dir(), "site")
if not os.path.isdir(SITE):          # 開發時直接用專案資料夾
    SITE = resource_dir()
if not os.path.isdir(SITE):
    SITE = program_dir()
STATIC = ("share/", "icons/", "favicon.ico")


def running():
    return SRV["server"] is not None


def port():
    return SRV["port"]


def take_counters():
    with _lock:
        u, d = _cnt["up"], _cnt["down"]
        _cnt["up"] = _cnt["down"] = 0
    return u, d


def active_count():
    return _cnt["active"]


def sessions():
    now = time.time()
    return [dict(id="web-" + k[:8], user=v["acc"]["uname"], name=v["acc"].get("name", ""), ip=v["ip"], via="web",
                 login=True, since=int(now - v["t"]), idle=int(now - v["last"]), xfer=v.get("xfer"))
            for k, v in list(TOKENS.items()) if now - v["last"] < 600]


def kick(sid):
    for k in list(TOKENS):
        if "web-" + k[:8] == sid:
            TOKENS.pop(k, None)
            return True
    return False


def _add(key, n):
    with _lock:
        _cnt[key] += n


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ZMSFtpShare"

    def log_message(self, *a):
        pass

    def _q(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def _send(self, code, data, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(data, (bytes, bytearray)):
            data = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _ok(self, data):
        self._send(200, {"ok": True, "data": data})

    def _err(self, msg, code=400):
        self._send(code, {"ok": False, "error": msg})

    def _sess(self, q):
        tok = self.headers.get("X-Token") or q.get("t", "")
        s = TOKENS.get(tok)
        if not s:
            raise PermissionError("請先登入")
        s["last"] = time.time()
        return s

    def _path(self, s, p):
        """網頁傳來的路徑（/講義/a.pdf）→ 真實路徑，並確認在帳號的主資料夾內。"""
        root = policy.account_root(s["acc"])
        parts = [x for x in str(p or "").replace("\\", "/").split("/") if x and x not in (".", "..")]
        full = os.path.abspath(os.path.join(root, *parts)) if parts else root
        if os.path.normcase(full) != os.path.normcase(root) and not os.path.normcase(full).startswith(os.path.normcase(root) + os.sep):
            raise PermissionError("路徑不正確")
        pr = policy.rel_parts(full)
        if pr and pr[0].lower() == policy.STAGING.lower():
            raise PermissionError("路徑不正確")
        return full

    def _web_rel(self, s, full):
        root = policy.account_root(s["acc"])
        r = os.path.relpath(full, root).replace("\\", "/")
        return "/" if r == "." else "/" + r

    def _need(self, s, letter, path, what):
        if not policy.allowed(s["acc"], letter, path):
            raise PermissionError("沒有權限" + what)

    # ------------------------------------------------------------ GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path, q = self._q()
        try:
            if path == "/" or path == "/index.html":
                return self._file(os.path.join(SITE, "share", "index.html"))
            if path.startswith("/s/"):
                return self._api_get(path[3:], q)
            rel = urllib.parse.unquote(path).lstrip("/")
            if rel.startswith(STATIC):
                fp = os.path.normpath(os.path.join(SITE, rel))
                if fp.startswith(os.path.normpath(SITE)) and os.path.isfile(fp):
                    return self._file(fp)
            return self._send(404, b"not found", "text/plain")
        except PermissionError as e:
            return self._err(str(e), 403)
        except BizError as e:
            return self._err(str(e))
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._err("伺服器錯誤：%s" % e, 500)

    def _file(self, fp, download_name=None, inline=True, sess=None):
        size = os.path.getsize(fp)
        ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        start, end = 0, size - 1
        rng = self.headers.get("Range") or ""
        if rng.startswith("bytes=") and size:
            a, _, b = rng[6:].partition("-")
            try:
                start = int(a) if a else max(0, size - int(b))
                end = int(b) if a and b else size - 1
            except ValueError:
                start, end = 0, size - 1
            end = min(end, size - 1)
        n = max(0, end - start + 1)
        self.send_response(206 if rng and size else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(n))
        self.send_header("Accept-Ranges", "bytes")
        if rng and size:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        if download_name:
            self.send_header("Content-Disposition", "%s; filename*=UTF-8''%s" % (
                "inline" if inline else "attachment", urllib.parse.quote(download_name)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        sent = 0
        t0 = time.time()
        _add("active", 1)
        try:
            with open(fp, "rb") as f:
                f.seek(start)
                while sent < n:
                    c = f.read(min(256 * 1024, n - sent))
                    if not c:
                        break
                    self.wfile.write(c)
                    sent += len(c)
                    if sess is not None:
                        _add("down", len(c))
                        sess["xfer"] = dict(op="download", path=download_name, bytes=sent,
                                            speed=sent / max(0.001, time.time() - t0))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            _add("active", -1)
            if sess is not None:
                sess["xfer"] = None
                ctx.base().transfer(sess["acc"]["uname"], sess["ip"], "download", policy.rel(fp), sent,
                                    time.time() - t0, "ok" if sent >= n else "incomplete", "", "web")
                try:
                    ctx.DB["db"].close()
                except Exception:
                    pass

    def _api_get(self, name, q):
        if name == "info":
            opts = ctx.options()
            tok = self.headers.get("X-Token") or q.get("t", "")
            s = TOKENS.get(tok)
            return self._ok(dict(app=APP_NAME, version=APP_VERSION, banner=opts.get("banner", ""),
                                 anonymous=bool(opts.get("anonymous")), emergency=bool(opts.get("emergency")),
                                 emergency_reason=opts.get("emergency_reason", ""), ftp_port=int(opts.get("ftp_port") or 2121),
                                 helper_url=ctx.HELPER_URL, helper_ios=ctx.HELPER_IOS,
                                 moved=_moved(), user=_user(s) if s else None))
        s = self._sess(q)
        if name == "list":
            d = self._path(s, q.get("path", "/"))
            if not os.path.isdir(d):
                raise BizError("找不到這個資料夾")
            self._need(s, "l", d, "看這個資料夾")
            items = []
            for n in policy.visible(s["acc"], d, os.listdir(d)):
                p = os.path.join(d, n)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                isdir = os.path.isdir(p)
                if isdir and not policy.allowed(s["acc"], "e", p):
                    continue
                items.append(dict(name=n, dir=isdir, size=0 if isdir else st.st_size,
                                  mtime=time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))))
            items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
            acc = s["acc"]
            return self._ok(dict(path=self._web_rel(s, d), items=items,
                                 can=dict(upload=policy.allowed(acc, "w", os.path.join(d, "x")),
                                          mkdir=policy.allowed(acc, "m", os.path.join(d, "x")),
                                          delete=policy.allowed(acc, "d", os.path.join(d, "x")),
                                          rename=policy.allowed(acc, "f", os.path.join(d, "x")),
                                          download=policy.allowed(acc, "r", os.path.join(d, "x"))),
                                 blocked=policy.upload_blocked(acc)))
        if name == "dl":
            p = self._path(s, q.get("path", ""))
            if not os.path.isfile(p):
                raise BizError("找不到這個檔案")
            self._need(s, "r", p, "下載")
            return self._file(p, os.path.basename(p), inline=q.get("inline") == "1", sess=s)
        if name == "helper_site":
            # 小柯機器人FTP助手的「匯入站台」檔（JSON 陣列）
            host = self.headers.get("Host", "").split(":")[0] or "127.0.0.1"
            site = [dict(name="資料助秘FTP伺服器（%s）" % host, group="資料助秘", protocol="ftp", host=host,
                         port=int(ctx.options().get("ftp_port") or 2121), user=s["acc"]["uname"],
                         password=s.get("pw", ""), remotePath="/", anonymous=s["acc"]["uname"] == "anonymous",
                         note="由資料助秘FTP伺服器產生")]
            return self._send(200, json.dumps(site, ensure_ascii=False, indent=2).encode("utf-8"),
                              "application/json; charset=utf-8",
                              {"Content-Disposition": "attachment; filename*=UTF-8''%s" % urllib.parse.quote("小柯FTP助手站台.json")})
        raise BizError("沒有這個功能")

    # ------------------------------------------------------------ POST / PUT
    def do_POST(self):
        path, q = self._q()
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1024 * 1024:
                raise BizError("資料太大")
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            name = path[3:] if path.startswith("/s/") else ""
            if name == "login":
                return self._ok(self._login(body))
            if name == "logout":
                TOKENS.pop(self.headers.get("X-Token") or "", None)
                return self._ok({})
            s = self._sess(q)
            acc = s["acc"]
            db = ctx.base()
            if name == "mkdir":
                d = self._path(s, body.get("path"))
                nn = _safe(body.get("name"))
                p = os.path.join(d, nn)
                self._need(s, "m", p, "建立資料夾")
                os.makedirs(p, exist_ok=True)
                db.transfer(acc["uname"], s["ip"], "mkdir", policy.rel(p), via="web")
                return self._ok({})
            if name == "delete":
                out = 0
                for rp in body.get("paths") or []:
                    p = self._path(s, rp)
                    self._need(s, "d", p, "刪除")
                    if os.path.isdir(p):
                        os.rmdir(p)                      # 只刪空資料夾，避免誤刪整批
                    else:
                        os.remove(p)
                    db.transfer(acc["uname"], s["ip"], "delete", policy.rel(p), via="web")
                    out += 1
                return self._ok(dict(n=out))
            if name == "rename":
                p = self._path(s, body.get("path"))
                dst = os.path.join(os.path.dirname(p), _safe(body.get("name")))
                self._need(s, "f", p, "改名")
                self._need(s, "f", dst, "改名")
                if os.path.exists(dst):
                    raise BizError("已經有同名的檔案")
                os.rename(p, dst)
                db.transfer(acc["uname"], s["ip"], "rename", policy.rel(dst), note="原本 " + policy.rel(p), via="web")
                return self._ok({})
            raise BizError("沒有這個功能")
        except PermissionError as e:
            return self._err(str(e), 403)
        except (BizError, OSError) as e:
            return self._err(str(e))
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._err("伺服器錯誤：%s" % e, 500)
        finally:
            try:
                ctx.DB["db"].close()
            except Exception:
                pass

    def do_PUT(self):
        """上傳：PUT /s/up?path=資料夾&name=檔名（內容就是檔案本身，大檔案也不佔記憶體）。"""
        path, q = self._q()
        st = None
        try:
            if path != "/s/up":
                raise BizError("沒有這個功能")
            s = self._sess(q)
            acc = s["acc"]
            d = self._path(s, q.get("path", "/"))
            target = os.path.join(d, _safe(q.get("name")))
            self._need(s, "w", target, "上傳到這裡")
            why = policy.upload_blocked(acc)
            n = int(self.headers.get("Content-Length") or 0)
            mx = int(ctx.options().get("max_upload_mb") or 0)
            if not why and mx and n > mx * 1024 * 1024:
                why = "超過單檔上限 %d MB" % mx
            if why:
                ctx.base().transfer(acc["uname"], s["ip"], "blocked", policy.rel(target), n, note=why, via="web")
                raise BizError(why)
            st = os.path.join(policy.staging_dir(), "%s.zfpart" % uuid.uuid4().hex)
            t0 = time.time()
            got = 0
            _add("active", 1)
            try:
                with open(st, "wb") as f:
                    while got < n:
                        c = self.rfile.read(min(256 * 1024, n - got))
                        if not c:
                            break
                        f.write(c)
                        got += len(c)
                        _add("up", len(c))
                        s["xfer"] = dict(op="upload", path=os.path.basename(target), bytes=got,
                                         speed=got / max(0.001, time.time() - t0))
            finally:
                _add("active", -1)
                s["xfer"] = None
            if got < n:
                os.remove(st)
                ctx.base().transfer(acc["uname"], s["ip"], "upload", policy.rel(target), got, time.time() - t0,
                                    "incomplete", "上傳中斷", "web")
                raise BizError("上傳中斷")
            overwrite = os.path.exists(target) and policy.allowed(acc, "d", target)
            tid = uploads.submit(st, target, acc["uname"], s["ip"], "web", overwrite=overwrite, size=got,
                                 secs=time.time() - t0)
            st = None
            scan = ctx.options().get("scan_uploads", True)
            return self._ok(dict(id=tid, scanning=bool(scan),
                                 message="已收到，掃毒沒問題後就會出現在資料夾裡" if scan else "上傳完成"))
        except PermissionError as e:
            return self._err(str(e), 403)
        except (BizError, OSError) as e:
            return self._err(str(e))
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._err("伺服器錯誤：%s" % e, 500)
        finally:
            if st and os.path.exists(st):
                try:
                    os.remove(st)
                except OSError:
                    pass
            try:
                ctx.DB["db"].close()
            except Exception:
                pass

    def _login(self, body):
        un = (body.get("uname") or "").strip()
        ip = self.client_address[0]
        if un in ("", "anonymous", "guest"):
            if not ctx.options().get("anonymous"):
                raise BizError("沒有開放訪客，請輸入帳號密碼")
            acc = policy.anonymous()
        else:
            try:
                acc = ctx.base().account_check(un, body.get("pw"))
            except BizError:
                ctx.base().transfer(un, ip, "fail", note="帳號或密碼錯誤", via="web")
                raise
            ctx.base().account_touch(un, ip)
        policy.ensure_personal(acc)
        tok = secrets.token_urlsafe(20)
        TOKENS[tok] = dict(acc=acc, ip=ip, t=time.time(), last=time.time(), pw=body.get("pw") or "", xfer=None)
        ctx.base().transfer(acc["uname"], ip, "login", note=acc.get("name", ""), via="web")
        return dict(token=tok, user=_user(TOKENS[tok]))


def _moved():
    try:
        from . import peers
        return peers.moved_info()
    except Exception:
        return None


def _user(s):
    a = s["acc"]
    from .seed import ACCOUNT_PERMS
    q = int(a.get("quota_mb") or 0)
    return dict(uname=a["uname"], name=a.get("name") or a["uname"], perm=ACCOUNT_PERMS.get(a.get("perm"), ("", ""))[0],
                leader=bool(a.get("leader")), quota_mb=q,
                used=policy.quota_used(a) if q else 0)


def _safe(name):
    n = os.path.basename(str(name or "").replace("\\", "/")).strip()
    n = "".join("_" if c in '<>:"|?*' or ord(c) < 32 else c for c in n).strip(". ")
    if not n:
        raise BizError("名稱不正確")
    return n[:180]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def start():
    if running():
        return
    p = int(ctx.options().get("web_port") or 8021)
    try:
        srv = Server(("0.0.0.0", p), H)
    except OSError as e:
        SRV["error"] = "網頁分享的連接埠 %d 被佔用，請換一個：%s" % (p, e)
        raise BizError(SRV["error"])
    SRV.update(server=srv, port=p, error="")
    threading.Thread(target=srv.serve_forever, name="zf-web", daemon=True).start()
    uploads.start()
    ctx.event("網頁分享已啟動（連接埠 %d）" % p)


def stop():
    srv = SRV["server"]
    if srv:
        SRV["server"] = None
        TOKENS.clear()
        threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        ctx.event("網頁分享已停止")
