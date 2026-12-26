#!/bin/bash
# 应用窗口的测试。tests/app.sh [段名…]    段名：main again adopt takeover wake blocked background orphan cold，不写就全跑（again 要接在 main 后面）
# 构建测试用的那一份应用（名字「MD 批注 Test」，标识 local.md-notes.test），对着临时的数据文件夹和临时端口启动它，
# 由编进它里面的 tests/app.swift 一段一段地走。不碰装着的「MD 批注」、它的服务和真的笔记；不需要「辅助功能」或「自动化」权限。
#
# 平时是安静地跑，电脑有人在用也可以跑：测试的应用不上 Dock、不到最前面，窗口几乎全透明、点不到、排在所有窗口后面；
# 提示框、面板、浏览器、访达都只记下来不摆出来；不碰剪贴板，不发系统级的按键和鼠标。
# 应用启动的服务在演练模式（MDNOTE_OPEN_DRYRUN、MDNOTE_PICK_FAKE），它也不会去开访达、弹选文件的面板。
# 这些安静的做法只编在测试用的这一份里（tests/app.swift）；正式的应用里没有，它照常到最前面。
# 可以用 tests/quiet.swift 一边跑一边取样核对（用法在那个文件开头）。
#
# 有十几项非要窗口真的在最前面、或者真的要用剪贴板才测得了（清单和原因在 tests/app.swift 的 needFront），平时不跑，只报有几项没测。
# 要跑它们：MDNOTE_TEST_FRONT=1 tests/app.sh。这时窗口会出现在屏幕上并拿走键盘一分钟左右，剪贴板会被借用（用完原样放回），
# 所以要先问过正在用电脑的人，跑的时候不要碰键盘和鼠标。AI 不要自己设这个开关。
#
# 查问题时：MDNOTE_TEST_KEEP=1 把临时文件夹留着（每一段的记录 log-*.txt 在里面）；MDNOTE_TEST_SHOTS=文件夹 存几张图（是应用自己画的内容，不是截屏幕）。
cd "$(dirname "$0")/.." || exit 1
root=$(pwd); t=$(cd "$(mktemp -d "${TMPDIR:-/tmp}/mdnote-app.XXXXXX")" && pwd -P); c="$t/课程 A"; ok=0; bad=0; later=; app=; foreign=; rc=0; only=" $* "
if [ "${MDNOTE_TEST_FRONT:-}" = 1 ]; then only=" front "; else unset MDNOTE_TEST_FRONT; fi      # 只认 1；别的值一律当作没设
LS=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister

export MDNOTE_BUNDLE_ID=local.md-notes.test MDNOTE_APP_NAME="MD 批注 Test" MDNOTE_SCRIPT="$root/mdnote.py"
APP="$root/app/build.noindex/$MDNOTE_APP_NAME.app"
# 写进应用里的端口故意是个连不上的（1）：万一有人不带环境变量把它开起来，它也碰不到 8802 上真的服务
if [ "$(plutil -extract MDNoteBuildHash raw "$APP/Contents/Info.plist" 2>/dev/null)" != "$(MDNOTE_PORT=1 app/build.sh hash)" ]; then
    MDNOTE_PORT=1 app/build.sh > "$t/build.log" 2>&1 || { cat "$t/build.log"; echo "不对  测试用的应用构建不出来"; rm -rf "$t"; exit 1; }
fi
PY=$(plutil -extract MDNotePython raw "$APP/Contents/Info.plist")
port=$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
shots=${MDNOTE_TEST_SHOTS:+$(mkdir -p "$MDNOTE_TEST_SHOTS" && cd "$MDNOTE_TEST_SHOTS" && pwd)}

mkdir -p "$c" "$t/bin" "$t/home"
cp tests/sample.md "$c/Test_CheatSheet.md"
printf '# 第三个\n\n只有一行。\n' > "$c/第三个.md"
for n in 甲 乙 丙; do printf '# %s\n\n%s的正文。\n' "$n" "$n" > "$c/$n.md"; done
{   printf '# 长文\n\n外面的链接：[示例](https://example.org/page)，[写信](mailto:someone@example.com)。\n\n![图](pic.png)\n\n'
    for i in $(seq 0 59); do printf '## 第 %s 节\n\n第 %s 段。%s\n\n' "$i" "$i" "$(printf '这是凑长度的一句话，没有别的意思。%.0s' 1 2 3 4 5 6 7 8 9 10 11 12)"; done
} > "$c/长文.md"
base64 -d > "$c/pic.png" <<< "iVBORw0KGgoAAAANSUhEUgAAABgAAAAQCAIAAACDRijCAAAAGklEQVR42mPQqDhBFcQwatCoQaMGjRpEGQIAPLEcHwNTHmQAAAAASUVORK5CYII="
# 假的 open：mdnote 命令要打开东西时走到这里。交给测试应用的照办，但加上 -g，不让应用到前面；别的（会打开浏览器的）只记下来
cat > "$t/bin/open" <<FAKE
#!/bin/bash
echo "\$*" >> "$t/open.log"
[ "\$1" = "-a" ] && [ "\$2" = "$APP" ] && exec /usr/bin/open -g "\$@"
exit 0
FAKE
# 假的 osascript：服务要弹「选文件」的面板时走到这里。演练模式下本来就走不到；万一走到了，也只记下来，当作人点了取消
cat > "$t/bin/osascript" <<FAKE
#!/bin/bash
echo "osascript \$*" >> "$t/open.log"
echo "execution error: 用户已取消。 (-128)" >&2
exit 1
FAKE
chmod +x "$t/bin/open" "$t/bin/osascript"; : > "$t/open.log"

want() { [ "$only" = "  " ] || [[ "$only" == *" $1 "* ]]; }
up() { curl -s -m 1 "http://127.0.0.1:$port/api/ping" | grep -q '"app": "mdnote"'; }
yes() { local n=$1; shift; if "$@"; then ok=$((ok + 1)); else bad=$((bad + 1)); echo "FAIL $n"; fi; }
no() { local n=$1; shift; if "$@"; then bad=$((bad + 1)); echo "FAIL $n"; else ok=$((ok + 1)); fi; }
cli() { MDNOTE_DATA="$t/data" MDNOTE_PORT=$port MDNOTE_BY= PATH="$t/bin:/usr/bin:/bin" "$PY" mdnote.py "$@"; }
run() {      # run 段名 [给应用的参数]：返回时应用已经退出，rc 是它的退出码
    local s=$1 r= hard= i e o=(); shift
    rm -f "$t/out-$s.txt"                                              # 同一段跑第二次时，不能把上一次的结果当成这一次的
    # 应用启动的服务跟着应用的环境走：演练模式，再把假的 open、osascript 排在前面（两道保险），它就不会去开访达、弹选文件的面板
    e=(MDNOTE_DATA="$t/data" MDNOTE_PORT=$port MDNOTE_APP_PREFS="$t/prefs.plist" CFFIXED_USER_HOME="$t/home" MDNOTE_BY= MDNOTE_OPEN_DRYRUN=1 MDNOTE_PICK_FAKE= PATH="$t/bin:$PATH"
       MDNOTE_TEST_SCENARIO="$s" MDNOTE_TEST_OUT="$t/out-$s.txt" MDNOTE_TEST_DIR="$c" MDNOTE_TEST_BIN="$t/bin" MDNOTE_TEST_FOREIGN="$foreign" MDNOTE_TEST_SHOTS="$shots")
    if [ "$s" = cold ]; then      # 这一段让系统来启动应用（命令行叫应用起服务时就是这样）：-g 不让它到前面，环境变量经 open 带进去，-W 等到应用退出
        for i in "${e[@]}"; do o+=(--env "$i"); done
        /usr/bin/open -g -W "${o[@]}" --stdout "$t/log-$s.txt" --stderr "$t/log-$s.txt" -a "$APP" "$@" &
    else
        env "${e[@]}" "$APP/Contents/MacOS/MDNotes" "$@" > "$t/log-$s.txt" 2>&1 &
    fi
    app=$!
    for i in $(seq 420); do      # 最多等三分半钟
        kill -0 $app 2>/dev/null || break
        # 这几段不自己退出：等它写完结果，从外面结束它。前两段是好好地叫它退（换版本时就是这样结束它的），orphan 是强行结束
        if [ -z "$r" ] && [ -f "$t/out-$s.txt" ]; then
            case "$s" in background|front) r=sent; kill $app ;; orphan) r=sent; { kill -9 $app; wait $app; hard=$?; } 2>/dev/null ;; esac
        fi
        sleep 0.5
    done
    if kill -0 $app 2>/dev/null; then      # 没有自己退出：结束它。系统启动的那一份不是这个脚本的子进程，按它的程序文件找到进程号再结束
        [ "$s" = cold ] && for i in $(pgrep -f "^$APP/Contents/MacOS/MDNotes"); do kill -9 "$i"; done
        kill -9 $app
    fi
    wait $app 2>/dev/null; rc=${hard:-$?}; app=
    r=$(grep '^RESULT ' "$t/out-$s.txt" 2>/dev/null | tail -1)
    if [ -z "$r" ]; then bad=$((bad + 1)); echo "FAIL [$s] 这一段没有跑完"; tail -8 "$t/log-$s.txt"; return; fi
    grep -v '^RESULT ' "$t/out-$s.txt" | sed "s/^/[$s] /"
    ok=$((ok + $(sed -E 's/.* ok=([0-9]+).*/\1/' <<< "$r"))); bad=$((bad + $(sed -E 's/.* bad=([0-9]+).*/\1/' <<< "$r"))); later=$(sed -E 's/.* front=([0-9]+).*/\1/' <<< "$r")
    case "$s" in
        orphan) yes "[$s] 应用是被强行结束的（退出码 ${rc}）" test "$rc" = 137 ;;
        cold) no "[$s] 系统启动的那一份应用自己退出了" pgrep -qf "^$APP/Contents/MacOS/MDNotes" ;;
        *) yes "[$s] 应用是自己正常退出的（退出码 ${rc}）" test "$rc" = 0 ;;
    esac
}
serve() {      # 启动一个不是应用启动的服务
    MDNOTE_DATA="$t/data" MDNOTE_OPEN_DRYRUN=1 MDNOTE_PICK_FAKE= PATH="$t/bin:$PATH" "$PY" mdnote.py serve --port $port >> "$t/foreign.log" 2>&1 & foreign=$!
    for _ in $(seq 80); do up && break; sleep 0.1; done
}
tidy() {      # 不管怎么结束，都把自己启动的东西收干净
    [ -n "$app" ] && kill $app 2>/dev/null && sleep 1
    local p; for p in $(pgrep -f "^$APP/Contents/MacOS/MDNotes"); do kill "$p" 2>/dev/null; done      # 系统启动的那一份（cold 那一段）不是子进程，按程序文件找
    [ -n "$foreign" ] && kill $foreign 2>/dev/null
    p=$("$PY" -c 'import json, sys; print(json.load(open(sys.argv[1]))["pid"])' "$t/data/server.json" 2>/dev/null) && kill "$p" 2>/dev/null
    "$LS" -u "$APP" >/dev/null 2>&1                                     # 不让测试用的应用留在「打开方式」里
    if [ -n "$MDNOTE_TEST_KEEP" ]; then echo "临时文件夹留着：$t"; else rm -rf "$t"; fi
}
trap tidy EXIT

# 零、开关管用（应用什么都没开就退出，退出码 64）：没设 MDNOTE_TEST_FRONT 时，要到最前面的那一组不肯跑；服务不在演练模式时，哪一段都不肯跑
if [ "${MDNOTE_TEST_FRONT:-}" != 1 ] && [ "$only" = "  " ]; then
    MDNOTE_DATA="$t/data" MDNOTE_PORT=$port MDNOTE_APP_PREFS="$t/prefs.plist" MDNOTE_OPEN_DRYRUN=1 MDNOTE_PICK_FAKE= MDNOTE_TEST_SCENARIO=front MDNOTE_TEST_OUT="$t/out-refuse.txt" MDNOTE_TEST_DIR="$c" \
        "$APP/Contents/MacOS/MDNotes" > "$t/log-refuse.txt" 2>&1
    yes "没设 MDNOTE_TEST_FRONT 时，要到最前面的那一组不肯跑" test $? = 64 -a ! -e "$t/out-refuse.txt"
    env -u MDNOTE_OPEN_DRYRUN -u MDNOTE_PICK_FAKE PATH="$t/bin:$PATH" MDNOTE_DATA="$t/data" MDNOTE_PORT=$port MDNOTE_APP_PREFS="$t/prefs.plist" MDNOTE_TEST_SCENARIO=main MDNOTE_TEST_OUT="$t/out-refuse.txt" MDNOTE_TEST_DIR="$c" \
        "$APP/Contents/MacOS/MDNotes" > "$t/log-refuse.txt" 2>&1
    yes "服务不在演练模式（会真的去开访达、弹选文件的面板）时，应用不肯跑" test $? = 64 -a ! -e "$t/out-refuse.txt"
fi

# 端口写得不对（比如 -1）时，应用退回构建时写进去的那个端口，不会在拼地址时崩掉。这一段不开窗口、不起服务
if [ "$only" = "  " ]; then
    MDNOTE_DATA="$t/data" MDNOTE_PORT=-1 MDNOTE_APP_PREFS="$t/prefs.plist" MDNOTE_OPEN_DRYRUN=1 MDNOTE_PICK_FAKE= MDNOTE_TEST_SCENARIO=port MDNOTE_TEST_OUT="$t/out-port.txt" \
        "$APP/Contents/MacOS/MDNotes" > "$t/log-port.txt" 2>&1
    yes "端口写成 -1 时，应用用的是构建时写进去的端口（$(cat "$t/out-port.txt" 2>/dev/null)）" grep -qx "port=1 url=http://127.0.0.1:1/api/ping" "$t/out-port.txt"
fi

# 一、第一次启动，从头走到尾
if want main; then
    run main
    no "退出应用以后，它启动的服务也停了" up
    no "没有留下服务的记录文件" test -e "$t/data/server.json"
    yes "写到一半就退出：草稿交到了服务手里" "$PY" -c 'import glob, json, sys; sys.exit(not any("退出前写到一半的字" in json.dumps(json.load(open(f)), ensure_ascii=False) for f in glob.glob(sys.argv[1] + "/docs/*/drafts.json")))' "$t/data"
    yes "mdnote open：把地址交给了应用" grep -q "^-a $APP http://127.0.0.1:$port/?f=" <(sed -n 1p "$t/open.log")
    yes "mdnote open --browser：交给了浏览器" grep -q "^http://127.0.0.1:$port/?f=" <(sed -n 2p "$t/open.log")
    yes "mdnote open --no-browser：什么都没打开" test "$(grep -c -v -e '^-R ' -e '^osascript ' "$t/open.log")" = 2
    no "测试时服务没有去开访达、没有去弹选文件的面板（它在演练模式）" grep -q -e '^-R ' -e '^osascript ' "$t/open.log"
    yes "应用记的设置只写在测试指定的文件里" test -s "$t/prefs.plist" -a ! -e "$HOME/Library/Preferences/local.md-notes.test.plist"
fi

# 二、重开一次
if want again; then
    run again
    no "第二次退出，服务也停了" up
fi

# 三、已经有一个服务在跑（不是应用启动的）
if want adopt || want takeover || want wake; then
    serve
    yes "测试自己启动的那个服务起来了" kill -0 $foreign
    : > "$t/open.log"; MDNOTE_APP="$t/没有这个应用.app" cli open "$c/第三个.md" > /dev/null
    yes "没装应用时 mdnote open 用浏览器" grep -q "^http://127.0.0.1:$port/?f=" "$t/open.log"
    mkdir -p "$t/旧.app/Contents"; printf '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>CFBundleName</key><string>x</string></dict></plist>\n' > "$t/旧.app/Contents/Info.plist"
    : > "$t/open.log"; MDNOTE_APP="$t/旧.app" cli open "$c/第三个.md" > /dev/null
    yes "装的还是没有窗口的旧应用时 mdnote open 用浏览器" grep -q "^http://127.0.0.1:$port/?f=" "$t/open.log"
    : > "$t/open.log"; u=$(MDNOTE_APP="$APP" MDNOTE_OPEN_DRYRUN=1 cli open "$c/第三个.md")
    yes "演练时（MDNOTE_OPEN_DRYRUN）只打印地址" test -n "$u" -a ! -s "$t/open.log"
    mkdir -p "$t/半截.app/Contents"; printf '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>MDNoteWindow</key><tr' > "$t/半截.app/Contents/Info.plist"
    : > "$t/open.log"; MDNOTE_APP="$t/半截.app" cli open "$c/第三个.md" > "$t/half.log" 2>&1
    yes "应用只拷了半截（Info.plist 读不懂）时 mdnote open 也用浏览器，不报一长串错" test "$(cat "$t/open.log")" = "$(tail -1 "$t/half.log")" -a "$(wc -l < "$t/half.log" | tr -d ' ')" = 1
    # mdnote 自己叫应用把服务起起来的那一句，只在默认端口、默认数据文件夹时才走到。这里把那几样换成临时的，也不真的运行 open，只看它要运行什么
    yes "命令行叫应用起服务：安静地叫（-g），带的是「只起服务」的那个地址" env -u MDNOTE_DATA MDNOTE_LIVE=1 HOME="$t/home" MDNOTE_APP="$APP" MDNOTE_PORT=$port PATH="$t/bin:/usr/bin:/bin" "$PY" - "$root" <<'PIN'
import os, sys
sys.path.insert(0, sys.argv[1])
import mdnote
port, said = int(os.environ["MDNOTE_PORT"]), []
mdnote.core.DEFAULT_PORT = port                     # 装作临时端口就是默认端口
mdnote.app_port = lambda: port                      # 也装作装着的应用管的就是这个端口（命令行只在应用自己的端口上才叫它）
mdnote.running = lambda: None                       # 装作服务没在跑
mdnote.ping = lambda *a, **k: {"app": "mdnote"}     # 叫过以后装作它马上起来了
mdnote.subprocess.run = lambda a, **k: said.append(list(a))
assert mdnote.start() == port
sys.exit(said != [["open", "-g", "-a", os.environ["MDNOTE_APP"], f"http://127.0.0.1:{port}/api/ping", "--args", "--quiet"]])
PIN
    if want adopt; then
        run adopt
        yes "退出应用以后，不是它启动的服务还在" up
        yes "那个服务还是原来那个进程" kill -0 $foreign
    fi
    if want takeover; then
        run takeover
        no "应用后来自己启动的服务，退出时停了" up
    fi
    if want wake; then      # 应用在后台、服务停了，命令行来叫它把服务起起来
        kill -0 $foreign 2>/dev/null && up || { kill $foreign 2>/dev/null; wait $foreign 2>/dev/null; serve; }
        run wake --quiet
        no "应用被叫起来以后启动的服务，退出时停了" up
    fi
    kill $foreign 2>/dev/null; wait $foreign 2>/dev/null; foreign=
fi

# 四、端口被别的程序占着
if want blocked; then
    run blocked
    no "重试成功后启动的服务，退出时也停了" up
fi

# 五、带 --quiet 启动（只起服务、不开窗口）；页面卡着、正常的退出走不通时被 kill，也把服务停好再退
if want background; then
    run background --quiet
    no "应用被 kill 以后，服务没有留下来" up
fi

# 六、应用被强行结束（kill -9）：它启动的服务会留下来。再启动的应用要认得那是自己启动的，退出时一并停掉；别人启动的不能认错
if want orphan; then
    run orphan --quiet
    yes "应用被强行结束以后，它启动的服务留了下来" up
    run kept
    no "再启动的应用认得留下来的服务是自己启动的，退出时把它停了" up
    # 反过来：应用记着自己启动过一个服务，可现在在跑的是别人启动的另一个。不能认成自己的
    run orphan --quiet
    p=$("$PY" -c 'import json, sys; print(json.load(open(sys.argv[1]))["pid"])' "$t/data/server.json" 2>/dev/null) && kill "$p" 2>/dev/null
    for _ in $(seq 50); do up || break; sleep 0.1; done
    serve
    run stale --quiet
    yes "应用记着的不是现在这个服务：退出时没有动它" up
    yes "它还是测试启动的那个进程" kill -0 $foreign
    kill $foreign 2>/dev/null; wait $foreign 2>/dev/null; foreign=
fi

# 七、应用没开着，命令行来叫它把服务起起来（mdnote.py 的 start 里那一句，系统来启动应用）：只起服务，不开窗口
if want cold; then
    no "这时没有服务在跑" up
    run cold "http://127.0.0.1:$port/api/ping" --args --quiet
    no "被叫起来的应用退出以后，它启动的服务也停了" up
fi

# 八、要到最前面的那一组。只在 MDNOTE_TEST_FRONT=1 时跑（那时只跑这一组）
if [ "${MDNOTE_TEST_FRONT:-}" = 1 ]; then
    if [ "${MDNOTE_TEST_STUDY:-}" = 2 ]; then      # 研究用：同一组连跑四遍，只换送按键的办法（send 直接交给应用，post 排进应用的事件队列）
        for k in send post post send; do
            echo "== 这一遍送按键的办法：${k}"
            rm -rf "$t/data" "$t/prefs.plist" "$c/images" "$c/Test_CheatSheet.批注.jsonl"; cp tests/sample.md "$c/Test_CheatSheet.md"      # 每一遍都从头来：记录、窗口的记忆、文件都换回原样
            export MDNOTE_TEST_KEYS="${k}"; run front
        done
        unset MDNOTE_TEST_KEYS
    else
        run front
    fi
    no "有对话框开着时被 kill，服务也没有留下来" up
else
    echo "另有 ${later:-十几} 项要窗口真的在最前面、或者要用剪贴板，这次没有测。要测：MDNOTE_TEST_FRONT=1 tests/app.sh（窗口会出现并拿走键盘，先问过正在用电脑的人）"
fi
echo "应用窗口：$ok 项通过，$bad 项不对"
[ "$bad" = 0 ]
