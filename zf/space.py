"""空間控管：監看分享區所在磁碟，空間不足時自動進入「緊急控管」（暫停所有上傳與匯入），
並提供找大檔案、舊檔案、依類型統計、各帳號用量、清理暫存區、搬移到其他磁碟等工具。
"""
import os
import shutil
import threading
import time

from . import ctx, policy

STATE = {"thread": None, "stop": threading.Event(), "disk": {}, "folder": 0, "folder_t": 0, "hist": []}


def disk():
    root = ctx.share_root()
    u = shutil.disk_usage(root)
    return dict(total=u.total, used=u.used, free=u.free, pct=round(u.used * 100.0 / u.total, 1) if u.total else 0,
                drive=os.path.splitdrive(root)[0] or root)


def start():
    if STATE["thread"] and STATE["thread"].is_alive():
        return
    STATE["stop"].clear()
    t = threading.Thread(target=_loop, name="zf-space", daemon=True)
    STATE["thread"] = t
    t.start()


def stop():
    STATE["stop"].set()


def _loop():
    while not STATE["stop"].is_set():
        try:
            check()
            if time.time() - STATE["folder_t"] > 60:
                STATE["folder"] = policy.folder_size(ctx.share_root())
                STATE["folder_t"] = time.time()
        except Exception:
            pass
        finally:
            try:
                ctx.DB["db"].close()
            except Exception:
                pass
        STATE["stop"].wait(5)


def check():
    """看磁碟用量，必要時自動進入或解除緊急控管。"""
    d = disk()
    STATE["disk"] = d
    STATE["hist"].append((int(time.time()), d["pct"], d["free"]))
    del STATE["hist"][:-720]                      # 最近一小時（5 秒一筆）
    o = ctx.options()
    if not o.get("auto_emergency", True):
        return d
    low = d["pct"] >= float(o.get("disk_emergency_pct") or 95) or d["free"] < int(o.get("min_free_mb") or 500) * 1024 * 1024
    if low and not o.get("emergency"):
        reason = "磁碟 %s 已用 %.1f%%，剩 %s" % (d["drive"], d["pct"], _fmt(d["free"]))
        set_emergency(True, "自動：" + reason, auto=True)
        ctx.event("空間不足，自動進入緊急控管（暫停上傳）：" + reason, "error", "space")
    elif not low and o.get("emergency") and o.get("emergency_auto") and d["pct"] < float(o.get("disk_warn_pct") or 85):
        set_emergency(False, auto=True)
        ctx.event("空間已恢復（%.1f%%），自動解除緊急控管" % d["pct"], "info", "space")
    return d


def set_emergency(on, reason="", auto=False):
    ctx.base().set_options(dict(emergency=bool(on), emergency_reason=reason if on else "", emergency_auto=bool(auto and on)))
    ctx.invalidate()
    if on:
        try:
            from . import importer
            ctx.DB["db"].exec("UPDATE zf_import SET status='paused', message='緊急控管：空間不足暫停，空間恢復後按「繼續」' "
                              "WHERE status IN ('scheduled','running')")
            _ = importer
        except Exception:
            pass


def status():
    o = ctx.options()
    d = STATE["disk"] or disk()
    level = "ok"
    if o.get("emergency"):
        level = "emergency"
    elif d["pct"] >= float(o.get("disk_warn_pct") or 85):
        level = "warn"
    staging = policy.folder_size(policy.staging_dir())
    from . import scanner as S
    q = sum(os.path.getsize(os.path.join(S.quarantine_dir(), n)) for n in os.listdir(S.quarantine_dir()))
    return dict(disk=d, folder=STATE["folder"] or policy.folder_size(ctx.share_root()), level=level,
                emergency=bool(o.get("emergency")), reason=o.get("emergency_reason", ""),
                auto=bool(o.get("auto_emergency", True)), warn_pct=o.get("disk_warn_pct"),
                emergency_pct=o.get("disk_emergency_pct"), min_free_mb=o.get("min_free_mb"),
                staging=staging, quarantine=q, share_root=ctx.share_root(),
                hist=STATE["hist"][-120:])


# ================================================================ 工具
def _walk_files():
    root = ctx.share_root()
    for r, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() != policy.STAGING.lower()]
        for f in files:
            p = os.path.join(r, f)
            try:
                st = os.stat(p)
            except OSError:
                continue
            yield p, st


def largest(n=100):
    rows = sorted(_walk_files(), key=lambda x: -x[1].st_size)[:n]
    return [_row(p, st) for p, st in rows]


def oldest(n=100, days=0):
    lim = time.time() - days * 86400 if days else None
    rows = sorted(((p, st) for p, st in _walk_files() if not lim or st.st_mtime < lim), key=lambda x: x[1].st_mtime)[:n]
    return [_row(p, st) for p, st in rows]


def by_type():
    groups = {}
    names = {"圖片": ("jpg", "jpeg", "png", "gif", "heic", "webp", "bmp"), "影片": ("mp4", "mov", "avi", "mkv", "wmv", "m4v"),
             "音樂": ("mp3", "wav", "m4a", "aac", "flac"), "文件": ("pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "odt", "csv"),
             "壓縮檔": ("zip", "7z", "rar", "gz", "tar"), "程式": ("exe", "msi", "apk", "dmg", "bat", "cmd")}
    rev = {e: k for k, es in names.items() for e in es}
    for p, st in _walk_files():
        k = rev.get(os.path.splitext(p)[1].lower().lstrip("."), "其他")
        g = groups.setdefault(k, dict(kind=k, n=0, size=0))
        g["n"] += 1
        g["size"] += st.st_size
    return sorted(groups.values(), key=lambda g: -g["size"])


def by_folder():
    root = ctx.share_root()
    out = []
    for n in os.listdir(root):
        p = os.path.join(root, n)
        if n.lower() == policy.STAGING.lower():
            continue
        if os.path.isdir(p):
            out.append(dict(name=n, size=policy.folder_size(p), n=sum(len(f) for _, _, f in os.walk(p))))
        else:
            out.append(dict(name=n, size=os.path.getsize(p), n=1, file=True))
    return sorted(out, key=lambda x: -x["size"])


def by_account():
    rows = ctx.base().accounts()
    out = []
    for a in rows:
        used = policy.quota_used(a)
        out.append(dict(uname=a["uname"], name=a["name"], grp=a["grp"], quota_mb=a["quota_mb"], used=used,
                        pct=round(used * 100.0 / (a["quota_mb"] * 1048576), 1) if a["quota_mb"] else 0))
    return sorted(out, key=lambda x: -x["used"])


def _row(p, st):
    return dict(path=policy.rel(p), size=st.st_size, mtime=time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)))


def _abs(rel):
    root = ctx.share_root()
    p = os.path.abspath(os.path.join(root, *[x for x in str(rel).replace("\\", "/").split("/") if x and x != ".."]))
    if not os.path.normcase(p).startswith(os.path.normcase(root) + os.sep):
        raise RuntimeError("路徑不在分享區內")
    return p


def delete(rels):
    n = freed = 0
    for r in rels or []:
        p = _abs(r)
        if os.path.isfile(p):
            freed += os.path.getsize(p)
            os.remove(p)
            n += 1
    return dict(n=n, freed=freed)


def move_out(rels, dest):
    """搬到其他磁碟（例如外接硬碟），保留分享區內的資料夾結構。"""
    if not dest or not os.path.isdir(dest):
        raise RuntimeError("請選擇要搬去的資料夾")
    root = ctx.share_root()
    if os.path.splitdrive(os.path.abspath(dest))[0].lower() == os.path.splitdrive(root)[0].lower():
        raise RuntimeError("搬到同一顆磁碟不會釋放空間，請選其他磁碟（例如外接硬碟）")
    n = freed = 0
    for r in rels or []:
        p = _abs(r)
        if not os.path.isfile(p):
            continue
        d = policy.unique_path(os.path.join(dest, os.path.relpath(p, root)))
        os.makedirs(os.path.dirname(d), exist_ok=True)
        size = os.path.getsize(p)
        shutil.move(p, d)
        n += 1
        freed += size
    return dict(n=n, freed=freed)


def clean_staging():
    """清掉暫存區裡中斷、沒人處理的檔案（超過 10 分鐘的）。"""
    d = policy.staging_dir()
    n = freed = 0
    for x in os.listdir(d):
        p = os.path.join(d, x)
        try:
            if time.time() - os.path.getmtime(p) < 600:
                continue
            if os.path.isdir(p):
                freed += policy.folder_size(p)
                shutil.rmtree(p, ignore_errors=True)
            else:
                freed += os.path.getsize(p)
                os.remove(p)
            n += 1
        except OSError:
            pass
    return dict(n=n, freed=freed)


def _fmt(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return ("%d %s" if u == "B" else "%.1f %s") % (n, u)
        n /= 1024
