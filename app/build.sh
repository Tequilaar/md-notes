#!/bin/bash
# 构建「MD 批注.app」。不联网，没有第三方依赖。
#   app/build.sh             只构建，产物在 app/build.noindex/
#   app/build.sh install     构建并放到 /Applications，再把 mdnote 命令链接到 ~/.local/bin
#   app/build.sh uninstall   撤掉这两样（笔记、批注和 ~/.local/share/md-notes 都不动）
set -euo pipefail
cd "$(dirname "$0")"
B=build.noindex; NAME="MD 批注.app"; OUT="$B/$NAME"; DEST="/Applications/$NAME"; LINK="$HOME/.local/bin/mdnote"; SCRIPT="$(cd .. && pwd)/mdnote.py"
build() {
    rm -rf "$OUT"; mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
    swiftc -O -o "$OUT/Contents/MacOS/MDNotes" main.swift
    sed "s|@SCRIPT@|$SCRIPT|" Info.plist > "$OUT/Contents/Info.plist"; plutil -lint -s "$OUT/Contents/Info.plist"
    if [ ! -f $B/AppIcon.icns ] || [ make-icon.swift -nt $B/AppIcon.icns ]; then
        local s="$B/AppIcon.iconset"; rm -rf "$s"; mkdir -p "$s"; swift make-icon.swift $B/icon.png
        for x in 16 32 128 256 512; do sips -z $x $x $B/icon.png --out "$s/icon_${x}x${x}.png" >/dev/null; sips -z $((x*2)) $((x*2)) $B/icon.png --out "$s/icon_${x}x${x}@2x.png" >/dev/null; done
        iconutil -c icns "$s" -o $B/AppIcon.icns; rm -rf "$s"
    fi
    cp $B/AppIcon.icns "$OUT/Contents/Resources/"
    codesign --force --sign - --identifier local.md-notes "$OUT"; codesign --verify --strict "$OUT"; echo "构建好了：$OUT"
}
case "${1:-build}" in
    build) build ;;
    install) build
        if [ -e "$DEST" ]; then osascript -e 'quit app id "local.md-notes"' >/dev/null 2>&1 || true; sleep 1; rm -rf "$DEST"; fi
        ditto "$OUT" "$DEST"; mkdir -p "$(dirname "$LINK")"
        if [ -e "$LINK" ] && [ "$(readlink "$LINK")" != "$SCRIPT" ]; then echo "$LINK 已经被别的东西占用，没有动它" >&2; else ln -sf "$SCRIPT" "$LINK"; fi
        echo "装好了：$DEST，命令：$LINK" ;;
    uninstall) osascript -e 'quit app id "local.md-notes"' >/dev/null 2>&1 || true; rm -rf "$DEST"; [ "$(readlink "$LINK" 2>/dev/null)" = "$SCRIPT" ] && rm -f "$LINK"; echo "已撤掉" ;;
    *) echo "用法：app/build.sh [build|install|uninstall]" >&2; exit 1 ;;
esac
