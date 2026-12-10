"""一鍵建置 Windows 安裝檔：
1. 檢查內附的 MariaDB（packaging/mariadb，不進 git，從其他資料助秘系統複製）
2. 產生圖示（不存在才產生）；網頁檔案複製到 build/site（和線上版同一份）
3. PyInstaller 依 ZMSFtp.spec 打包到 dist/ZMSFtp（ZMSFtp.exe＋ZMSFtpMCP.exe）
4. Inno Setup 產生 dist-installer/ZMSFtp-Setup-<版本>.exe

用法：.venv\\Scripts\\python tools\\build_windows.py
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from zf import APP_ID, APP_NAME, APP_VERSION, AUTHOR  # noqa: E402

ISCC = [os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe"]
PY = os.path.join(HERE, ".venv", "Scripts", "python.exe")
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
SITE_ITEMS = ["index.html", "manifest.webmanifest", "favicon.ico", "version.json", "css", "js", "icons",
              "assets", "share"]


def check_versions():
    """zf/__init__.py、js/version.js、version.json 的版本要一致。"""
    import json
    import re
    js = re.search(r"ZF_VERSION = '([\d.]+)'", open(os.path.join(HERE, "js", "version.js"), encoding="utf-8").read()).group(1)
    vj = json.load(open(os.path.join(HERE, "version.json"), encoding="utf-8"))["version"]
    sw = re.search(r"CACHE = 'zf-([\d.]+)'", open(os.path.join(HERE, "sw.js"), encoding="utf-8").read()).group(1)
    if not (APP_VERSION == js == vj == sw):
        raise SystemExit("版本號不一致：zf=%s js=%s version.json=%s sw.js=%s" % (APP_VERSION, js, vj, sw))


def make_site(site):
    """把網頁（和線上版同一份）複製到 site 資料夾：電腦版打包、手機版 App 都用這份。"""
    if not os.path.isdir(os.path.join(HERE, "assets", "voice")):
        print("提醒：還沒有語音教學的真人語音（tools/make_voice.py），教學會只顯示文字")
    shutil.rmtree(site, ignore_errors=True)
    os.makedirs(site)
    for item in SITE_ITEMS:
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(site, item), ignore=shutil.ignore_patterns("manifest.json", "*.map"))
        elif os.path.isfile(src):
            shutil.copy2(src, site)
    return site


def prepare():
    check_versions()
    if not os.path.isfile(os.path.join(HERE, "packaging", "mariadb", "bin", "mariadbd.exe")):
        raise SystemExit("缺少 packaging/mariadb（MariaDB 10.11 的 bin 與 share 最小檔案，可從其他資料助秘系統複製）")
    if not os.path.isfile(os.path.join(HERE, "packaging", "icon.ico")):
        subprocess.run([PY, "tools/make_icon.py"], cwd=HERE, check=True, env=ENV)
    make_site(os.path.join(HERE, "build", "site"))
    v = APP_VERSION.split(".") + ["0"] * 4
    nums = ", ".join(v[:4])
    vi = f"""VSVersionInfo(ffi=FixedFileInfo(filevers=({nums}), prodvers=({nums})),
  kids=[StringFileInfo([StringTable('040404B0', [StringStruct('CompanyName', '{AUTHOR}'),
  StringStruct('FileDescription', '{APP_NAME}'), StringStruct('FileVersion', '{APP_VERSION}'),
  StringStruct('ProductName', '{APP_NAME}'), StringStruct('ProductVersion', '{APP_VERSION}'),
  StringStruct('LegalCopyright', '© 2026 {AUTHOR}')])]), VarFileInfo([VarStruct('Translation', [1028, 1200])])])"""
    with open(os.path.join(HERE, "build", "version.txt"), "w", encoding="utf-8") as f:
        f.write(vi)


def pack():
    shutil.rmtree(os.path.join(HERE, "dist"), ignore_errors=True)
    subprocess.run([PY, "-m", "PyInstaller", "ZMSFtp.spec", "--noconfirm", "--clean", "--distpath", "dist",
                    "--workpath", "build/pyi"], cwd=HERE, check=True, env=ENV)
    shutil.copy2(os.path.join(HERE, "packaging", "helper.ico"), os.path.join(HERE, "dist", APP_ID, "helper.ico"))


def installer():
    iscc = next((p for p in ISCC if os.path.isfile(p)), None)
    if not iscc:
        raise SystemExit("找不到 Inno Setup 6（ISCC.exe）")
    tmp = tempfile.mkdtemp(prefix="zmsftp-iss-")     # 先編譯到暫存資料夾：直接寫常被防毒鎖檔
    subprocess.run([iscc, "/DAppVer=" + APP_VERSION, "/O" + tmp, os.path.join(HERE, "packaging", "installer.iss")],
                   check=True)
    name = "%s-Setup-%s.exe" % (APP_ID, APP_VERSION)
    out = os.path.join(HERE, "dist-installer", name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    shutil.move(os.path.join(tmp, name), out)
    shutil.rmtree(tmp, ignore_errors=True)
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print("完成：%s（%.1f MB）\nSHA256 %s" % (out, os.path.getsize(out) / 1e6, sha))


if __name__ == "__main__":
    prepare()
    pack()
    installer()
