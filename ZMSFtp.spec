# -*- mode: python ; coding: utf-8 -*-
# 資料助秘FTP伺服器：兩個執行檔共用一個資料夾
#   ZMSFtp.exe     — 視窗程式（FTP 伺服器、網頁分享、觀測視窗）
#   ZMSFtpMCP.exe  — FTP MCP 伺服器（主控台程式，給 Claude 等 AI 助理用 stdio 連線）
# 建置：python tools\build_windows.py（會先準備 build/site、build/version.txt）
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

MAC = sys.platform == 'darwin'

datas = [('build/site', 'site')]
binaries = []
hiddenimports = ['pymysql', 'certifi', 'pyftpdlib', 'qrcode', 'qrcode.image.svg'] + collect_submodules('PIL') + collect_submodules('pyftpdlib')
for pkg in (('webview', 'kicomav') if MAC else ('webview', 'clr_loader', 'pythonnet', 'kicomav')):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
datas += collect_data_files('certifi')
EXCL = ['tkinter', 'test', 'matplotlib', 'IPython', 'numpy']
WINOPT = dict(icon=['build-mac/icon.icns']) if MAC else dict(version='build/version.txt', icon=['packaging/icon.ico'])

a = Analysis(['main.py'], pathex=[], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=EXCL, noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ZMSFtp', debug=False, bootloader_ignore_signals=False,
          strip=False, upx=False, console=False, disable_windowed_traceback=False, argv_emulation=False, target_arch=None,
          codesign_identity=None, entitlements_file=None, **WINOPT)

m = Analysis(['mcp_main.py'], pathex=[], binaries=[], datas=[], hiddenimports=[], hookspath=[], hooksconfig={},
             runtime_hooks=[], excludes=EXCL + ['webview', 'pymysql', 'PIL', 'kicomav', 'pyftpdlib', 'qrcode'], noarchive=False, optimize=0)
mpyz = PYZ(m.pure)
mexe = EXE(mpyz, m.scripts, [], exclude_binaries=True, name='ZMSFtpMCP', debug=False, bootloader_ignore_signals=False,
           strip=False, upx=False, console=True, disable_windowed_traceback=False, argv_emulation=False, target_arch=None,
           codesign_identity=None, entitlements_file=None, **WINOPT)

coll = COLLECT(exe, a.binaries, a.datas, mexe, m.binaries, m.datas, strip=False, upx=False, upx_exclude=[], name='ZMSFtp')

if MAC:
    app = BUNDLE(coll, name='ZMSFtp.app', icon='build-mac/icon.icns', bundle_identifier='com.achir.zmsftp')
