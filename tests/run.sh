#!/bin/bash
# 全部测试，互不依赖的同时跑。tests/run.sh [截图文件夹]
#
# 要有：
#   python3      3.9 或更新。用的是 PATH 里的第一个（和 mdnote 命令一样）；想换一个来测，把它放到 PATH 最前面
#   node         22 或更新（渲染测试；浏览器测试还用到它自带的 WebSocket）
#   Google Chrome 装在「应用程序」里，测试时不出窗口。没有它：NO_BROWSER=1 tests/run.sh 只跑其余的
#   git          有就多测几项（旧版本还读不读得了、放在别人仓库里的拷贝），没有就跳过
#   cc 和 swiftc 两个都有，才测安装演练里应用那一步（用的是假的应用，不出窗口）；缺一个就跳过
# 另外单独运行：tests/webkit.sh（Safari 的引擎）和 tests/app.sh（应用窗口），都要 swiftc，都不出看得见的窗口。
# 只用临时文件夹和临时端口：不碰装好的那一份，不碰 8802 端口，不碰你的笔记。在哪个文件夹里运行都行。
cd "$(dirname "$0")/.." || exit 1
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null || { echo "要 Python 3.9 或更新的版本。现在 PATH 里的 python3 是：$(python3 --version 2>&1)"; exit 2; }
command -v node >/dev/null || { echo "要 node（渲染和浏览器测试用它），请先装 Node.js 22 或更新的版本"; exit 2; }
if [ -z "$NO_BROWSER" ]; then
  [ -x "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ] || { echo "没有找到 Google Chrome，浏览器那几组跑不了。装上它，或者用 NO_BROWSER=1 tests/run.sh 只跑其余的"; exit 2; }
  node -e 'process.exit(typeof WebSocket === "function" ? 0 : 1)' || { echo "node 太旧（$(node --version)），浏览器那几组要 22 或更新。升级它，或者用 NO_BROWSER=1 tests/run.sh 只跑其余的"; exit 2; }
fi
[ -f tests/test_m7_workflow.py ] || { echo "缺少二轮建稿和带练测试"; exit 2; }
[ -f tests/test_m12_workflow.py ] || { echo "缺少二轮全流程测试"; exit 2; }
t=$(mktemp -d) || exit 1
export MDNOTE_DATA="$t/data" MDNOTE_PORT=49392
pids=()
go() { local n=$1; shift; ("$@" > "$t/$n" 2>&1; echo $? > "$t/$n.rc") & pids+=($!); }
for f in tests/test_*.py; do go "$(basename "$f" .py)" python3 -m unittest "tests.$(basename "$f" .py)"; done
go render node tests/render.test.js
if [ -z "$NO_BROWSER" ]; then
  go practice node tests/practice.mjs "$1"
  go drafts node tests/drafts.mjs
  go feedback node tests/feedback.mjs
  go revision node tests/revision.mjs
  go blocks node tests/blocks.mjs
  go unit-cards node tests/unit-cards.mjs
  go reader-v2 node tests/reader-v2.mjs
  go reader-v2-ux node tests/reader-v2-ux.mjs
  go reader-m9 node tests/reader-m9.mjs
  go reader-m10 node tests/reader-m10.mjs
  go reader-m11 node tests/reader-m11.mjs
  go reader-151 node tests/reader-151.mjs
  go reader-live-editor node tests/reader-live-editor.mjs
  go reader-guide node tests/reader-guide.mjs
  go reader-release node tests/reader-release.mjs
  for g in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do go "e2e-$g" node tests/e2e.mjs $g $1; done; fi
wait "${pids[@]}"
bad=0
# unittest 会先写入标准错误，旧版回读等输出可能稍后才到。按内容找统计行。
summary() {
  awk '
    /^Ran [0-9]+ tests? in / { ran = $0 }
    /^OK / && match($0, /skipped=[0-9]+/) { skipped = "，跳过 " substr($0, RSTART+8, RLENGTH-8) }
    /^通过 / { passed++; next }
    /项|组|通过/ { result = $0 }
    END {
      if (ran) print ran skipped
      else if (result) print result
      else if (passed) print passed " 项通过"
    }
  ' "$1"
}
for f in "$t"/*.rc; do
  n=${f%.rc}
  if [ "$(cat "$f")" = 0 ]; then
    echo "通过  $(basename "$n")  $(summary "$n")"
  else
    bad=1
    echo "不对  $(basename "$n")"
    grep -vE '^ok' "$n" | tail -40 | cut -c1-700
  fi
done
rm -rf "$t"; exit $bad
