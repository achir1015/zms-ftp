"""病毒與駭客木馬偵測：壓縮前、解壓縮前、解壓縮後都可以檢查。

三個引擎一起用（任一個發現就算有問題）：
1. Microsoft Defender（Windows 內建，病毒碼每天自動更新）：MpCmdRun.exe -Scan -ScanType 3，只回報、不自動處理。
2. KicomAV（開源防毒引擎，MIT 授權，github.com/hanul93/kicomav）：可掃壓縮包內層、Office 巨集、PE、腳本。
   病毒碼在「防毒中心 → 更新 KicomAV 病毒碼」下載到資料夾（kicomav-db）。
3. 內建規則：EICAR 測試碼、偽裝副檔名（照片.jpg.exe）、檔名反轉字元（RLO）、Office 巨集、自動執行檔
   （這些列為「可疑」提醒，不一定是病毒）。

結果：clean 乾淨、suspicious 可疑（提醒）、infected 發現病毒（擋下）、error 無法檢查。
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
EXEC_EXT = {".exe", ".scr", ".com", ".pif", ".bat", ".cmd", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta",
            ".ps1", ".lnk", ".msi", ".jar", ".cpl", ".reg", ".dll", ".sys", ".msc", ".gadget", ".application"}
DOC_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".jpg", ".jpeg", ".png", ".gif", ".txt",
           ".mp3", ".mp4", ".avi", ".zip", ".rar", ".7z", ".html", ".htm", ".csv", ".rtf", ".odt"}
MACRO_EXT = {".docm", ".xlsm", ".pptm", ".dotm", ".xltm", ".xlam", ".ppam"}


def _data_dir():
    from .settings import data_dir
    return data_dir()


# ====================================================================== Microsoft Defender
def find_defender():
    if os.name != "nt":
        return ""
    plat = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Microsoft", "Windows Defender", "Platform")
    cands = sorted(glob.glob(os.path.join(plat, "*", "MpCmdRun.exe")), reverse=True)
    cands.append(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Windows Defender", "MpCmdRun.exe"))
    return next((c for c in cands if os.path.isfile(c)), "")


def defender_scan(path, timeout=1800):
    """回傳 dict(engine, status, threats=[{name, file}], message)。"""
    exe = find_defender()
    if not exe:
        return dict(engine="Defender", status="error", threats=[], message="這台電腦沒有 Microsoft Defender")
    try:
        r = subprocess.run([exe, "-Scan", "-ScanType", "3", "-File", os.path.abspath(path), "-DisableRemediation"],
                           capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return dict(engine="Defender", status="error", threats=[], message="Defender 掃描逾時")
    out = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    if r.returncode == 0:
        return dict(engine="Defender", status="clean", threats=[], message="沒有發現威脅")
    threats = []
    cur = None
    for line in out.splitlines():
        m = re.match(r"\s*Threat\s*:\s*(.+)", line)
        if m:
            cur = dict(name=m.group(1).strip(), file="")
            threats.append(cur)
            continue
        m = re.match(r"\s*(?:file|containerfile)\s*:\s*(.+)", line, re.I)
        if m and cur is not None and not cur["file"]:
            cur["file"] = m.group(1).strip()
    if r.returncode == 2 or threats:
        return dict(engine="Defender", status="infected", threats=threats or [dict(name="（未知威脅）", file=path)],
                    message="發現 %d 個威脅" % max(1, len(threats)))
    msg = out.strip().splitlines()[-1] if out.strip() else "代碼 %d" % r.returncode
    if "0x800106ba" in out or "disabled" in out.lower():
        msg = "Microsoft Defender 已停用（可能裝了其他防毒軟體）"
    return dict(engine="Defender", status="error", threats=[], message="Defender 無法掃描：" + msg)


# ====================================================================== KicomAV
_kicom = {"ok": None, "err": ""}


def kicom_rules_dir():
    d = os.path.join(_data_dir(), "kicomav-db")
    os.makedirs(d, exist_ok=True)
    return d


def _kicom_env():
    os.environ["KICOMAV_SUPPRESS_WARNINGS"] = "1"
    os.environ["SYSTEM_RULES_BASE"] = kicom_rules_dir()


def kicom_available():
    if _kicom["ok"] is None:
        try:
            _kicom_env()
            import kicomav  # noqa: F401
            _kicom["ok"] = True
        except Exception as e:
            _kicom["ok"], _kicom["err"] = False, str(e)
    return _kicom["ok"]


def kicom_scan(paths):
    """paths：檔案清單。回傳 dict(engine, status, threats, message)。"""
    if not kicom_available():
        return dict(engine="KicomAV", status="error", threats=[], message="KicomAV 無法載入：" + _kicom["err"])
    import kicomav
    threats, errors = [], 0
    try:
        with kicomav.Scanner() as s:
            for p in paths:
                try:
                    r = s.scan_file(p)
                except Exception:
                    errors += 1
                    continue
                if r.infected:
                    threats.append(dict(name=r.malware_name or "（未知）", file=p))
                elif r.error:
                    errors += 1
    except Exception as e:
        return dict(engine="KicomAV", status="error", threats=[], message="KicomAV 掃描失敗：%s" % e)
    if threats:
        return dict(engine="KicomAV", status="infected", threats=threats, message="發現 %d 個威脅" % len(threats))
    return dict(engine="KicomAV", status="clean", threats=[], message="沒有發現威脅（%d 個檔案）" % len(paths)
                + ("，%d 個無法讀取" % errors if errors else ""))


def kicom_update():
    """下載 KicomAV 病毒碼（從 KicomAV 官方病毒碼庫 github.com/hanul93/kicomav-db）。"""
    if not kicom_available():
        raise RuntimeError("KicomAV 無法載入：" + _kicom["err"])
    from kicomav.kavcore import k2updater
    r = k2updater.update_signatures(rules_path=kicom_rules_dir())
    errs = list(getattr(r, "errors", []) or [])
    files = list(getattr(r, "updated_files", []) or [])
    if errs and not files:
        raise RuntimeError("病毒碼更新失敗：" + "；".join(map(str, errs))[:300])
    return dict(updated=len(files), errors=errs)


def kicom_db_info():
    d = kicom_rules_dir()
    n, newest = 0, 0
    for root, _, files in os.walk(d):
        for f in files:
            n += 1
            newest = max(newest, os.path.getmtime(os.path.join(root, f)))
    return dict(files=n, updated=time.strftime("%Y-%m-%d %H:%M", time.localtime(newest)) if newest else "")


# ====================================================================== 內建規則
def name_risks(name):
    """依檔名判斷的風險（可疑，不一定是病毒）。"""
    out = []
    base = os.path.basename(name.replace("\\", "/").rstrip("/"))
    low = base.lower()
    if "\u202e" in base or "\u202d" in base:
        out.append("檔名含反轉字元（常用來把 exe 偽裝成文件）")
    parts = low.split(".")
    if len(parts) >= 3 and "." + parts[-1] in EXEC_EXT and "." + parts[-2] in DOC_EXT:
        out.append("偽裝副檔名（看起來像 .%s，其實是 .%s 程式）" % (parts[-2], parts[-1]))
    elif re.search(r"\s{5,}\.\w+$", base):
        out.append("檔名用很多空白隱藏真正的副檔名")
    if low == "autorun.inf":
        out.append("自動執行設定檔（隨身碟病毒常見）")
    ext = os.path.splitext(low)[1]
    if ext in MACRO_EXT:
        out.append("含巨集的 Office 檔（開啟前請確認來源）")
    return out


def content_risks(path, limit=4 * 1024 * 1024):
    out = []
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(min(size, limit))
    except Exception:
        return out
    if EICAR in head:
        out.append(("infected", "EICAR-Test-File（防毒測試檔，不是真的病毒）"))
    low = path.lower()
    if low.endswith((".docx", ".xlsx", ".pptx")) and head[:2] == b"PK":
        try:
            with zipfile.ZipFile(path) as z:
                if any(n.lower().endswith("vbaproject.bin") for n in z.namelist()):
                    out.append(("suspicious", "檔案裡藏有巨集程式（副檔名卻不是含巨集的格式）"))
        except Exception:
            pass
    if head[:2] == b"MZ" and os.path.splitext(low)[1] in DOC_EXT:
        out.append(("suspicious", "副檔名是文件或圖片，內容卻是 Windows 程式"))
    return out


def builtin_scan(paths):
    threats, warns = [], []
    for p in paths:
        for w in name_risks(p):
            warns.append(dict(name=w, file=p))
        for level, w in content_risks(p):
            (threats if level == "infected" else warns).append(dict(name=w, file=p))
    status = "infected" if threats else ("suspicious" if warns else "clean")
    return dict(engine="內建規則", status=status, threats=threats, warnings=warns,
                message="發現 %d 個威脅、%d 個可疑" % (len(threats), len(warns)) if threats or warns else "沒有發現問題")


def entry_risks(entries):
    """解壓縮前看包內清單：偽裝副檔名、程式檔、巢狀壓縮檔。"""
    warns = []
    for e in entries:
        if e.get("dir"):
            continue
        for w in name_risks(e["name"]):
            warns.append(dict(name=w, file=e["name"]))
    return warns


# ====================================================================== 整合
def _files_of(paths, max_files=20000):
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, files in os.walk(p):
                for f in files:
                    out.append(os.path.join(root, f))
                    if len(out) >= max_files:
                        return out
        elif os.path.isfile(p):
            out.append(p)
    return out


def scan(paths, engines=("defender", "kicom", "builtin"), entries=None, phase="manual"):
    """掃描檔案或資料夾。回傳 dict(status, results=[各引擎], threats, warnings, files)。
    entries：解壓縮前的包內清單（用來檢查偽裝檔名）。"""
    paths = [os.path.abspath(p) for p in paths if p and os.path.exists(p)]
    files = _files_of(paths)
    results = []
    if "defender" in engines and find_defender():
        for p in paths:                               # Defender 可以直接掃資料夾
            results.append(defender_scan(p))
    if "kicom" in engines:
        results.append(kicom_scan(files))
    if "builtin" in engines:
        results.append(builtin_scan(files))
    threats, warns = [], []
    for r in results:
        threats += [dict(t, engine=r["engine"]) for t in r.get("threats", [])]
        warns += [dict(w, engine=r["engine"]) for w in r.get("warnings", [])]
    if entries:
        warns += [dict(w, engine="包內清單") for w in entry_risks(entries)]
    ok_engines = [r for r in results if r["status"] != "error"]
    if threats:
        status = "infected"
    elif not ok_engines:
        status = "error"
    elif warns:
        status = "suspicious"
    else:
        status = "clean"
    return dict(status=status, results=results, threats=_dedupe(threats), warnings=_dedupe(warns),
                files=len(files), phase=phase, at=time.strftime("%Y-%m-%d %H:%M:%S"))


def _dedupe(items):
    seen, out = set(), []
    for t in items:
        k = (t.get("name"), os.path.normcase(t.get("file", "")))
        if k in seen:
            continue
        seen.add(k)
        out.append(t)
    return out


def infected_files(result, base_paths=None):
    """掃描結果裡實際受影響的本機檔案（給「刪除／隔離」用）。"""
    files = []
    for t in result.get("threats", []):
        f = (t.get("file") or "").split("->")[0].strip()
        if f.lower().startswith("file:_"):
            f = f[6:]
        if f and os.path.isfile(f):
            files.append(os.path.abspath(f))
    return sorted(set(files))


# ====================================================================== 隔離區
def quarantine_dir():
    d = os.path.join(_data_dir(), "quarantine")
    os.makedirs(d, exist_ok=True)
    return d


def quarantine(path):
    """移到隔離區：內容做 XOR 編碼、改副檔名，不會被誤開執行；可以還原。"""
    name = "%d-%s.zcq" % (int(time.time() * 1000), os.path.basename(path))
    dst = os.path.join(quarantine_dir(), name)
    with open(path, "rb") as f, open(dst, "wb") as w:
        w.write(b"ZCQ1" + os.path.abspath(path).encode("utf-8") + b"\n")
        while True:
            c = f.read(1024 * 1024)
            if not c:
                break
            w.write(bytes(b ^ 0xA5 for b in c))
    os.remove(path)
    return dst


def restore(qpath):
    with open(qpath, "rb") as f:
        head = f.readline()
        if not head.startswith(b"ZCQ1"):
            raise RuntimeError("不是隔離區檔案")
        orig = head[4:].decode("utf-8").strip()
        os.makedirs(os.path.dirname(orig), exist_ok=True)
        dst = orig
        k = 2
        while os.path.exists(dst):
            b, e = os.path.splitext(orig)
            dst = "%s (%d)%s" % (b, k, e)
            k += 1
        with open(dst, "wb") as w:
            while True:
                c = f.read(1024 * 1024)
                if not c:
                    break
                w.write(bytes(b ^ 0xA5 for b in c))
    os.remove(qpath)
    return dst


def quarantine_list():
    out = []
    for fn in sorted(os.listdir(quarantine_dir()), reverse=True):
        p = os.path.join(quarantine_dir(), fn)
        try:
            with open(p, "rb") as f:
                orig = f.readline()[4:].decode("utf-8", "replace").strip()
        except Exception:
            orig = ""
        out.append(dict(id=fn, original=orig, size=os.path.getsize(p),
                        at=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(p)))))
    return out


def status():
    return dict(defender=bool(find_defender()), defender_path=find_defender(), kicom=kicom_available(),
                kicom_db=kicom_db_info() if kicom_available() else {}, platform=sys.platform)


def remove(paths):
    n = 0
    for p in paths:
        try:
            if os.path.isdir(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            n += 1
        except Exception:
            pass
    return n
