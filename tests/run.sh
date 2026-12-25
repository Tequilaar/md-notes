#!/bin/bash
# 全部测试，互不依赖的同时跑。tests/run.sh [截图文件夹]
cd "$(dirname "$0")/.." || exit 1
t=$(mktemp -d); pids=()
go() { local n=$1; shift; ("$@" > "$t/$n" 2>&1; echo $? > "$t/$n.rc") & pids+=($!); }
for f in tests/test_*.py; do go "$(basename "$f" .py)" /opt/homebrew/bin/python3 -m unittest "tests.$(basename "$f" .py)"; done
go render node tests/render.test.js
if [ -z "$NO_BROWSER" ]; then for g in 1 2 3 4 5 6 7 8 9 10 11; do go "e2e-$g" node tests/e2e.mjs $g $1; done; fi
wait "${pids[@]}"
bad=0
for f in "$t"/*.rc; do n=${f%.rc}; if [ "$(cat "$f")" = 0 ]; then echo "通过  $(basename "$n")  $(tail -3 "$n" | grep -E '项|Ran' | head -1)"; else bad=1; echo "不对  $(basename "$n")"; grep -vE '^ok' "$n" | tail -40 | cut -c1-700; fi; done
rm -rf "$t"; exit $bad
