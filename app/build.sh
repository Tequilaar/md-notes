#!/bin/bash
# 构建「MD 批注.app」。不联网，没有第三方依赖。平时不用直接运行：仓库根目录的 ./install.sh 会调用它。
#   app/build.sh [build]   构建。产物在 app/build.noindex/<名字>.app，最后一行输出它的完整路径
#   app/build.sh hash      只算这次构建的指纹，不构建。它和构建后写进 Info.plist 的 MDNoteBuildHash 是同一个值，
#                          用来判断装着的那一份要不要重新构建（每重新构建一次，macOS 都可能再问一遍能不能读文件夹）
# 下面这些用环境变量给，括号里是不给时的值：
#   MDNOTE_SCRIPT      应用启动服务时运行的 mdnote.py（这个仓库里的那一份）
#   MDNOTE_PYTHON      运行它的 python3（自己找一个能用的）
#   MDNOTE_PORT        端口（8802）
#   MDNOTE_BUNDLE_ID   应用的标识（local.md-notes）
#   MDNOTE_APP_NAME    应用的名字（MD 批注）
#   CODESIGN_IDENTITY  签名用的身份（-，也就是只在本机有效的临时签名）
# 测试用的那一份：MDNOTE_BUNDLE_ID=local.md-notes.test MDNOTE_APP_NAME="MD 批注 Test"。标识以 .test 结尾时会多编进 tests/app.swift，
# 并且一启动就是不上 Dock、系统不许它到最前面的后台程序（LSBackgroundOnly）：它是给 tests/app.sh 安静地跑的，不是给人点开用的。
set -euo pipefail
cd "$(dirname "$0")"
B=build.noindex
SCRIPT="${MDNOTE_SCRIPT:-$(cd .. && pwd)/mdnote.py}"
PORT="${MDNOTE_PORT:-8802}"
ID="${MDNOTE_BUNDLE_ID:-local.md-notes}"
NAME="${MDNOTE_APP_NAME:-MD 批注}"
SIGN="${CODESIGN_IDENTITY:--}"
OUT="$B/$NAME.app"
SRC=(main.swift Desk.swift Policy.swift Server.swift Tab.swift)
FLAGS=()
case "$ID" in *.test) SRC+=(../tests/app.swift); FLAGS=(-D MDNOTE_TEST) ;; esac
case "$PORT" in ''|*[!0-9]*) echo "MDNOTE_PORT 要是一个数字：$PORT" >&2; exit 1 ;; esac

python() {      # 先用命令行里的那个 python3，再看常见的位置；要真的跑得动这个工具
    local c
    for c in "$(command -v python3 || true)" /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
        [ -n "$c" ] && [ -x "$c" ] || continue
        if [ -f "$SCRIPT" ]; then "$c" "$SCRIPT" --help >/dev/null 2>&1 || continue; else "$c" -c pass 2>/dev/null || continue; fi
        echo "$c"; return 0
    done
    echo "没找到能运行 mdnote 的 python3。装一个，或者用 MDNOTE_PYTHON 指定。" >&2; return 1
}
PY="${MDNOTE_PYTHON:-$(python)}"

fingerprint() {      # 源文件加上写进应用里的那几个值；一样就不用重新构建
    { printf '%s\n' "script=$SCRIPT" "python=$PY" "port=$PORT" "id=$ID" "name=$NAME" "sign=$SIGN"
      for f in build.sh Info.plist make-icon.swift "${SRC[@]}"; do echo "== $f"; cat "$f"; done
    } | shasum -a 256 | cut -c1-16
}

build() {
    local hash plist="$OUT/Contents/Info.plist" kv
    hash=$(fingerprint)
    rm -rf "$OUT"; mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
    swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos14.0" ${FLAGS[@]+"${FLAGS[@]}"} -o "$OUT/Contents/MacOS/MDNotes" "${SRC[@]}" >&2
    cp Info.plist "$plist"
    for kv in "CFBundleIdentifier=$ID" "CFBundleName=$NAME" "CFBundleDisplayName=$NAME" "MDNoteScript=$SCRIPT" "MDNotePython=$PY" "MDNoteBuildHash=$hash"; do
        plutil -replace "${kv%%=*}" -string "${kv#*=}" "$plist"
    done
    plutil -replace MDNotePort -integer "$PORT" "$plist"
    case "$ID" in *.test) plutil -insert LSBackgroundOnly -bool true "$plist" ;; esac
    plutil -lint -s "$plist"
    if [ ! -f $B/AppIcon.icns ] || [ make-icon.swift -nt $B/AppIcon.icns ]; then
        local s="$B/AppIcon.iconset" x; rm -rf "$s"; mkdir -p "$s"; swift make-icon.swift $B/icon.png >&2
        for x in 16 32 128 256 512; do sips -z $x $x $B/icon.png --out "$s/icon_${x}x${x}.png" >/dev/null; sips -z $((x*2)) $((x*2)) $B/icon.png --out "$s/icon_${x}x${x}@2x.png" >/dev/null; done
        iconutil -c icns "$s" -o $B/AppIcon.icns; rm -rf "$s"
    fi
    cp $B/AppIcon.icns "$OUT/Contents/Resources/"
    codesign --force --sign "$SIGN" --identifier "$ID" "$OUT" >&2; codesign --verify --strict "$OUT"
    echo "构建好了（指纹 ${hash}）" >&2
    echo "$(pwd)/$OUT"
}

case "${1:-build}" in
    build) build ;;
    hash) fingerprint ;;
    install|uninstall)      # 以前在这里装；现在装、换版本、卸载都归仓库根目录的 install.sh
        [ -x ../install.sh ] || { echo "安装和卸载请用仓库根目录的 ./install.sh" >&2; exit 1; }
        if [ "$1" = install ]; then exec ../install.sh; else exec ../install.sh uninstall; fi ;;
    *) echo "用法：app/build.sh [build|hash]" >&2; exit 1 ;;
esac
