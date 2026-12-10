"""匯入排程：預先排定把很多檔案（本機、隨身碟、網路磁碟、別台電腦的共用資料夾）匯入分享區。

* 每一批有一個「匯入標記」（IMP-20261210-001），用標記就能查進度、暫停、取消這一批安排。
* 每個檔案三個步驟：① 匯入前掃毒（來源檔）→ ② 複製進分享區 → ③ 匯入後再掃一次；每一步都記在逐步紀錄。
  匯入前發現病毒：不匯入（blocked）。匯入後發現病毒：移到隔離區，畫面詢問「刪除／保留／留在隔離區」。
* 來源消失（網路磁碟斷線、隨身碟拔掉、遠方電腦關機）：這一批改成「等待來源」每分鐘重試，
  一小時後還找不到就停止；使用者也可以用匯入標記直接取消。單一檔案不見了標成 missing、繼續下一個。
* 逐步模式：每完成一個檔案就暫停，按「下一步」才繼續，方便一步一步查看結果。
"""
import datetime
import json
import os
import shutil
import threading
import time

from . import ctx, policy, uploads
from . import scanner as S
from .core import BizError, _clean_rel

STATE = {"thread": None, "stop": threading.Event(), "running": 0, "note": ""}
RETRY_SECS = 60
RETRY_MAX = 60


def _db():
    return ctx.DB["db"]


def _now():
    return datetime.datetime.now()


def new_mark():
    day = _now().strftime("%Y%m%d")
    n = int(_db().value("SELECT COUNT(*) FROM zf_import WHERE mark LIKE %s", ("IMP-%s-%%" % day,)) or 0) + 1
    while _db().value("SELECT 1 FROM zf_import WHERE mark=%s", ("IMP-%s-%03d" % (day, n),)):
        n += 1
    return "IMP-%s-%03d" % (day, n)


def expand(sources, limit=50000):
    """來源（檔案或資料夾）→ [(來源檔, 匯入後相對路徑, 大小)]。資料夾保留資料夾名稱與結構。"""
    out = []
    for src in sources:
        src = os.path.abspath(src)
        if os.path.isfile(src):
            out.append((src, os.path.basename(src), _size(src)))
        elif os.path.isdir(src):
            base = os.path.basename(src.rstrip("\\/")) or "匯入"
            for root, dirs, files in os.walk(src):
                dirs[:] = [d for d in dirs if not d.startswith((".", "$"))]
                for f in files:
                    p = os.path.join(root, f)
                    rel = os.path.join(base, os.path.relpath(p, src)).replace("\\", "/")
                    out.append((p, rel, _size(p)))
                    if len(out) >= limit:
                        return out
        else:
            raise BizError("找不到來源：%s" % src)
    return out


def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def create(b, sources, target, run_at=None, options=None, name="", demo=0):
    """建立匯入排程，回傳 dict(id, mark, total)。b：服務層（檢查權限、記紀錄）。"""
    b.need("IMP", 2)
    sources = [s for s in (sources or []) if str(s).strip()]
    if not sources:
        raise BizError("請選擇要匯入的檔案或資料夾")
    files = expand(sources)
    if not files:
        raise BizError("來源裡沒有任何檔案")
    o = dict(pre_scan=True, post_scan=True, conflict="rename", step=False)
    o.update({k: v for k, v in (options or {}).items() if k in o})
    target = _clean_rel(target)
    run = None
    if run_at:
        run = datetime.datetime.strptime(str(run_at).replace("T", " ")[:16], "%Y-%m-%d %H:%M")
    mark = new_mark()
    iid = _db().exec("INSERT INTO zf_import (mark, name, uid, sources, target, run_at, options, status, total, bytes, message, demo) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s, 'scheduled', %s, %s, %s, %s)",
                     (mark, (name or "").strip()[:120] or "匯入 %d 個檔案" % len(files), b.uid,
                      json.dumps(sources, ensure_ascii=False), target, run, json.dumps(o, ensure_ascii=False),
                      len(files), sum(f[2] for f in files),
                      "排定 %s 執行" % run.strftime("%m/%d %H:%M") if run else "等待執行", demo))
    _db().exec_many("INSERT INTO zf_import_item (import_id, src, rel, size, steps) VALUES (%s, %s, %s, %s, '[]')",
                    [(iid, f[0][:600], f[1][:400], f[2]) for f in files])
    b.log("import_new", mark, "%d 個檔案 → /%s" % (len(files), target))
    ctx.event("建立匯入排程 %s（%d 個檔案）" % (mark, len(files)), kind="import")
    start()
    return dict(id=iid, mark=mark, total=len(files))


def find(key):
    """用 id 或匯入標記找到一批。"""
    k = str(key or "").strip()
    r = _db().row("SELECT * FROM zf_import WHERE mark=%s", (k.upper(),))
    if not r and k.isdigit():
        r = _db().row("SELECT * FROM zf_import WHERE id=%s", (int(k),))
    if not r:
        raise BizError("找不到匯入標記 %s" % k)
    return r


def control(b, key, action):
    """cancel 取消、pause 暫停、resume 繼續、next 逐步模式下一步、retry 重試失敗的、run_now 立刻執行。"""
    b.need("IMP", 2)
    r = find(key)
    st = r["status"]
    if action == "cancel":
        if st in ("done", "cancelled"):
            raise BizError("這一批已經%s" % ("完成" if st == "done" else "取消"))
        _db().exec("UPDATE zf_import SET status='cancelled', ended_at=NOW(), message=%s WHERE id=%s",
                   ("已用匯入標記取消（%s）" % b.uid, r["id"]))
        n = _db().exec("UPDATE zf_import_item SET status='cancelled' WHERE import_id=%s AND status='pending'", (r["id"],))
        ctx.event("匯入 %s 已取消，%d 個檔案不匯入" % (r["mark"], n), "warn", "import")
    elif action == "pause":
        if st not in ("scheduled", "running", "waiting"):
            raise BizError("目前狀態不能暫停")
        _db().exec("UPDATE zf_import SET status='paused', message='已暫停' WHERE id=%s", (r["id"],))
    elif action in ("resume", "next", "run_now"):
        if st not in ("paused", "waiting", "scheduled"):
            raise BizError("目前狀態不能繼續")
        o = json.loads(r["options"] or "{}")
        o["_once"] = action == "next"
        o["_retry"] = 0
        _db().exec("UPDATE zf_import SET status='scheduled', run_at=%s, options=%s, message=%s WHERE id=%s",
                   (None if action != "resume" or not r["run_at"] or r["run_at"] < _now() else r["run_at"],
                    json.dumps(o, ensure_ascii=False), "繼續執行" if action != "next" else "執行下一步", r["id"]))
        if action == "run_now":
            _db().exec("UPDATE zf_import SET run_at=NULL WHERE id=%s", (r["id"],))
    elif action == "retry":
        n = _db().exec("UPDATE zf_import_item SET status='pending' WHERE import_id=%s AND status IN ('failed','missing')", (r["id"],))
        if not n:
            raise BizError("沒有失敗或來源消失的檔案可以重試")
        _db().exec("UPDATE zf_import SET status='scheduled', run_at=NULL, ended_at=NULL, message=%s WHERE id=%s",
                   ("重試 %d 個檔案" % n, r["id"]))
    else:
        raise BizError("不支援的動作")
    b.log("import_" + action, r["mark"])
    start()
    return find(r["id"])


def delete(b, key):
    b.need("IMP", 2)
    r = find(key)
    if r["status"] == "running":
        raise BizError("執行中的匯入請先暫停或取消")
    _db().exec("DELETE FROM zf_import_item WHERE import_id=%s", (r["id"],))
    _db().exec("DELETE FROM zf_import WHERE id=%s", (r["id"],))
    b.log("import_delete", r["mark"])


def items(iid, limit=2000):
    rows = _db().rows("SELECT * FROM zf_import_item WHERE import_id=%s ORDER BY id LIMIT %s", (int(iid), limit))
    for x in rows:
        try:
            x["steps"] = json.loads(x["steps"] or "[]")
        except ValueError:
            x["steps"] = []
    return rows


def imports(limit=200):
    return _db().rows("SELECT * FROM zf_import ORDER BY id DESC LIMIT %s", (limit,))


# ================================================================ 排程器
def start():
    if STATE["thread"] and STATE["thread"].is_alive():
        return
    STATE["stop"].clear()
    t = threading.Thread(target=_loop, name="zf-import", daemon=True)
    STATE["thread"] = t
    t.start()


def stop():
    STATE["stop"].set()


def _loop():
    # 程式上次被關掉時正在跑的，改回排定，重新接著做
    try:
        _db().exec("UPDATE zf_import SET status='scheduled', message='程式重新開啟，接著匯入' WHERE status='running'")
        _db().exec("UPDATE zf_import_item SET status='pending' WHERE status IN ('scanning','copying','checking')")
    except Exception:
        pass
    while not STATE["stop"].is_set():
        try:
            r = _db().row("SELECT * FROM zf_import WHERE (status='scheduled' AND (run_at IS NULL OR run_at<=NOW())) "
                          "OR (status='waiting' AND (run_at IS NULL OR run_at<=NOW())) ORDER BY run_at, id LIMIT 1")
            if r:
                STATE["running"] = r["id"]
                _run(r)
                STATE["running"] = 0
                continue
        except Exception as e:
            import traceback
            traceback.print_exc()
            STATE["note"] = str(e)
            STATE["running"] = 0
        finally:
            try:
                _db().close()
            except Exception:
                pass
        STATE["stop"].wait(2)


def _status(iid):
    return _db().value("SELECT status FROM zf_import WHERE id=%s", (iid,))


def _step(item, step, ok, msg):
    item["steps"].append(dict(t=_now().strftime("%H:%M:%S"), step=step, ok=ok, msg=msg))


def _save_item(item, status, dest=None):
    _db().exec("UPDATE zf_import_item SET status=%s, steps=%s, dest=COALESCE(%s, dest) WHERE id=%s",
               (status, json.dumps(item["steps"], ensure_ascii=False)[:60000], dest, item["id"]))


def _counts(iid):
    _db().exec("UPDATE zf_import SET done_n=(SELECT COUNT(*) FROM zf_import_item WHERE import_id=%s AND status='done'), "
               "bad_n=(SELECT COUNT(*) FROM zf_import_item WHERE import_id=%s AND status IN "
               "('blocked','infected','missing','failed')) WHERE id=%s", (iid, iid, iid))


def _run(r):
    iid = r["id"]
    o = json.loads(r["options"] or "{}")
    sources = json.loads(r["sources"] or "[]")
    root = ctx.share_root()
    target_dir = os.path.join(root, *[x for x in r["target"].split("/") if x])
    # 來源還在嗎？（遠方的網路磁碟、隨身碟可能已經斷線）
    alive = [s for s in sources if os.path.exists(s)]
    if not alive:
        n = int(o.get("_retry") or 0) + 1
        o["_retry"] = n
        if n > RETRY_MAX:
            _db().exec("UPDATE zf_import SET status='failed', ended_at=NOW(), options=%s, message=%s WHERE id=%s",
                       (json.dumps(o, ensure_ascii=False), "來源一直找不到（已重試 %d 次），這一批停止" % RETRY_MAX, iid))
            ctx.event("匯入 %s 的來源一直找不到，已停止" % r["mark"], "error", "import")
            return
        _db().exec("UPDATE zf_import SET status='waiting', run_at=%s, options=%s, message=%s WHERE id=%s",
                   (_now() + datetime.timedelta(seconds=RETRY_SECS), json.dumps(o, ensure_ascii=False),
                    "來源不見了（網路磁碟或隨身碟中斷？）每分鐘重試，第 %d／%d 次；不需要了請用匯入標記 %s 取消"
                    % (n, RETRY_MAX, r["mark"]), iid))
        if n == 1:
            ctx.event("匯入 %s 的來源不見了，等待重新連線（可用標記取消）" % r["mark"], "warn", "import")
        return
    _db().exec("UPDATE zf_import SET status='running', started_at=COALESCE(started_at, NOW()), message='匯入中', "
               "options=%s WHERE id=%s", (json.dumps(dict(o, _retry=0), ensure_ascii=False), iid))
    opts = ctx.options()
    engines = tuple(opts.get("engines") or ("defender", "kicom", "builtin"))
    pre = o.get("pre_scan", True) and opts.get("scan_before_import", True)
    post = o.get("post_scan", True) and opts.get("scan_after_import", True)
    step_mode = bool(o.get("step"))
    chunk = 1 if step_mode else 20
    while True:
        st = _status(iid)
        if st != "running":                                  # 使用者暫停或取消
            return
        rows = _db().rows("SELECT * FROM zf_import_item WHERE import_id=%s AND status='pending' ORDER BY id LIMIT %s",
                          (iid, chunk))
        if not rows:
            break
        for it in rows:
            try:
                it["steps"] = json.loads(it["steps"] or "[]")
            except ValueError:
                it["steps"] = []
        _do_chunk(r, rows, target_dir, pre, post, engines, o.get("conflict", "rename"), opts)
        _counts(iid)
        if step_mode:
            done = _db().value("SELECT COUNT(*) FROM zf_import_item WHERE import_id=%s AND status<>'pending'", (iid,))
            left = _db().value("SELECT COUNT(*) FROM zf_import_item WHERE import_id=%s AND status='pending'", (iid,))
            if left:
                _db().exec("UPDATE zf_import SET status='paused', message=%s WHERE id=%s AND status='running'",
                           ("逐步模式：已完成 %d 個、還有 %d 個，看完結果按「下一步」繼續" % (done, left), iid))
                return
    _counts(iid)
    x = _db().row("SELECT * FROM zf_import WHERE id=%s", (iid,))
    pend = _db().value("SELECT COUNT(*) FROM zf_import_item WHERE import_id=%s AND status='infected' "
                       "AND id IN (SELECT import_item FROM zf_scan_log WHERE decision='pending')", (iid,))
    status = "done" if not x["bad_n"] else ("partial" if x["done_n"] else "failed")
    msg = "完成：匯入 %d 個" % x["done_n"]
    if x["bad_n"]:
        msg += "，%d 個沒有匯入（病毒、來源消失或失敗）" % x["bad_n"]
    if pend:
        msg += "；%d 個匯入後發現病毒，等待您決定是否刪除" % pend
    _db().exec("UPDATE zf_import SET status=%s, ended_at=NOW(), message=%s WHERE id=%s", (status, msg, iid))
    ctx.event("匯入 %s %s" % (x["mark"], msg), "warn" if x["bad_n"] else "info", "import")


def _scan_files(files, engines, phase):
    """掃描一批檔案：少量逐檔用 Defender；多的話 Defender 掃所在資料夾（一次比較快），KicomAV 與內建規則逐檔。"""
    files = [f for f in files if os.path.isfile(f)]
    if not files:
        return dict(status="clean", threats=[], warnings=[], results=[])
    results = []
    if "defender" in engines and S.find_defender():
        targets = files if len(files) <= 6 else sorted({os.path.dirname(f) for f in files})
        for t in targets:
            results.append(S.defender_scan(t))
    if "kicom" in engines:
        results.append(S.kicom_scan(files))
    if "builtin" in engines:
        results.append(S.builtin_scan(files))
    threats, warns = [], []
    for x in results:
        threats += [dict(t, engine=x["engine"]) for t in x.get("threats", [])]
        warns += [dict(w, engine=x["engine"]) for w in x.get("warnings", [])]
    ok = [x for x in results if x["status"] != "error"]
    status = "infected" if threats else ("error" if not ok else ("suspicious" if warns else "clean"))
    return dict(status=status, threats=threats, warnings=warns, results=results, phase=phase)


def _do_chunk(r, rows, target_dir, pre, post, engines, conflict, opts):
    live = []
    for it in rows:
        locked = _av_locked(it["src"])
        if locked:
            _step(it, "檢查來源", False, "Windows 即時保護已鎖定這個檔案（判定為病毒）→ 不匯入")
            ctx.base(r["uid"]).scan_log("pre_import", it["src"], dict(status="infected", threats=[dict(
                name="Windows 即時保護攔截", file=it["src"])]), decision="blocked", import_item=it["id"], who=r["uid"])
            _save_item(it, "blocked")
            continue
        if not os.path.isfile(it["src"]):
            _step(it, "檢查來源", False, "來源檔案不見了（可能已被移走或網路中斷）")
            _save_item(it, "missing")
            continue
        _step(it, "檢查來源", True, "找到來源檔（%s）" % _fmt(it["size"]))
        live.append(it)
    if not live:
        return
    # ① 匯入前掃毒
    if pre:
        for it in live:
            _save_item(it, "scanning")
        res = _scan_files([it["src"] for it in live], engines, "pre_import")
        keep = []
        for it in live:
            mine = uploads._of(res, it["src"])
            st = mine["status"]
            if not os.path.isfile(it["src"]):
                st = "infected"
                mine["threats"] = [dict(name="Windows 即時保護攔截並移除了來源檔", file=it["src"])]
            if st == "infected" or (st == "suspicious" and opts.get("block_suspicious")):
                names = "、".join(t["name"] for t in (mine["threats"] or mine["warnings"]))
                _step(it, "匯入前掃毒", False, "發現：%s → 不匯入" % names)
                ctx.base(r["uid"]).scan_log("pre_import", it["src"], mine, decision="blocked", import_item=it["id"],
                                            who=r["uid"])
                _save_item(it, "blocked")
                ctx.event("匯入 %s：%s 匯入前發現病毒，已擋下" % (r["mark"], os.path.basename(it["src"])), "warn", "scan")
            else:
                _step(it, "匯入前掃毒", True, {"clean": "沒有發現問題", "suspicious": "可疑但放行：" + (
                    mine["warnings"][0]["name"] if mine["warnings"] else ""), "error": "掃毒引擎無法使用，未檢查"}[st])
                keep.append(it)
        live = keep
    else:
        for it in live:
            _step(it, "匯入前掃毒", True, "這一批設定為不掃毒")
    # ② 複製進分享區（匯入點已轉到別台時：送過去，由那一台掃毒後放進它的分享區）
    fwd = json.loads(r["options"] or "{}").get("forward_to")
    if fwd and live:
        _forward(r, live, fwd)
        return
    copied = []
    for it in live:
        if _status(r["id"]) != "running":
            _save_item(it, "pending")
            continue
        _save_item(it, "copying")
        dst = os.path.join(target_dir, *it["rel"].split("/"))
        try:
            if os.path.exists(dst):
                if conflict == "skip":
                    _step(it, "複製", True, "分享區已有同名檔案，依設定略過")
                    _save_item(it, "skipped", dst)
                    continue
                if conflict == "rename":
                    dst = policy.unique_path(dst)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".zfpart"
            t0 = time.time()
            shutil.copyfile(it["src"], tmp)
            os.replace(tmp, dst)
            _step(it, "複製", True, "已放到 %s（%.1f 秒）" % (policy.rel(dst), time.time() - t0))
            ctx.base(r["uid"]).transfer("匯入:" + r["mark"], "本機", "upload", policy.rel(dst), it["size"],
                                        time.time() - t0, "ok", "匯入排程", "import")
            it["dest"] = dst
            copied.append(it)
        except Exception as e:
            try:
                os.remove(dst + ".zfpart")
            except OSError:
                pass
            if not os.path.exists(it["src"]):
                _step(it, "複製", False, "複製時來源消失（網路中斷？）")
                _save_item(it, "missing")
            elif _av_locked(it["src"]):
                _step(it, "複製", False, "Windows 即時保護攔截（判定為病毒）→ 不匯入")
                _save_item(it, "blocked")
            else:
                _step(it, "複製", False, "複製失敗：%s" % e)
                _save_item(it, "failed")
    # ③ 匯入後再掃一次
    if post and copied:
        for it in copied:
            _save_item(it, "checking", it["dest"])
        res = _scan_files([it["dest"] for it in copied], engines, "post_import")
        for it in copied:
            mine = uploads._of(res, it["dest"])
            st = mine["status"]
            if not os.path.isfile(it["dest"]):
                st = "infected"
                mine["threats"] = [dict(name="Windows 即時保護攔截並移除", file=it["dest"])]
            if st == "infected" or (st == "suspicious" and opts.get("block_suspicious")):
                names = "、".join(t["name"] for t in (mine["threats"] or mine["warnings"]))
                uploads.hold_infected(it["dest"], it["dest"], mine, "post_import", r["uid"], import_item=it["id"])
                _step(it, "匯入後掃毒", False, "發現：%s → 已移到隔離區，等待您決定是否刪除" % names)
                _save_item(it, "infected")
                ctx.event("匯入 %s：%s 匯入後發現病毒，請決定是否刪除" % (r["mark"], os.path.basename(it["dest"])), "warn", "scan")
            else:
                _step(it, "匯入後掃毒", True, "沒有發現問題" if st != "error" else "掃毒引擎無法使用，未檢查")
                _save_item(it, "done", it["dest"])
    else:
        for it in copied:
            _step(it, "匯入後掃毒", True, "這一批設定為不再掃描")
            _save_item(it, "done", it["dest"])


def _forward(r, live, pid):
    from . import peers
    name = json.loads(r["options"] or "{}").get("forward_name") or pid
    sent = {}
    for it in live:
        if _status(r["id"]) != "running":
            _save_item(it, "pending")
            continue
        _save_item(it, "copying")
        rel = "/".join([x for x in r["target"].split("/") if x] + it["rel"].split("/"))
        t0 = time.time()
        try:
            tid = peers.send_file(pid, it["src"], rel)
            _step(it, "複製", True, "↪ 已送到「%s」（%.1f 秒）" % (name, time.time() - t0))
            ctx.base(r["uid"]).transfer("匯入:" + r["mark"], "本機", "upload", "→%s:/%s" % (name, rel), it["size"],
                                        time.time() - t0, "ok", "匯入點已轉到「%s」" % name, "peer")
            sent[tid] = it
        except Exception as e:
            _step(it, "複製", False, "送到「%s」失敗：%s" % (name, e))
            _save_item(it, "failed")
    if not sent:
        return
    for it in sent.values():
        _save_item(it, "checking")
    res = peers.wait_results(pid, list(sent))
    for tid, it in sent.items():
        st, note = res.get(tid, ("timeout", ""))
        if st == "ok":
            _step(it, "匯入後掃毒", True, "「%s」掃毒沒有問題，已放進它的分享區" % name)
            _save_item(it, "done", "%s:/%s" % (name, it["rel"]))
        elif st == "timeout":
            _step(it, "匯入後掃毒", True, "「%s」還在掃毒，結果請看它的觀測視窗" % name)
            _save_item(it, "done", "%s:/%s" % (name, it["rel"]))
        else:
            _step(it, "匯入後掃毒", False, "「%s」掃毒發現問題：%s" % (name, note))
            _save_item(it, "infected")


def _av_locked(p):
    """防毒即時保護鎖住的檔案：Python 開檔會得到 errno 22／winerror 225（看得到檔案卻讀不了）。"""
    if not os.path.isfile(p):
        return False
    try:
        with open(p, "rb") as f:
            f.read(1)
        return False
    except OSError as e:
        return getattr(e, "winerror", 0) == 225 or getattr(e, "errno", 0) == 22


def _fmt(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" if u == "B" else "%.1f %s") % (n, u)
        n /= 1024
