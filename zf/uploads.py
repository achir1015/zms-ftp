"""上傳後掃毒放行：FTP、網頁分享上傳的檔案先放在暫存區（分享區的 .zf_staging，別人看不到），
背景一批一批掃毒（Defender 一次掃整批資料夾比較快），沒有問題才搬到真正的位置。

發現病毒：檔案移到隔離區（內容編碼、不會被誤開），掃毒紀錄標成「等待決定」，
管理者在畫面上選「刪除」「保留（放回原位置）」或「留在隔離區」。
"""
import os
import queue
import shutil
import threading
import time

from . import ctx, policy
from . import scanner as S

Q = queue.Queue()
STATE = {"thread": None, "stop": threading.Event(), "busy": 0, "last": ""}


def submit(staging, target, account, ip, via="ftp", overwrite=False, size=None, secs=0.0):
    """收到一個上傳完成的暫存檔。"""
    size = os.path.getsize(staging) if size is None and os.path.isfile(staging) else (size or 0)
    rel = policy.rel(target)
    tid = ctx.base().transfer(account, ip, "upload", rel, size, secs, "scanning", "等待掃毒", via)
    Q.put(dict(staging=staging, target=target, account=account, ip=ip, via=via, overwrite=overwrite, tid=tid,
               size=size, rel=rel))
    start()
    return tid


def start():
    if STATE["thread"] and STATE["thread"].is_alive():
        return
    STATE["stop"].clear()
    t = threading.Thread(target=_loop, name="zf-uploads", daemon=True)
    STATE["thread"] = t
    t.start()


def stop():
    STATE["stop"].set()


def pending():
    return Q.qsize() + STATE["busy"]


def _loop():
    while not STATE["stop"].is_set():
        try:
            first = Q.get(timeout=1)
        except queue.Empty:
            continue
        batch = [first]
        time.sleep(0.6)                      # 同時有很多人上傳時，湊成一批一起掃
        while len(batch) < 40:
            try:
                batch.append(Q.get_nowait())
            except queue.Empty:
                break
        STATE["busy"] = len(batch)
        try:
            _process(batch)
        except Exception as e:
            import traceback
            traceback.print_exc()
            ctx.event("上傳掃毒處理失敗：%s" % e, "error", "scan")
        finally:
            STATE["busy"] = 0
            try:
                ctx.DB["db"].close()
            except Exception:
                pass


def _update(it, status, note=""):
    try:
        ctx.DB["db"].exec("UPDATE zf_transfer SET status=%s, note=%s WHERE id=%s", (status, note[:300], it["tid"]))
    except Exception:
        pass


def _place(it):
    """放進分享區。上傳者沒有刪除權（不能覆蓋）時，同名檔案自動改名。"""
    dst = it["target"] if it["overwrite"] else policy.unique_path(it["target"])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if it["overwrite"] and os.path.exists(dst):
        os.remove(dst)
    shutil.move(it["path"], dst)
    return dst


def _process(batch):
    opts = ctx.options()
    if not opts.get("scan_uploads", True):
        for it in batch:
            it["path"] = it["staging"]
            try:
                dst = _place(it)
                _update(it, "ok", "未掃毒（掃毒政策已關閉）" + _renamed(it, dst))
            except Exception as e:
                _update(it, "incomplete", "放進分享區失敗：%s" % e)
        return
    bdir = os.path.join(policy.staging_dir(), "batch-%d" % int(time.time() * 1000))
    os.makedirs(bdir, exist_ok=True)
    live = []
    for i, it in enumerate(batch):
        p = os.path.join(bdir, "%03d_%s" % (i, os.path.basename(it["target"])))
        try:
            os.replace(it["staging"], p)
            it["path"] = p
            live.append(it)
        except OSError as e:
            # Defender 即時保護會在檔案寫入時直接刪除或鎖住病毒檔
            gone = not os.path.exists(it["staging"])
            _update(it, "infected" if gone or _av_locked(e) else "incomplete",
                    "Windows 即時保護已攔截並移除這個檔案" if gone or _av_locked(e) else "暫存檔處理失敗：%s" % e)
            if gone or _av_locked(e):
                ctx.base(it["account"]).scan_log("upload", it["rel"], dict(
                    status="infected", threats=[dict(name="Windows 即時保護攔截", file=it["rel"])]),
                    decision="deleted", who=it["account"])
                ctx.event("%s 上傳的 %s 被 Windows 即時保護攔截" % (it["account"], it["rel"]), "warn", "scan")
    if not live:
        shutil.rmtree(bdir, ignore_errors=True)
        return
    STATE["last"] = "掃描 %d 個上傳檔案" % len(live)
    res = S.scan([bdir], engines=tuple(opts.get("engines") or ("defender", "kicom", "builtin")), phase="upload")
    for it in live:
        mine = _of(res, it["path"])
        if not os.path.exists(it["path"]):            # 掃描中被即時保護移除
            mine["status"] = "infected"
            mine["threats"] = mine["threats"] or [dict(name="Windows 即時保護攔截", file=it["path"])]
        st = mine["status"]
        if st == "infected" or (st == "suspicious" and opts.get("block_suspicious")):
            lid = hold_infected(it["path"], it["target"], mine, "upload", it["account"])
            _update(it, "infected", "發現：" + "、".join(t["name"] for t in (mine["threats"] or mine["warnings"]))[:200])
            held = ctx.DB["db"].value("SELECT decision FROM zf_scan_log WHERE id=%s", (lid,)) == "pending"
            ctx.event("%s 上傳的 %s 發現病毒或可疑內容，%s" % (it["account"], it["rel"],
                      "已隔離，等待管理者決定是否刪除" if held else "Windows 即時保護已直接刪除"), "warn", "scan")
            continue
        try:
            dst = _place(it)
            note = "掃毒通過" + ("（可疑：%s）" % mine["warnings"][0]["name"] if st == "suspicious" else "")
            if res["status"] == "error":
                note = "掃毒引擎無法使用，未檢查"
            _update(it, "ok", note + _renamed(it, dst))
        except Exception as e:
            _update(it, "incomplete", "放進分享區失敗：%s" % e)
    shutil.rmtree(bdir, ignore_errors=True)


def _renamed(it, dst):
    return "" if os.path.normcase(dst) == os.path.normcase(it["target"]) else "，同名改存成 " + os.path.basename(dst)


def _av_locked(e):
    return getattr(e, "winerror", 0) in (225, 32) or getattr(e, "errno", 0) == 22


def _of(res, path):
    """整批掃描結果裡屬於某個檔案的部分。"""
    np = os.path.normcase(os.path.abspath(path))
    pick = lambda xs: [t for t in xs if np in os.path.normcase(t.get("file") or "")]  # noqa: E731
    th, wa = pick(res.get("threats", [])), pick(res.get("warnings", []))
    st = "infected" if th else ("suspicious" if wa else ("error" if res["status"] == "error" else "clean"))
    return dict(status=st, threats=th, warnings=wa, results=[dict(engine=r["engine"], status=r["status"],
                                                                     message=r["message"]) for r in res.get("results", [])])


# ============================================================ 隔離與決定
def hold_infected(path, dest, res, phase, who, import_item=0):
    """發現病毒：移到隔離區並記錄「等待決定」。回傳掃描紀錄 id。"""
    q = ""
    if os.path.exists(path):
        try:
            q = S.quarantine(path)
        except Exception:
            try:
                os.remove(path)
            except OSError:
                pass
    return ctx.base(who).scan_log(phase, policy.rel(dest) if policy.rel_parts(dest) is not None else dest, res,
                                  decision="pending" if q else "deleted", hold=q, dest=dest,
                                  import_item=import_item, who=who)


def restore_to(qpath, dest):
    with open(qpath, "rb") as f:
        head = f.readline()
        if not head.startswith(b"ZCQ1"):
            raise RuntimeError("不是隔離區檔案")
        dst = policy.unique_path(dest)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as w:
            while True:
                c = f.read(1024 * 1024)
                if not c:
                    break
                w.write(bytes(b ^ 0xA5 for b in c))
    os.remove(qpath)
    return dst


def decide(log_id, action, who):
    """處理等待決定的檔案：delete 刪除、keep 保留（放回原位置）、quarantine 留在隔離區。"""
    db = ctx.DB["db"]
    r = db.row("SELECT * FROM zf_scan_log WHERE id=%s", (int(log_id),))
    if not r:
        raise RuntimeError("找不到這筆紀錄")
    if r["decision"] not in ("pending", "quarantined"):
        raise RuntimeError("這筆已經處理過了（%s）" % r["decision"])
    msg = ""
    if action == "delete":
        if r["hold"] and os.path.isfile(r["hold"]):
            os.remove(r["hold"])
        dec, msg = "deleted", "已永久刪除"
    elif action == "keep":
        if not r["hold"] or not os.path.isfile(r["hold"]):
            raise RuntimeError("隔離區已經沒有這個檔案")
        dst = restore_to(r["hold"], r["dest"])
        dec, msg = "kept", "已放回 " + dst
    else:
        dec, msg = "quarantined", "留在隔離區"
    db.exec("UPDATE zf_scan_log SET decision=%s WHERE id=%s", (dec, r["id"]))
    if r["import_item"]:
        db.exec("UPDATE zf_import_item SET status=%s WHERE id=%s", ("done" if dec == "kept" else "infected", r["import_item"]))
    ctx.base(who).log("scan_decide", r["target"][:80], "%s：%s" % (dec, msg))
    return dict(decision=dec, message=msg)
