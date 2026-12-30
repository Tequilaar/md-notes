#!/bin/bash
# 在已提交的源码上打包。只把 git 里的归档放入镜像，绝不打包本机的安装目录。
set -euo pipefail
outdir=${1:-"$HOME/Downloads"}
outdir=$(cd "$outdir" && pwd -P)
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain -- .)" ] || { echo "请先核对并提交工作区的改动。" >&2; exit 1; }
rev=$(git rev-parse HEAD)
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
export COPYFILE_DISABLE=1
mkdir "$work/src" "$work/disk"
git archive --format=tar "$rev" | gzip -n > "$work/source.tar.gz"
tar -xzf "$work/source.tar.gz" -C "$work/src"
cd "$work/src"
version=$(sed -n 's/^VERSION = "\([0-9A-Za-z.]*\)".*/\1/p' mdnote_core.py)
test -n "$version"
output="$outdir/MD-Notes-$version.dmg"
if [ -e "$output" ] || [ -L "$output" ]; then echo "已存在，未覆盖 $output" >&2; exit 1; fi
bundle="$work/disk/安装 MD 批注.app"
bin="$bundle/Contents/MacOS"
res="$bundle/Contents/Resources"
mkdir -p "$bin" "$res"
mv "$work/source.tar.gz" "$res/"
for arch in arm64 x86_64; do
    swiftc -O -swift-version 5 -target "$arch-apple-macos14.0" \
        packaging/Install.swift packaging/main.swift -o "$work/$arch"
done
lipo -create "$work/arm64" "$work/x86_64" -output "$bin/Installer"
cat > "$bundle/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Installer</string>
<key>CFBundleName</key><string>安装 MD 批注</string>
<key>CFBundleIdentifier</key><string>local.md-notes.installer</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$version</string>
<key>CFBundleVersion</key><string>$version</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
</dict></plist>
PLIST
plutil -lint -s "$bundle/Contents/Info.plist"
icons="$work/AppIcon.iconset"
mkdir "$icons"
swift app/make-icon.swift "$work/icon.png"
for n in 16 32 128 256 512; do
    sips -z "$n" "$n" "$work/icon.png" --out "$icons/icon_${n}x${n}.png" >/dev/null
    sips -z "$((n*2))" "$((n*2))" "$work/icon.png" --out "$icons/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$icons" -o "$res/AppIcon.icns"
codesign --force --sign - --timestamp=none "$bundle"
codesign --verify --strict --deep "$bundle"
cat > "$work/disk/安装说明.txt" <<INFO
MD 批注 $version  ·  macOS 14 及以上  ·  Apple 芯片和 Intel

1. 先保存并退出旧版。双击镜像里的「安装 MD 批注」，确认后才会安装。
2. 安装完成后推出镜像，从「应用程序」打开「MD 批注」。
3. 首页可直接试用新手导览。读笔记时从「更多」也能打开导览。

安装器会用随附的源码在本机运行 install.sh。需要 Apple 命令行开发者工具
（含 swiftc 与 Python 3.9 或以上版本），并需要能够写入「应用程序」。
如果缺少开发者工具，在终端运行 xcode-select --install，装好后再打开安装器。
安装器使用本地临时签名，未经 Apple 公证。若系统拦截，请先核对来源。
也可以在项目源码中运行 ./install.sh 安装。

更新会保留笔记与批注。若要退回，先在终端查看已安装的版本和回退点
~/.local/lib/md-notes/current/install.sh status
确认后运行
~/.local/lib/md-notes/current/install.sh rollback

源码提交 $rev
INFO
hdiutil create -quiet -fs HFS+ -format UDZO -volname "MD 批注 $version" \
    -srcfolder "$work/disk" "$work/image.dmg"
hdiutil verify -quiet "$work/image.dmg"
cp -n "$work/image.dmg" "$output"
cmp "$work/image.dmg" "$output"
shasum -a 256 "$output"
