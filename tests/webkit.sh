#!/bin/bash
# 在 Safari 的引擎里测一遍。tests/webkit.sh [截图.png]
cd "$(dirname "$0")/.." || exit 1
t=$(cd "$(mktemp -d)" && pwd -P); mkdir "$t/课程 W"; cp tests/sample.md "$t/课程 W/Test_CheatSheet.md"
B=app/build.noindex/wk; mkdir -p app/build.noindex; [ $B -nt tests/wk.swift ] || swiftc -o $B tests/wk.swift 2>/dev/null || exit 1
export MDNOTE_DATA="$t/data" MDNOTE_PORT=$((8700 + $$ % 90)) MDNOTE_OPEN_DRYRUN=1
u=$(./mdnote.py open --no-browser "$t/课程 W/Test_CheatSheet.md"); $B "$u" "${1:-$t/shot.png}"; rc=$?
./mdnote.py stop >/dev/null; rm -rf "$t"; exit $rc
