"""Windows 檔案總管右鍵選單（只寫目前使用者 HKCU，不需要系統管理員權限）。兩組，各用自己的圖示：

* 「資料助秘FTP伺服器」（FTP 伺服器圖示）：匯入到 FTP 分享區（先掃毒）、排定時間匯入…、
  設為 FTP 分享區並啟動伺服器（資料夾）、病毒與木馬掃描
* 「小柯機器人FTP助手」（FTP 助手圖示）：開啟小柯機器人FTP助手（沒安裝時開下載頁）

Windows 11 的新右鍵選單要「顯示其他選項」（或 Shift＋右鍵）才看得到傳統選單項目；這是 Windows 對未封裝程式的限制。
"""
import glob
import os
import sys

from . import APP_ID

ROOT = r"Software\Classes"
SERVER_ITEMS = [
    ("01import", "匯入到 FTP 分享區（先掃毒）", "import"),
    ("02sched", "排定時間匯入…", "import_schedule"),
    ("03scan", "病毒與木馬掃描", "scan"),
]
FOLDER_ITEMS = SERVER_ITEMS + [("04share", "設為 FTP 分享區並啟動伺服器", "share_root")]
KEY_FILE = "ZMSFtp.File"
KEY_DIR = "ZMSFtp.Dir"
KEY_BG = "ZMSFtp.Background"


def command_base():
    """安裝版：程式本身；開發時：pythonw main.py。回傳 (指令, 伺服器圖示)。"""
    if getattr(sys, "frozen", False):
        return '"%s"' % sys.executable, sys.executable
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    icon = os.path.join(os.path.dirname(main), "packaging", "icon.ico")
    return '"%s" "%s"' % (w if os.path.isfile(w) else exe, main), icon


def helper_exe():
    """找「小柯機器人FTP助手」安裝在哪裡（沒裝回傳空字串）。"""
    if sys.platform == "darwin":
        for c in ("/Applications/小柯機器人FTP助手.app", os.path.expanduser("~/Applications/小柯機器人FTP助手.app"),
                  "/Applications/XiaokeFTP.app"):
            if os.path.isdir(c):
                return c
        return ""
    cands = [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "XiaokeFTP", "XiaokeFTP.exe"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "XiaokeFTP", "XiaokeFTP.exe"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "xiaoke-ftp", "XiaokeFTP.exe")]
    cands += glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "*", "XiaokeFTP.exe"))
    if os.name == "nt":
        try:
            import winreg
            for hive, path in ((winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                               (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall")):
                try:
                    k = winreg.OpenKey(hive, path)
                except OSError:
                    continue
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                        name = winreg.QueryValueEx(sk, "DisplayName")[0]
                        if "FTP助手" in name or "XiaokeFTP" in name:
                            loc = winreg.QueryValueEx(sk, "InstallLocation")[0]
                            cands.insert(0, os.path.join(loc, "XiaokeFTP.exe"))
                    except OSError:
                        pass
        except Exception:
            pass
    return next((c for c in cands if c and os.path.isfile(c)), "")


def open_helper():
    """打開小柯機器人FTP助手；沒裝回傳 False。"""
    import subprocess
    exe = helper_exe()
    if not exe:
        return False
    if sys.platform == "darwin":
        subprocess.Popen(["open", exe])
    else:
        subprocess.Popen([exe], creationflags=0x00000008 | 0x00000200 if os.name == "nt" else 0)
    return True


def helper_icon():
    exe = helper_exe()
    if exe:
        return exe + ",0"
    for c in (os.path.join(os.path.dirname(sys.executable), "helper.ico") if getattr(sys, "frozen", False) else "",
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packaging", "helper.ico")):
        if c and os.path.isfile(c):
            return c
    return ""


def _set(winreg, path, values):
    k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE)
    for name, val in values.items():
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
    winreg.CloseKey(k)


def _delete_tree(winreg, path):
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS)
    except OSError:
        return
    while True:
        try:
            sub = winreg.EnumKey(k, 0)
        except OSError:
            break
        _delete_tree(winreg, path + "\\" + sub)
    winreg.CloseKey(k)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except OSError:
        pass


TARGETS = [(r"*", KEY_FILE, "%1"), (r"Directory", KEY_DIR, "%1"), (r"Directory\Background", KEY_BG, "%V")]


def install():
    if os.name != "nt":
        raise RuntimeError("右鍵選單目前只支援 Windows")
    import winreg
    cmd, icon = command_base()
    hicon = helper_icon() or icon
    for key, items, arg in ((KEY_FILE, SERVER_ITEMS, "%1"), (KEY_DIR, FOLDER_ITEMS, "%1"), (KEY_BG, FOLDER_ITEMS, "%V")):
        _delete_tree(winreg, ROOT + "\\" + key)
        for sub, label, action in items:
            base = r"%s\%s\shell\%s" % (ROOT, key, sub)
            _set(winreg, base, {"MUIVerb": label, "Icon": icon})
            _set(winreg, base + r"\command", {"": '%s --shell %s "%s"' % (cmd, action, arg)})
    for cls, key, arg in TARGETS:
        _set(winreg, r"%s\%s\shell\%s" % (ROOT, cls, APP_ID),
             {"MUIVerb": "資料助秘FTP伺服器", "Icon": icon, "ExtendedSubCommandsKey": key})
        # 小柯機器人FTP助手：用它自己的圖示；有裝就直接開，沒裝就由伺服器程式開下載頁
        hb = r"%s\%s\shell\%sHelper" % (ROOT, cls, APP_ID)
        _set(winreg, hb, {"MUIVerb": "小柯機器人FTP助手", "Icon": hicon})
        _set(winreg, hb + r"\command", {"": '%s --shell helper "%s"' % (cmd, arg)})
    _notify()
    return True


def uninstall():
    if os.name != "nt":
        return False
    import winreg
    for cls, key, _ in TARGETS:
        _delete_tree(winreg, r"%s\%s\shell\%s" % (ROOT, cls, APP_ID))
        _delete_tree(winreg, r"%s\%s\shell\%sHelper" % (ROOT, cls, APP_ID))
        _delete_tree(winreg, ROOT + "\\" + key)
    _notify()
    return True


def installed():
    if os.name != "nt":
        return False
    import winreg
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"%s\%s\shell\01import\command" % (ROOT, KEY_FILE))
        val = winreg.QueryValue(k, "")
        winreg.CloseKey(k)
        return command_base()[0] in val
    except OSError:
        return False


def _notify():
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)     # SHCNE_ASSOCCHANGED
    except Exception:
        pass
