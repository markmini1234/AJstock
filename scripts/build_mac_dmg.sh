#!/usr/bin/env bash
# Build macOS 正乖离.app (with bundled TDX 8080 binary) and 正乖离.dmg installer.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ARCH="$(uname -m)"
APP_NAME="正乖离"
APP_BUNDLE="$ROOT/dist/${APP_NAME}.app"
DMG_NAME="${APP_NAME}-macOS-${ARCH}.dmg"
DMG_PATH="$ROOT/dist/${DMG_NAME}"
STAGE_DIR="$ROOT/build/dmg_stage"
TDX_DEST="$ROOT/packaging/bin/tdx_service"

echo "==> 1/5 检查并准备 TDX 8080 二进制"
mkdir -p "$ROOT/packaging/bin"
if [ -n "${TDX_SERVICE_BIN:-}" ] && [ -x "$TDX_SERVICE_BIN" ]; then
  if [ "$TDX_SERVICE_BIN" != "$TDX_DEST" ]; then
    cp -f "$TDX_SERVICE_BIN" "$TDX_DEST"
  fi
elif [ -x "$HOME/Downloads/retire50/data/tdx_service/tdx_service" ]; then
  cp -f "$HOME/Downloads/retire50/data/tdx_service/tdx_service" "$TDX_DEST"
elif [ -f "$HOME/Downloads/tdx/go.mod" ]; then
  echo "    未找到预编译 tdx_service，从 ~/Downloads/tdx 构建…"
  (cd "$HOME/Downloads/tdx" && GOPROXY="${GOPROXY:-https://goproxy.cn,direct}" go build -o "$TDX_DEST" ./example/HTTPServer)
else
  echo "✗ 找不到 tdx_service 二进制，请设置 TDX_SERVICE_BIN 环境变量" >&2
  exit 1
fi
chmod +x "$TDX_DEST"
echo "    已就绪: $TDX_DEST ($(du -h "$TDX_DEST" | awk '{print $1}'))"

echo "==> 2/5 生成 macOS 应用图标 AppIcon.icns"
python3 "$ROOT/scripts/make_app_icon.py"

echo "==> 3/5 PyInstaller 构建 ${APP_NAME}.app"
rm -rf "$ROOT/build" "$ROOT/dist"
pyinstaller --noconfirm --clean "$ROOT/packaging/positive_bias.spec"

echo "==> 4/5 Ad-hoc 签名 ${APP_NAME}.app"
codesign --force --deep --sign - "$APP_BUNDLE"

echo "==> 5/5 生成安装包 ${DMG_NAME}"
rm -rf "$STAGE_DIR" "$DMG_PATH"
mkdir -p "$STAGE_DIR"
cp -R "$APP_BUNDLE" "$STAGE_DIR/"
ln -s /Applications "$STAGE_DIR/Applications"
# hdiutil 在 CI 的 Intel runner 上偶发 "Resource busy"，清理残留挂载并重试
for attempt in 1 2 3 4 5; do
  for vol in /Volumes/"$APP_NAME"*; do
    [ -d "$vol" ] && hdiutil detach "$vol" -force >/dev/null 2>&1 || true
  done
  sync
  if hdiutil create \
      -volname "$APP_NAME" \
      -srcfolder "$STAGE_DIR" \
      -ov \
      -format UDZO \
      "$DMG_PATH"; then
    break
  fi
  if [ "$attempt" = "5" ]; then
    echo "✗ hdiutil create 连续 5 次失败" >&2
    exit 1
  fi
  echo "    hdiutil 第 ${attempt} 次失败，5 秒后重试…"
  sleep 5
done

rm -rf "$STAGE_DIR"
echo ""
echo "✓ 构建完成："
echo "  App: $APP_BUNDLE"
echo "  DMG: $DMG_PATH ($(du -h "$DMG_PATH" | awk '{print $1}'))"
