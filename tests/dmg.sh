#!/bin/bash
# 只读挂载镜像。只测试安装动作，绝不启动图形安装器、已装应用或正式服务。
set -euo pipefail
[ "$#" = 1 ] && [ -f "$1" ] || { echo "请给出要核对的 dmg 路径" >&2; exit 2; }
image="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
cd "$(dirname "$0")/.."
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
volume="$work/volume"
mounted=no
finish() {
    if [ "$mounted" = yes ]; then
        hdiutil detach -quiet "$volume" || { echo "镜像仍挂载在 $volume" >&2; return 1; }
    fi
    rm -rf "$work"
}
trap finish EXIT
mkdir "$volume" "$work/home" "$work/apps" "$work/tmp"
hdiutil verify -quiet "$image"
hdiutil attach -quiet -readonly -nobrowse -mountpoint "$volume" "$image"
mounted=yes
app="$volume/安装 MD 批注.app"
archive="$app/Contents/Resources/source.tar.gz"
test -s "$volume/安装说明.txt"
codesign --verify --strict --deep "$app"
architectures=$(lipo -archs "$app/Contents/MacOS/Installer")
for arch in arm64 x86_64; do
    [[ " $architectures " == *" $arch "* ]] || { echo "缺少 $arch" >&2; exit 1; }
done
version=$(plutil -extract CFBundleShortVersionString raw "$app/Contents/Info.plist")
git archive --format=tar HEAD > "$work/expected.tar"
gzip -dc "$archive" | cmp "$work/expected.tar" -
echo "镜像、签名、两种处理器和当前提交的完整归档一致"
export MDNOTE_PREFIX="$work/home/.local" MDNOTE_APPDIR="$work/apps"
export MDNOTE_DATA="$work/data" MDNOTE_OPEN_DRYRUN=1
MDNOTE_PORT=$(python3 -B -c 'import socket
with socket.socket() as s:
    s.bind(("127.0.0.1",0))
    print(s.getsockname()[1])')
export MDNOTE_PORT
[ "$MDNOTE_PORT" -gt 1024 ] && [ "$MDNOTE_PORT" != 8802 ] || exit 1
export MDNOTE_BUNDLE_ID=local.md-notes.test MDNOTE_APP_NAME="MD 批注 Test"
export PYTHONDONTWRITEBYTECODE=1
unset MDNOTE_LIVE MDNOTE_TEST_FRONT MDNOTE_NO_APP CODESIGN_IDENTITY
cat > "$work/main.swift" <<'SWIFT'
import Foundation
let env = ProcessInfo.processInfo.environment
precondition(env["MDNOTE_BUNDLE_ID"] == "local.md-notes.test")
precondition(env["MDNOTE_PREFIX"] == env["HOME"]! + "/.local")
do {
    print(try install(archive: URL(fileURLWithPath: CommandLine.arguments[1]), environment: env))
} catch {
    print(error.localizedDescription)
    exit(1)
}
SWIFT
swiftc -swift-version 5 packaging/Install.swift "$work/main.swift" -o "$work/check"
export HOME="$work/home" TMPDIR="$work/tmp/" LANG=zh_CN.UTF-8
export PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin
"$work/check" "$archive"
current="$MDNOTE_PREFIX/lib/md-notes/current"
app="$MDNOTE_APPDIR/$MDNOTE_APP_NAME.app"
codesign --verify --strict "$app"
[ "$(plutil -extract MDNoteScript raw "$app/Contents/Info.plist")" = "$current/mdnote.py" ]
[ "$(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist")" = "$MDNOTE_BUNDLE_ID" ]
[ "$("$MDNOTE_PREFIX/bin/mdnote" --version)" = "$version" ]
python3 -IB "$current/verify_assets.py"
cmp static/ui-guide.js "$current/static/ui-guide.js"
cmp static/guide.css "$current/static/guide.css"
python3 -IB - "$current" "$version" <<'PY'
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path

root, version = Path(sys.argv[1]), sys.argv[2]
port = os.environ["MDNOTE_PORT"]
client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(path):
    with client.open("http://127.0.0.1:" + port + path, timeout=2) as response:
        return response.read()

proc = subprocess.Popen([sys.executable, "-B", str(root / "mdnote.py"), "serve", "--port", port], cwd=root)
try:
    for _ in range(100):
        if proc.poll() is not None:
            raise RuntimeError("隔离服务提前退出")
        try:
            ping = json.loads(get("/api/ping"))
            break
        except OSError:
            time.sleep(.1)
    else:
        raise RuntimeError("隔离服务未启动")
    assert ping["version"] == version and ping["release"] == root.resolve().name, ping
    assert b'/static/guide.css' in get("/")
    for name in ("guide.css", "ui-guide.js", "codemirror/cm.min.js"):
        assert get("/static/" + name) == (root / "static" / name).read_bytes(), name
finally:
    proc.terminate()
    proc.wait(timeout=10)
PY
echo "临时应用、隔离服务、版本 ${version}、离线资源与导览已核对"
