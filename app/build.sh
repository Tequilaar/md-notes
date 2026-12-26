#!/bin/bash
# 构建「MD 批注.app」。不联网，没有第三方依赖。
#   app/build.sh             只构建，产物在 app/build.noindex/
#   app/build.sh install     构建并放到 /Applications，再把 mdnote 命令链接到 ~/.local/bin
#   app/build.sh uninstall   撤掉这两样（笔记、批注和 ~/.local/share/md-notes 都不动）
set -euo pipefail
cd "$(dirname "$0")"
B=build.noindex; NAME="MD 批注.app"; OUT="$B/$NAME"; DEST="/Applications/$NAME"; LINK="$HOME/.local/bin/mdnote"; SCRIPT="$(cd .. && pwd)/mdnote.py"
PREV="$HOME/Library/Application Support/local.md-notes/previous.zip"
build() {
    local version
    version=$(/opt/homebrew/bin/python3 -B -c 'import sys; sys.path.insert(0,".."); import mdnote_core; print(mdnote_core.VERSION)')
    rm -rf "$OUT"; mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
    swiftc -O -o "$OUT/Contents/MacOS/MDNotes" main.swift
    local info="$OUT/Contents/Info.plist"
    cp Info.plist "$info"
    plutil -replace CFBundleShortVersionString -string "$version" "$info"
    plutil -replace CFBundleVersion -string "$version" "$info"
    plutil -replace MDNoteScript -string "$SCRIPT" "$info"
    plutil -lint -s "$info"
    if [ ! -f $B/AppIcon.icns ] || [ make-icon.swift -nt $B/AppIcon.icns ]; then
        local s="$B/AppIcon.iconset"; rm -rf "$s"; mkdir -p "$s"; swift make-icon.swift $B/icon.png
        for x in 16 32 128 256 512; do sips -z $x $x $B/icon.png --out "$s/icon_${x}x${x}.png" >/dev/null; sips -z $((x*2)) $((x*2)) $B/icon.png --out "$s/icon_${x}x${x}@2x.png" >/dev/null; done
        iconutil -c icns "$s" -o $B/AppIcon.icns; rm -rf "$s"
    fi
    cp $B/AppIcon.icns "$OUT/Contents/Resources/"
    codesign --force --sign - --identifier local.md-notes "$OUT"; codesign --verify --strict "$OUT"; echo "构建好了：$OUT"
}
place_app() (
    set -e
    local source="$1" staging
    if [ -e "$LINK" ] && [ "$(readlink "$LINK" || true)" != "$SCRIPT" ]; then
        echo "命令路径已被占用，未替换应用" >&2
        exit 1
    fi
    mkdir -p "$(dirname "$PREV")" "$(dirname "$LINK")"
    staging=$(mktemp -d "$(dirname "$DEST")/.mdnote-XXXXXX")
    trap 'if [ -d "$staging/old" ] && [ ! -e "$DEST" ]; then mv "$staging/old" "$DEST"; fi; if [ ! -d "$staging/old" ]; then rm -rf "$staging"; fi' EXIT
    ditto "$source" "$staging/$NAME"
    codesign --verify --strict "$staging/$NAME"
    if [ -d "$DEST" ]; then
        if pgrep -f "^$DEST/Contents/MacOS/MDNotes" >/dev/null; then
            echo "请先保存并退出 MD 批注，应用未替换" >&2
            exit 1
        fi
        ditto -c -k --keepParent "$DEST" "$staging/previous.zip"
        unzip -tq "$staging/previous.zip"
        mv "$staging/previous.zip" "$PREV"
        mv "$DEST" "$staging/old"
    fi
    mv "$staging/$NAME" "$DEST"
    if ! codesign --verify --strict "$DEST" || ! ln -sfn "$SCRIPT" "$LINK"; then
        mv "$DEST" "$staging/failed"
        exit 1
    fi
    rm -rf "$staging/old"
    echo "装好了 $DEST"
)
rollback() (
    set -e
    test -f "$PREV" || { echo "没有上一版" >&2; exit 1; }
    src=$(mktemp -d)
    trap 'rm -rf "$src"' EXIT
    ditto -x -k "$PREV" "$src"
    place_app "$src/$NAME"
)
case "${1:-build}" in
    build) build ;;
    install) build; place_app "$OUT" ;;
    rollback) rollback ;;
    uninstall) osascript -e 'quit app id "local.md-notes"' >/dev/null 2>&1 || true; rm -rf "$DEST"; [ "$(readlink "$LINK" 2>/dev/null)" = "$SCRIPT" ] && rm -f "$LINK"; echo "已撤掉" ;;
    *) echo "用法：app/build.sh [build|install|rollback|uninstall]" >&2; exit 1 ;;
esac
