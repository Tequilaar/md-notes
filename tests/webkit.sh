#!/bin/bash
# 在 Safari 的引擎里测一遍。tests/webkit.sh [截图.png]
# 安静地跑，电脑有人在用也可以跑：窗口几乎全透明、点不到、排在最后面，不到最前面，不碰剪贴板和系统的鼠标键盘（见 tests/wk.swift 开头）。
# 服务在演练模式（MDNOTE_OPEN_DRYRUN、MDNOTE_PICK_FAKE）：页面上「在 Finder 里显示」「打开别的 MD 文件…」它只应一声，不打开访达、不弹选文件的面板。
cd "$(dirname "$0")/.." || exit 1
t=$(cd "$(mktemp -d "${TMPDIR:-/tmp}/mdnote-wk.XXXXXX")" && pwd -P); mkdir "$t/课程 W"; cp tests/sample.md "$t/课程 W/Test_CheatSheet.md"
B=app/build.noindex/wk; mkdir -p app/build.noindex; [ $B -nt tests/wk.swift ] || swiftc -o $B tests/wk.swift 2>/dev/null || exit 1
export MDNOTE_DATA="$t/data" MDNOTE_PORT=$((8700 + $$ % 90)) MDNOTE_OPEN_DRYRUN=1 MDNOTE_PICK_FAKE=
cp tests/fixtures/round2/complete.md "$t/课程 W/复习.md"
v=$(./mdnote.py open --no-browser "$t/课程 W/复习.md")
u=$(./mdnote.py open --no-browser "$t/课程 W/Test_CheatSheet.md"); $B "$u" "${1:-$t/shot.png}" "$v"; rc=$?
./mdnote.py stop >/dev/null; rm -rf "$t"; exit $rc
