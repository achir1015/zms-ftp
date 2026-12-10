#!/bin/bash
# 建置 macOS 版：dist-mac/資料助秘FTP伺服器.app 與 dist-mac/ZMSFtp-<版本>-mac.dmg
# 用法（在 Mac 上）：bash tools/build_macos.sh   （要簽章＋公證時，從 tools/mac_in_terminal.sh 在終端機視窗執行）
# 需要：.venv（requirements.txt＋pyinstaller）、packaging/mariadb-mac（可從其他資料助秘系統複製）
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
PY=.venv/bin/python
export SSL_CERT_FILE="$($PY -c 'import certifi; print(certifi.where())')"
VER=$($PY -c "import zf; print(zf.APP_VERSION)")
NAME="資料助秘FTP伺服器"
APPID="ZMSFtp"
BUNDLE_ID="com.achir.zmsftp"
echo "== 版本 $VER"

[ -x packaging/mariadb-mac/bin/mariadbd ] || { echo "缺少 packaging/mariadb-mac（可從 zms-flipbook 複製）"; exit 1; }
rm -rf build-mac dist-mac build/pyi-mac
mkdir -p build-mac dist-mac

echo "== 網頁（和線上版同一份）"
$PY -c "import sys; sys.path.insert(0, 'tools'); import build_windows as b; b.make_site('build/site')"

# 圖示 PNG → icns
SET=build-mac/icon.iconset; mkdir -p "$SET"
for s in 16 32 128 256 512; do
  sips -z $s $s icons/icon-512.png --out "$SET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) icons/icon-512.png --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$SET" -o build-mac/icon.icns

echo "== PyInstaller（ZMSFtp.spec：ZMSFtp＋ZMSFtpMCP）"
$PY -m PyInstaller ZMSFtp.spec --noconfirm --clean --distpath dist-mac --workpath build/pyi-mac

APP=dist-mac/$APPID.app
[ -d "$APP" ] || { echo "找不到 $APP"; ls dist-mac; exit 1; }

echo "== 內附 MariaDB"
cp -R packaging/mariadb-mac "$APP/Contents/Resources/mariadb"

PL="$APP/Contents/Info.plist"
pb() { /usr/libexec/PlistBuddy -c "$1" "$PL" 2>/dev/null || true; }
pb "Delete :CFBundleDisplayName"; pb "Add :CFBundleDisplayName string $NAME"
pb "Set :CFBundleName $NAME"
pb "Set :CFBundleShortVersionString $VER"; pb "Set :CFBundleVersion $VER"
pb "Delete :LSMinimumSystemVersion"; pb "Add :LSMinimumSystemVersion string 12.0"
pb "Delete :LSApplicationCategoryType"; pb "Add :LSApplicationCategoryType string public.app-category.utilities"
pb "Delete :NSHumanReadableCopyright"; pb "Add :NSHumanReadableCopyright string 開發：吳玉柱 先生 與 Claude AI Opus 5.5"
pb "Delete :NSAppleEventsUsageDescription"; pb "Add :NSAppleEventsUsageDescription string 在桌面建立本程式的替身、打開小柯機器人FTP助手"
pb "Delete :NSLocalNetworkUsageDescription"; pb "Add :NSLocalNetworkUsageDescription string 讓同一個網路的電腦和手機連到 FTP 伺服器與網頁分享"
pb "Delete :NSHighResolutionCapable"; pb "Add :NSHighResolutionCapable bool true"

FINAL="dist-mac/$NAME.app"
rm -rf "$FINAL"; mv "$APP" "$FINAL"
SIGN_KC="$HOME/Library/Keychains/zms-signing.keychain-db"
if [ -f "$SIGN_KC" ] && [ -f "$HOME/Developer/zms-signing/kc.pass" ]; then
  security unlock-keychain -p "$(cat "$HOME/Developer/zms-signing/kc.pass")" "$SIGN_KC"
fi
IDENT=$(security find-identity -v -p codesigning | grep -o '"Developer ID Application: [^"]*"' | head -1 | tr -d '"' || true)
if [ -n "$IDENT" ]; then
  echo "== 簽章（${IDENT}）"
  ENT=packaging/mac-entitlements.plist
  find "$FINAL/Contents" -type f \( -name "*.dylib" -o -name "*.so" \) -print0 |
    xargs -0 -I{} codesign --force --timestamp --options runtime -s "$IDENT" "{}"
  find "$FINAL/Contents/Resources" "$FINAL/Contents/Frameworks" -type f -perm +111 ! -name "*.dylib" ! -name "*.so" -print0 |
    while IFS= read -r -d '' f; do
      if file -b "$f" | grep -q Mach-O; then codesign --force --timestamp --options runtime --entitlements "$ENT" -s "$IDENT" "$f"; fi
    done
  codesign --force --timestamp --options runtime --entitlements "$ENT" -s "$IDENT" "$FINAL/Contents/MacOS/ZMSFtpMCP"
  codesign --force --timestamp --options runtime --entitlements "$ENT" -s "$IDENT" "$FINAL/Contents/MacOS/$APPID"
  codesign --force --timestamp --options runtime --entitlements "$ENT" -s "$IDENT" "$FINAL"
else
  echo "== 簽章（ad-hoc；找不到 Developer ID 憑證）"
  codesign --force --deep -s - "$FINAL"
fi
codesign --verify --deep --strict "$FINAL" && echo "簽章 OK"

NOTARY="${NOTARY_PROFILE:-zms-notary}"
notarize() {
  xcrun notarytool submit "$1" --keychain-profile "$NOTARY" --wait --timeout 90m | tee build-mac/notary.txt
  grep -q "status: Accepted" build-mac/notary.txt || {
    ID=$(grep -m1 "  id:" build-mac/notary.txt | awk '{print $2}')
    [ -n "$ID" ] && xcrun notarytool log "$ID" --keychain-profile "$NOTARY" || true
    echo "公證失敗"; exit 1; }
}
CAN_NOTARIZE=""
if [ -n "$IDENT" ] && [ -z "${SKIP_NOTARY:-}" ]; then
  for i in 1 2 3; do
    if xcrun notarytool history --keychain-profile "$NOTARY" >build-mac/notary-check.txt 2>&1; then CAN_NOTARIZE=1; break; fi
    echo "公證設定檢查失敗（第 $i 次）：$(tail -2 build-mac/notary-check.txt)"; sleep 10
  done
fi
if [ -n "$CAN_NOTARIZE" ]; then
  echo "== 公證 App"
  ditto -c -k --keepParent "$FINAL" build-mac/app.zip
  notarize build-mac/app.zip
  xcrun stapler staple "$FINAL"
fi

echo "== DMG"
STAGE=build-mac/dmg; rm -rf "$STAGE"; mkdir -p "$STAGE"
ditto "$FINAL" "$STAGE/$NAME.app"
ln -s /Applications "$STAGE/應用程式"
SIZE_MB=$(( $(du -sm "$STAGE" | cut -f1) + 80 ))
DMG="dist-mac/$APPID-$VER-mac.dmg"
rm -f "$DMG"
for i in 1 2 3; do
  hdiutil create -volname "$NAME $VER" -srcfolder "$STAGE" -ov -format UDZO -size ${SIZE_MB}m "$DMG" && break
  echo "hdiutil 重試 $i"; sleep 5
done
if [ -n "$IDENT" ]; then codesign --force --timestamp -s "$IDENT" "$DMG"; fi
if [ -n "$CAN_NOTARIZE" ]; then
  echo "== 公證 DMG"
  notarize "$DMG"
  xcrun stapler staple "$DMG"
  spctl -a -vv -t install "$DMG" 2>&1 | head -3
  spctl -a -vv "$FINAL" 2>&1 | head -3
fi
shasum -a 256 "$DMG"
du -h "$DMG"
echo "BUILD_DONE"
