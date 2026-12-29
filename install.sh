#!/bin/bash
# MD 批注：安装、更新、退回上一版、卸载。不联网，只用系统自带的命令。
#
#   ./install.sh             把这个文件夹里的版本装上（第一次装和以后更新都是这一句）
#   ./install.sh rollback    退回上一版
#   ./install.sh status      现在装的是哪一版，服务在不在运行
#   ./install.sh uninstall   卸载。笔记、旁边的批注文件和 ~/.local/share/md-notes 都不动
#
# 装到哪里：
#   ~/.local/lib/md-notes/releases/<版本>+<提交>/   每装一次多一份完整的拷贝，装好以后不再改动
#   ~/.local/lib/md-notes/current                   指向现在用的那一份；previous 指向上一份
#   ~/.local/bin/mdnote                             命令，指向 current 里的 mdnote.py
#   /Applications/MD 批注.app                        应用；它只记着 current 的位置，所以平时更新不用重装它
# 源码文件夹（就是这个文件夹）和装好的那一份是分开的：在这里改代码、跑测试，不影响正在用的工具。
#
# 可以用环境变量改（主要给测试和演练用）：
#   MDNOTE_PREFIX     装到哪个前缀下，默认 ~/.local
#   MDNOTE_APPDIR     应用放在哪里，默认 /Applications
#   MDNOTE_NO_APP=1   不装应用，只装命令
#   MDNOTE_PYTHON     用哪个 python3（要 3.9 或更新）；不写就自己找
#   MDNOTE_PORT       服务的端口。不写时：装着的应用用的是哪个就还用哪个，没有装应用就是 8802
#   MDNOTE_APP_NAME   应用的名字，默认「MD 批注」（app/build.sh 也认这个变量）
# 只碰 MDNOTE_PREFIX 和 MDNOTE_APPDIR 里面的东西：只停从这两处启动的应用和服务，别处正在运行的不动。
[ -n "${BASH_VERSION:-}" ] || exec /bin/bash "$0" "$@"         # 用别的 shell 运行的（zsh install.sh 之类）：换成 bash 再来
set +o posix                                                   # 写成 sh install.sh 时，bash 处在「sh 模式」，下面有几处写法它那时不认
set -euo pipefail
# 变量后面紧跟着中文或全角标点时，一律写成 ${名字}：系统自带的 bash 3.2 在 UTF-8 的终端里会把后面那个字的头一个字节也当成名字的一部分，然后报「没有这个变量」

# 写成相对路径的（MDNOTE_PREFIX=out 之类）先补成完整的：链接和应用里记的都得是完整路径，不然换个文件夹就找不到了
abs() { local p=$1; case "$p" in /*) ;; *) p="$PWD/$p" ;; esac; while [ "${#p}" -gt 1 ] && [ "${p%/}" != "$p" ]; do p=${p%/}; done; printf '%s' "$p"; }

SRC=$(cd "$(dirname "$0")" && pwd -P)
PREFIX=$(abs "${MDNOTE_PREFIX:-$HOME/.local}")
APPDIR=$(abs "${MDNOTE_APPDIR:-/Applications}")
PORT=${MDNOTE_PORT:-8802}
APP_NAME=${MDNOTE_APP_NAME:-MD 批注}
LIB=$PREFIX/lib/md-notes
REL=$LIB/releases
CUR=$LIB/current
PREV=$LIB/previous
LINK=$PREFIX/bin/mdnote
APP=$APPDIR/$APP_NAME.app
MIN="3.9"
PY=""
ROOTS=()

say() { printf '%s\n' "$*"; }
warn() { printf '%s\n' "$*" >&2; }
die() { warn "install.sh：$*"; exit 1; }
short() { case "$1" in "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;; *) printf '%s' "$1" ;; esac; }
ps_() { LC_ALL=en_US.UTF-8 /bin/ps "$@"; }                    # 不这样写，中文路径会被 ps 转成别的样子
phys() { local d; d=$(cd "$(dirname "$1")" 2>/dev/null && pwd -P) || return 1; printf '%s/%s' "${d%/}" "$(basename "$1")"; }
plist() { [ -f "$1" ] || return 0; /usr/libexec/PlistBuddy -c "Print :$2" "$1" 2>/dev/null || true; }      # 文件不在时 PlistBuddy 会把一句英文报错当成结果打出来，所以先查
target() { readlink "$1" 2>/dev/null || true; }               # current、previous 指向哪里（releases/<名字>）
alive() { kill -0 "$1" 2>/dev/null && [ "$(/bin/ps -o stat= -p "$1" 2>/dev/null | cut -c1)" != Z ]; }      # 已经退出、只是还没被收走的不算

# ---------------------------------------------------------------- Python

python_ok() { [ -n "$1" ] && "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; }

find_python() {
    local p
    if [ -n "${MDNOTE_PYTHON:-}" ]; then
        p=$MDNOTE_PYTHON
        case "$p" in */*) p=$(abs "$p") ;; *) p=$(command -v "$p" 2>/dev/null || printf '%s' "$p") ;; esac      # 应用里要记完整路径
        python_ok "$p" || die "MDNOTE_PYTHON 指的 $MDNOTE_PYTHON 用不了：要 Python $MIN 或更新的版本"
        PY=$p; return 0
    fi
    for p in "$(command -v python3 2>/dev/null || true)" /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
        if [ -n "$p" ] && [ -x "$p" ] && python_ok "$p"; then PY=$p; return 0; fi
    done
    die "没有找到 Python $MIN 或更新的版本。macOS 自带的在 /usr/bin/python3（第一次用时系统会问要不要装「命令行开发者工具」，点安装）；也可以用 MDNOTE_PYTHON 指定一个"
}

# ---------------------------------------------------------------- 这一版有哪些文件，叫什么名字

# 这个文件夹自己是一个 git 仓库的最上层才算。只是碰巧放在别人的仓库里面（比如家目录用 git 管着）不算：
# 那个仓库多半忽略了这里，照它的清单一个文件都拷不到；没忽略的话，记下的也是它的提交，不是这份源码的。
in_git() {
    command -v git >/dev/null 2>&1 || return 1
    [ "$(git -C "$SRC" rev-parse --is-inside-work-tree 2>/dev/null)" = true ] && [ -z "$(git -C "$SRC" rev-parse --show-prefix 2>/dev/null)" ]
}

# 要拷的文件，用 \0 隔开。在 git 里：已经登记的，加上新写的、没被忽略的（工作区里有的才算）；不在 git 里：除了构建产物和缓存的全部。
file_list() {
    if in_git; then
        (cd "$SRC" && git ls-files -z --cached --others --exclude-standard) | while IFS= read -r -d '' f; do
            if [ -f "$SRC/$f" ] || [ -L "$SRC/$f" ]; then printf '%s\0' "$f"; fi
        done
    else
        (cd "$SRC" && find . \( -name .git -o -name build.noindex -o -name __pycache__ -o -name node_modules \) -prune -o \
            \( -type f -o -type l \) ! -name '*.pyc' ! -name .DS_Store -print0) | while IFS= read -r -d '' f; do printf '%s\0' "${f#./}"; done
    fi
}

tree_hash() {                                                  # 这些文件的名字和内容算出来的七位记号
    (cd "$SRC" && file_list | LC_ALL=C sort -z | xargs -0 /usr/bin/shasum -a 256) | /usr/bin/shasum -a 256 | cut -c1-7
}

release_name() {
    local v sha
    v=$(sed -n 's/^VERSION = "\([0-9A-Za-z.]*\)".*/\1/p' "$SRC/mdnote_core.py" | head -1)
    [ -n "$v" ] || die "在 mdnote_core.py 里没有读到版本号"
    if in_git && sha=$(git -C "$SRC" rev-parse --short=7 HEAD 2>/dev/null); then
        if [ -z "$(cd "$SRC" && git status --porcelain -- . 2>/dev/null)" ]; then printf '%s+%s' "$v" "$sha"
        else printf '%s+%s.dirty.%s' "$v" "$sha" "$(tree_hash)"; fi          # 有没提交的改动：带上内容的记号，每份拷贝对应确定的内容
    else
        printf '%s+nogit.%s' "$v" "$(tree_hash)"
    fi
}

copy_release() {                                               # $1 = 名字。先拷到临时文件夹，拷完整了再改成正式的名字
    local name=$1 tmp="$REL/.tmp-$$" why
    if [ -d "$REL/$name" ]; then
        "$PY" -IB "$REL/$name/verify_assets.py" || die "候选版本不完整，保留原来的安装"
        touch "$REL/$name"; return 0
    fi
    rm -rf "$tmp"; mkdir -p "$tmp"
    (cd "$SRC" && file_list | COPYFILE_DISABLE=1 /usr/bin/tar -cf - --null -T -) | (cd "$tmp" && /usr/bin/tar -xf -)
    [ -f "$tmp/mdnote.py" ] || { rm -rf "$tmp"; die "拷贝不完整：没有 mdnote.py"; }
    chmod +x "$tmp/mdnote.py"
    [ "$(PYTHONDONTWRITEBYTECODE=1 "$PY" "$tmp/mdnote.py" --version 2>/dev/null)" = "${name%%+*}" ] || { rm -rf "$tmp"; die "新拷贝运行不起来（mdnote --version 不对），没有换上去。原来装的没有动"; }
    # --version 只读进一部分代码。服务用的那几个文件也都读一遍：有一个读不进来，换上去以后服务就起不来了
    why=$(PYTHONDONTWRITEBYTECODE=1 "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); import mdnote_core, mdnote_ops, mdnote_tikz, mdnote_server' "$tmp" 2>&1 >/dev/null) \
        || { rm -rf "$tmp"; die "新拷贝运行不起来（${why##*$'\n'}），没有换上去。原来装的没有动"; }
    [ -f "$tmp/static/index.html" ] || { rm -rf "$tmp"; die "新拷贝运行不起来（少了 static/index.html），没有换上去。原来装的没有动"; }
    "$PY" -IB "$tmp/verify_assets.py" || die "新拷贝资源不完整，保留原来的安装"
    mv "$tmp" "$REL/$name"
}

point() {                                                      # point 链接 目标：一步换好，不会有「一半新一半旧」的时候
    local tmp="$1.new.$$"
    rm -f "$tmp"; ln -s "$2" "$tmp"; mv -fh "$tmp" "$1"
}

legacy_command() {
    local t="$1" dir
    [ "$(basename "$t")" = mdnote.py ] && [ -f "$t" ] && ! other_install "$t" || return 1
    dir=$(dirname "$t")
    [ -f "$dir/mdnote_core.py" ] && [ -f "$dir/mdnote_server.py" ] && [ -f "$dir/static/index.html" ] &&
        grep -q 'import mdnote_core' "$t" && grep -q 'mdnote-token' "$dir/static/index.html"
}

link_command() {
    local t; t=$(target "$LINK")
    mkdir -p "$(dirname "$LINK")"
    if [ -L "$LINK" ] && { [ "$t" = "$CUR/mdnote.py" ] || [ "$t" = "$SRC/mdnote.py" ] || legacy_command "$t"; }; then
        [ "$t" = "$CUR/mdnote.py" ] || say "命令 $(short "$LINK") 原来指向 $(short "$t")，已经改成指向新装的这一份"
        point "$LINK" "$CUR/mdnote.py"
    elif [ -e "$LINK" ] || [ -L "$LINK" ]; then
        warn "注意：$(short "$LINK") 已经被别的东西占用，没有动它。要用命令行，请直接运行 $(short "$CUR/mdnote.py")"
    else
        point "$LINK" "$CUR/mdnote.py"
    fi
}

sweep() {                                                      # 上一次装到一半被强行打断（kill -9、断电）留下的半成品。名字最后是当时的进程号：那个进程不在了才清
    local f pid
    for f in "$REL"/.tmp-* "$CUR".new.* "$PREV".new.* "$LINK".new.* "$APPDIR/.$APP_NAME.new-"*.app; do
        [ -e "$f" ] || [ -L "$f" ] || continue
        case "$f" in *.app) [ "${MDNOTE_NO_APP:-}" != 1 ] || continue ;; esac
        pid=${f%.app}; pid=${pid##*[.-]}
        case "$pid" in ""|*[!0-9]*) continue ;; esac
        if alive "$pid"; then continue; fi
        if [ -L "$f" ]; then rm -f "$f"; elif [ -d "$f" ]; then rm -rf "$f"; fi
    done
}

serving() {                                                    # $1 = 一个服务的进程号：问它自己用的是哪一份（/api/ping 里的 release）。问不到就什么都不输出
    local port
    port=$(/usr/sbin/lsof -nP -a -p "$1" -iTCP -sTCP:LISTEN -Fn 2>/dev/null | sed -n 's/^n.*:\([0-9][0-9]*\)$/\1/p' | head -1) || true
    [ -n "$port" ] || return 0
    /usr/bin/curl -s --noproxy '*' --max-time 1 "http://127.0.0.1:$port/api/ping" 2>/dev/null | field release || true
}

prune() {                                                      # 留最新的三份，加上 current 和 previous 指的；正有程序在用的也不删
    local keep n=0 name cur prev procs pid r real
    cur=$(basename "$(target "$CUR")"); prev=$(basename "$(target "$PREV")")
    keep=" $cur $prev "
    procs=$(ps_ -axww -o command= 2>/dev/null || true)
    real=$( [ -d "$REL" ] && cd "$REL" && pwd -P || printf '%s' "$REL" )
    # 通过命令或 current 启动的服务（应用就是这样启动它的），命令行里看不出用的是哪一份，可它一直用着启动时的那一份：问它自己。
    # 问不出来、命令行里也没写的，这一回就先不清，免得删掉它正在用的。
    for pid in $(lib_servers); do
        r=$(serving "$pid")
        if [ -n "$r" ]; then keep="$keep$r "; continue; fi
        case "$(ps_ -ww -o command= -p "$pid" 2>/dev/null || true)" in ""|*"$REL/"*|*"$real/"*) ;; *) return 0 ;; esac
    done
    while IFS= read -r name; do
        case "$name" in ""|.*) continue ;; esac
        n=$((n + 1)); [ $n -le 3 ] && keep="$keep$name "
    done < <(ls -t "$REL" 2>/dev/null)
    while IFS= read -r name; do
        case "$name" in ""|.*|*/*) continue ;; esac
        case "$keep" in *" $name "*) continue ;; esac
        [ -d "$REL/$name" ] && [ ! -L "$REL/$name" ] || continue
        case "$procs" in *"/releases/$name/"*) continue ;; esac
        rm -rf "${REL:?}/$name"
    done < <(ls "$REL" 2>/dev/null)
}

# ---------------------------------------------------------------- 正在运行的应用和服务（只认从这里装的）

add_root() { [ -n "$1" ] && ROOTS+=("$1"); return 0; }

# 应用的位置上放着的是谁的。none 没有；mine 这一处装的（或者命令链接指着的 1.2 那一份）；old 1.2 那种直接指着源码文件夹的，还有原来那一处已经不在了的；
# other 另一处安装的，那一处还在；foreign 不是这个工具的应用。old 只有安装时才接过来，other 和 foreign 不停、不换、不删。
other_install() { case "$1" in "$LIB"/*) return 1 ;; */lib/md-notes/current/mdnote.py) [ -f "$1" ] && [ "$(phys "$1")" != "$(phys "$CUR/mdnote.py" || true)" ] ;; *) return 1 ;; esac; }
app_kind() {
    local t real
    [ -e "$APP" ] || { printf none; return 0; }
    t=$(plist "$APP/Contents/Info.plist" MDNoteScript)
    [ -n "$t" ] || { printf foreign; return 0; }
    real=$( [ -d "$LIB" ] && cd "$LIB" && pwd -P || printf '%s' "$LIB" )
    case "$t" in "$LIB"/*|"$real"/*) printf mine; return 0 ;; esac
    case "$(phys "$t" || true)" in "$real"/*) printf mine; return 0 ;; esac
    if other_install "$t"; then printf other; elif [ "$t" = "$(target "$LINK")" ]; then printf mine; else printf old; fi
}
APP_IS=none

# 哪些路径算「从这里装的」：lib 文件夹里的、命令链接、还有换版本以前链接和应用指着的那个脚本（1.2 是直接指着源码文件夹的）。
# 顺便记下应用是谁的（APP_IS），没有写 MDNOTE_PORT 时端口也照装着的应用来。note_roots uninstall：卸载时不接管 old 那一种，当作别人的。
note_roots() {
    local t
    ROOTS=("$LIB/" "$LINK ")
    [ -d "$LIB" ] && add_root "$(cd "$LIB" && pwd -P)/"
    t=$(target "$LINK")
    if [ -n "$t" ] && legacy_command "$t"; then add_root "$t "; add_root "$(phys "$t" || true) "; fi
    if [ "${MDNOTE_NO_APP:-}" != 1 ]; then
        APP_IS=$(app_kind)
        if [ "$APP_IS" = old ] && [ "${1:-}" = uninstall ]; then APP_IS=other; fi
        if [ "$APP_IS" = mine ] && [ -z "${MDNOTE_PORT:-}" ]; then
            t=$(plist "$APP/Contents/Info.plist" MDNotePort)
            case "$t" in ""|*[!0-9]*) ;; *) PORT=$t ;; esac
        fi
        case "$APP_IS" in mine|old) t=$(plist "$APP/Contents/Info.plist" MDNoteScript) ;; *) t="" ;; esac
        if [ -n "$t" ] && [ "$(basename "$t")" = mdnote.py ]; then add_root "$t "; add_root "$(phys "$t" || true) "; fi
    fi
}

is_ours() {                                                    # $1 = 进程号：它的命令行里有没有上面那些路径，后面跟着 serve
    local cmd r
    cmd=$(ps_ -ww -o command= -p "$1" 2>/dev/null) || return 1
    for r in "${ROOTS[@]}"; do
        case "$r" in " "|"") continue ;; esac
        case "$cmd " in *"$r"*serve*) return 0 ;; esac
    done
    return 1
}

listener() { /usr/sbin/lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1 || true; }

app_pids() {                                                   # 从 $APP 里启动的应用进程。那个应用是别人的，就一个也不算
    local a b pid comm
    case "$APP_IS" in mine|old) ;; *) return 0 ;; esac
    a="$APP/Contents/MacOS/"; b="$(phys "$APP" 2>/dev/null || printf '%s' "$APP")/Contents/MacOS/"
    ps_ -axww -o pid=,comm= | while read -r pid comm; do
        case "$comm" in "$a"*|"$b"*) printf '%s\n' "$pid" ;; esac
    done
}

lib_servers() {                                                # 从 $LIB 里启动、还在运行的服务（不管哪个端口）。只看命令行里有没有这些字，可能多算：清理时宁可多留，要停的看 own_servers
    local real pid cmd
    real=$( [ -d "$LIB" ] && cd "$LIB" && pwd -P || printf '%s' "$LIB" )
    ps_ -axww -o pid=,command= | while read -r pid cmd; do
        case "$cmd" in *"$LIB/"*" serve"*|*"$real/"*" serve"*|*"$LINK serve"*) printf '%s\n' "$pid" ;; esac
    done
}

own_servers() {                                                # 上面那些里面真的是服务的：命令行以「mdnote.py serve」加端口结尾，而且正在听一个端口。命令行里只是提到这几个字的别的程序不算
    local pid cmd
    for pid in $(lib_servers); do
        cmd=$(ps_ -ww -o command= -p "$pid" 2>/dev/null || true)
        case "$cmd" in *"/mdnote.py serve"*) cmd=${cmd##*"/mdnote.py serve"} ;; *"$LINK serve"*) cmd=${cmd##*"$LINK serve"} ;; *) continue ;; esac
        case "$cmd" in ""|" --port"[\ =]*) ;; *) continue ;; esac
        case "${cmd#" --port"?}" in *[!0-9]*) continue ;; esac
        [ -n "$(/usr/sbin/lsof -nP -a -p "$pid" -iTCP -sTCP:LISTEN -t 2>/dev/null || true)" ] || continue
        printf '%s\n' "$pid"
    done
}

stop_pid() {                                                   # 客气地请它退出，最多等五秒；不强杀
    local i
    kill -TERM "$1" 2>/dev/null || return 0
    for i in $(seq 1 50); do alive "$1" || return 0; sleep 0.1; done
    return 1
}

ping_() { /usr/bin/curl -s --noproxy '*' --max-time 1 "http://127.0.0.1:$PORT/api/ping" 2>/dev/null || true; }
field() { sed -n 's/.*"'"$1"'": *"\([^"]*\)".*/\1/p'; }

# 换了版本以后：让正在运行的旧应用、旧服务停下来；应用原来开着就再悄悄打开（它会用新的一份启动服务）。
# 要在改动链接和应用之前先调用 note_roots。
WAS_APP=0
STOPPED=0                                                      # 停过应用或服务：多半有页面还开着
stop_old() {
    local pid
    for pid in $(app_pids); do
        WAS_APP=1; STOPPED=1
        stop_pid "$pid" || warn "注意：应用「${APP_NAME}」没有退出（进程 ${pid}）。请手动退出它再打开一次"
    done
    pid=$(listener)
    if [ -n "$pid" ]; then
        if is_ours "$pid"; then
            STOPPED=1
            if stop_pid "$pid"; then say "原来在运行的服务已经停了（它会先把手头正在写的写完）"
            else warn "注意：原来的服务没有停下来（进程 ${pid}）。请退出「${APP_NAME}」再打开一次"; fi
        else
            say "端口 $PORT 上有一个不是从这里装的程序在运行，没有动它"
        fi
    fi
}

behind() {                                                     # 端口上的服务是从这里装的，可它用的不是 current 指的那一份：上一次装到一半断了，或者它当时没停下来
    local pid ping
    pid=$(listener)
    [ -n "$pid" ] && is_ours "$pid" || return 1
    ping=$(ping_)
    [ -n "$ping" ] || return 1                                 # 它一时没有回答：不知道是哪一份，就不动它
    [ "$(printf '%s' "$ping" | field release)" != "$(basename "$(target "$CUR")")" ]
}

start_again() {
    local i name
    [ $WAS_APP = 1 ] && [ -d "$APP" ] || return 0
    if [ -n "${MDNOTE_OPEN_DRYRUN:-}" ]; then say "（演练：没有真的重新打开应用）"; return 0; fi
    # 带上 /api/ping 这个地址：旧应用万一还没退，系统不会把 --quiet 再传进去，只会当成又点了一次图标、把窗口摆出来；交一个地址过去就不会
    /usr/bin/open -g -a "$APP" "http://127.0.0.1:$PORT/api/ping" --args --quiet || { warn "注意：没能重新打开「${APP_NAME}」，请从 Dock 或应用程序里手动打开"; return 0; }
    name=$(basename "$(target "$CUR")")
    for i in $(seq 1 40); do
        if [ "$(ping_ | field release)" = "$name" ]; then say "「${APP_NAME}」已经在后台重新打开，服务用的是新的这一份。点一下 Dock 里的图标，窗口就回来"; return 0; fi
        sleep 0.25
    done
    warn "注意：「${APP_NAME}」重新打开了，但十秒内没有看到新版本的服务。从 Dock 点一下它；还不行就看 ~/.local/share/md-notes/server.log"
}

# ---------------------------------------------------------------- 应用

# 用 app/build.sh 构建。它认这几个环境变量：MDNOTE_SCRIPT、MDNOTE_PYTHON、MDNOTE_PORT、MDNOTE_APP_NAME（还有 MDNOTE_BUNDLE_ID、
# CODESIGN_IDENTITY，这里不设，原样传下去）；最后一行输出构建好的应用在哪里；把输入的指纹写进 Info.plist 的 MDNoteBuildHash。
# 只有装着的应用不存在，或者指纹变了，才换掉装着的：应用是临时签名的，每换一次，系统都可能重新问一遍「允许访问桌面文件夹」。
BUILT=""
APP_FAIL=0
DONE=0
build_app() {
    local out want got err now
    BUILT=""
    [ "${MDNOTE_NO_APP:-}" = 1 ] && { say "没有装应用（MDNOTE_NO_APP=1）"; return 0; }
    if [ ! -f "$SRC/app/build.sh" ]; then say "这份源码里没有 app/，没有装应用"; return 0; fi
    if ! command -v swiftc >/dev/null 2>&1; then
        say "没有找到 swiftc，所以没有装应用；命令行和浏览器照常能用（mdnote open）。想要应用：先运行 xcode-select --install，再运行一次 ./install.sh"
        return 0
    fi
    case "$APP_IS" in
        foreign) warn "注意：$(short "$APP") 不是这个工具装的应用，没有动它"; APP_FAIL=1; return 0 ;;
        other) warn "注意：$(short "$APP") 是另一处安装的（$(short "$(plist "$APP/Contents/Info.plist" MDNoteScript)")），没有动它。要换成这一处的，先把那一处卸载；想两处都留，用 MDNOTE_APPDIR 换个地方放应用"
            APP_FAIL=1; return 0 ;;
    esac
    want="$CUR/mdnote.py"
    # build.sh 支持 hash 的话，先只算指纹：和装着的一样，就连构建都省了
    now=$(MDNOTE_SCRIPT="$want" MDNOTE_PYTHON="$PY" MDNOTE_PORT="$PORT" MDNOTE_APP_NAME="$APP_NAME" /bin/bash "$SRC/app/build.sh" hash 2>/dev/null | tail -n 1) || now=""
    case "$now" in ""|*[!0-9a-f]*) now="" ;; esac
    if [ -n "$now" ] && [ "$now" = "$(plist "$APP/Contents/Info.plist" MDNoteBuildHash)" ] && [ "$(plist "$APP/Contents/Info.plist" MDNoteScript)" = "$want" ]; then
        return 0
    fi
    err=$(mktemp "${TMPDIR:-/tmp}/mdnote-build.XXXXXX")
    if ! out=$(MDNOTE_SCRIPT="$want" MDNOTE_PYTHON="$PY" MDNOTE_PORT="$PORT" MDNOTE_APP_NAME="$APP_NAME" /bin/bash "$SRC/app/build.sh" build 2>"$err"); then
        warn "注意：应用没有构建成功，原来装的应用没有动。出错信息的最后几行："; { printf '%s\n' "$out"; cat "$err"; } | tail -6 >&2
        rm -f "$err"; APP_FAIL=1; return 0
    fi
    rm -f "$err"
    out=$(printf '%s\n' "$out" | tail -n 1)                    # 约定：最后一行是构建好的应用在哪里
    case "$out" in /*) ;; *) out="$SRC/app/$out" ;; esac
    if [ ! -f "$out/Contents/Info.plist" ]; then
        warn "注意：app/build.sh 没有在最后一行说出构建好的应用在哪里，所以没有装应用"; APP_FAIL=1; return 0
    fi
    got=$(plist "$out/Contents/Info.plist" MDNoteScript)
    if [ "$got" != "$want" ]; then
        warn "注意：构建出来的应用没有指向装好的那一份（它指向「${got}」，应该是「${want}」），所以没有装应用。这份 app/build.sh 还不认 MDNOTE_SCRIPT 这个约定"
        APP_FAIL=1; return 0
    fi
    BUILT=$out
}

app_changed() {                                                # 构建出来的和装着的是不是同一个：比两边写在 Info.plist 里的指纹
    local a b
    [ -n "$BUILT" ] || return 1
    [ -d "$APP" ] || return 0
    a=$(plist "$BUILT/Contents/Info.plist" MDNoteBuildHash); b=$(plist "$APP/Contents/Info.plist" MDNoteBuildHash)
    [ -z "$a" ] || [ "$a" != "$b" ]
}

put_app() {
    local tmp="$APPDIR/.$APP_NAME.new-$$.app"
    mkdir -p "$APPDIR" 2>/dev/null || true
    [ -w "$APPDIR" ] || { warn "注意：没有权限往 $(short "$APPDIR") 里放应用，应用没有换"; APP_FAIL=1; return 0; }
    rm -rf "$tmp"; /usr/bin/ditto "$BUILT" "$tmp"
    if [ -e "$APP" ]; then rm -rf "${APP:?}"; fi
    mv "$tmp" "$APP"
    say "应用装好了：$(short "$APP")"
}

# ---------------------------------------------------------------- 四个命令

path_hint() {
    local rc=""
    say "  提示：$(short "$PREFIX/bin") 不在 PATH 里，所以现在直接打 mdnote 还找不到。两个办法选一个："
    case "${SHELL:-/bin/zsh}" in */zsh) rc="~/.zshrc" ;; */bash) rc="~/.bash_profile" ;; esac      # macOS 的终端默认用 zsh；别的 shell 写法不一样，不乱教
    if [ "$PREFIX" = "$HOME/.local" ] && [ -n "$rc" ]; then
        say "    一、在终端里运行下面这一行，再开一个新的终端窗口："
        say "        echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> $rc"
    else
        say "    一、把 $(short "$PREFIX/bin") 加进 PATH"
    fi
    say "    二、不改设置，每次写全路径 $(short "$LINK")"
}

cmd_install() {
    local name old changed=0 swap=0 late=0 restart=0 real=""
    if [ -d "$LIB" ]; then real=$(cd "$LIB" && pwd -P); fi
    case "$SRC/" in "$LIB"/*|"${real:-$LIB}"/*) die "这是已经装好的那一份。要更新，请到下载的源码文件夹里运行 ./install.sh" ;; esac
    [ -f "$SRC/mdnote.py" ] && [ -f "$SRC/mdnote_core.py" ] || die "这个文件夹里没有 mdnote.py，不是 MD 批注的源码"
    [ ! -e "$CUR" ] || [ -L "$CUR" ] || die "$(short "$CUR") 不是一个链接，不知道是什么，没有动它"
    find_python
    name=$(release_name)
    mkdir -p "$REL"
    # 退出码要照实：bash 3.2 遇到「没有这个变量」中途停下时，这里的 $? 是 0，所以另外记着有没有走到最后（DONE）
    trap 'rc=$?; rm -rf "$REL/.tmp-$$"; [ $rc != 0 ] || [ $DONE = 1 ] || rc=1; exit $rc' EXIT
    sweep
    note_roots
    old=$(target "$CUR")
    copy_release "$name"
    if [ "$old" != "releases/$name" ]; then
        changed=1
        # 从旧格式升级后，同一主次版本的候选、补丁和重装都保留原回退点。
        local prev old_version new_version
        prev=$(target "$PREV")
        old_version=${old##*/}
        old_version=${old_version%%+*}
        new_version=${name%%+*}
        old_version=${old_version%%rc[0-9]*}
        new_version=${new_version%%rc[0-9]*}
        if [ "${old_version%.*.*}" != "$old_version" ]; then old_version=${old_version%.*}; fi
        if [ "${new_version%.*.*}" != "$new_version" ]; then new_version=${new_version%.*}; fi
        if [ "$old_version" = "$new_version" ] && [ -n "$prev" ] &&
           [ -f "$LIB/$prev/mdnote.py" ] && [ ! -f "$LIB/$prev/mdnote_proposals.py" ] &&
           [ -f "$LIB/$old/mdnote_proposals.py" ]; then
            say "保留回退版本 $(basename "$prev")"
        elif [ -n "$old" ] && [ -d "$LIB/$old" ]; then
            point "$PREV" "$old"
        fi
        point "$CUR" "releases/$name"
    fi
    link_command
    build_app
    if app_changed; then swap=1; fi
    if [ $changed = 0 ] && behind; then late=1; fi             # 这一版早就换上了，可旧的服务还在运行：这回补停
    if [ $changed = 1 ] || [ $swap = 1 ] || [ $late = 1 ]; then restart=1; fi
    if [ $restart = 1 ]; then stop_old; fi
    if [ $swap = 1 ]; then put_app; fi
    if [ $restart = 1 ]; then start_again; fi
    prune
    if [ $changed = 1 ]; then say "装好了：MD 批注 $name"; else say "已经是这一版了：MD 批注 $name"; fi
    say "  用的是：$(short "$REL/$name")"
    say "  Python：${PY}（$("$PY" -c 'import sys; print(sys.version.split()[0])')）"
    [ -L "$LINK" ] && say "  命令：$(short "$LINK")"
    [ -n "$(target "$PREV")" ] && say "  上一版：$(basename "$(target "$PREV")")，要退回去就运行 ./install.sh rollback"
    case ":$PATH:" in *":$PREFIX/bin:"*) ;; *) path_hint ;; esac
    # 第一次装、以前也没有在运行的，没有页面可刷新，就不说这一句
    if { [ $changed = 1 ] || [ $late = 1 ]; } && { [ -n "$old" ] || [ $STOPPED = 1 ]; }; then say "  开着的页面请刷新一下，才会用上新版本"; fi
    DONE=1
    return $APP_FAIL
}

cmd_rollback() {
    local cur prev
    cur=$(target "$CUR"); prev=$(target "$PREV")
    [ -n "$cur" ] || die "还没有用 install.sh 装过，没有可以退的"
    [ -n "$prev" ] && [ -f "$LIB/$prev/mdnote.py" ] || die "没有上一版可以退（只装过一次，或者上一版的文件夹不在了）"
    [ "$prev" != "$cur" ] || die "上一版和现在是同一份，不用退"
    find_python
    "$PY" -IB "$SRC/verify_assets.py" "$LIB/$prev" || die "上一版不完整，保留现在的版本"
    if [ ! -f "$LIB/$prev/mdnote_proposals.py" ] && [ -f "$LIB/$cur/mdnote_proposals.py" ]; then
        "$PY" -IB "$LIB/$cur/verify_rollback.py" "$LIB/$prev" || die "请先核对文件，暂未退回"
        warn "旧版读取时可能写入。未登记的文档、尚未同步的记录和其他设备无法检查。"
    fi
    note_roots
    point "$CUR" "$prev"
    point "$PREV" "$cur"
    stop_old
    start_again
    say "退回去了：现在用的是 $(basename "$prev")，刚才那一版（$(basename "$cur")）还留着，再运行一次 ./install.sh rollback 就换回来"
    say "  开着的页面请刷新一下，才会用上这一版"
}

cmd_status() {
    local cur prev t pid ping v r
    cur=$(target "$CUR"); prev=$(target "$PREV")
    if [ -z "$cur" ]; then say "还没有用 install.sh 装过（$(short "$LIB") 里没有 current）"; return 1; fi
    note_roots
    say "MD 批注"
    say "  现在用的：$(basename "$cur")（$(short "$LIB/$cur")）"
    if [ -n "$prev" ]; then say "  上一版：$(basename "$prev")"; else say "  上一版：没有"; fi
    t=$(target "$LINK")
    if [ "$t" = "$CUR/mdnote.py" ]; then say "  命令：$(short "$LINK")"
    elif [ -n "$t" ]; then say "  命令：$(short "$LINK") 指向别处（$(short "$t")）"
    else say "  命令：没有装"; fi
    if [ "${MDNOTE_NO_APP:-}" != 1 ]; then
        t=$(plist "$APP/Contents/Info.plist" MDNoteScript)
        if [ -z "$t" ]; then say "  应用：没有装"
        elif [ "$t" = "$CUR/mdnote.py" ]; then say "  应用：$(short "$APP")（应用自己的版本 $(plist "$APP/Contents/Info.plist" CFBundleShortVersionString)）"
        else say "  应用：$(short "$APP") 指向别处（$(short "$t")）"; fi
    fi
    ping=$(ping_); v=$(printf '%s' "$ping" | field version); r=$(printf '%s' "$ping" | field release)
    pid=$(listener)
    if [ -z "$v" ] && [ -n "$pid" ]; then say "  服务：没有在运行；端口 $PORT 被别的程序占着"
    elif [ -z "$v" ]; then say "  服务：没有在运行（端口 ${PORT}）"
    elif [ -n "$pid" ] && is_ours "$pid"; then say "  服务：正在运行，版本 $v${r:+（${r}）}，端口 $PORT"
    else say "  服务：端口 $PORT 上有一个 MD 批注在运行（版本 $v${r:+，$r}），不是从这里装的那一份"; fi
}

cmd_uninstall() {
    local t pid
    sweep                                                      # 装到一半被打断留下的半成品也一起收走
    note_roots uninstall
    stop_old
    for pid in $(own_servers); do                              # 文件夹要删了：从里面启动的服务，不管在哪个端口，都先停下
        stop_pid "$pid" || warn "注意：有一个服务没有停下来（进程 ${pid}）"
    done
    case "$APP_IS" in
        mine) rm -rf "${APP:?}"; say "应用删掉了：$(short "$APP")" ;;
        other) warn "注意：应用 $(short "$APP") 指向别处（$(short "$(plist "$APP/Contents/Info.plist" MDNoteScript)")），没有动它" ;;
        foreign) warn "注意：$(short "$APP") 不是这个工具装的应用，没有动它" ;;
    esac
    t=$(target "$LINK")
    if [ -L "$LINK" ]; then
        case "$t" in "$CUR/mdnote.py") rm -f "$LINK"; say "命令删掉了：$(short "$LINK")" ;; *) warn "注意：$(short "$LINK") 指向别处，没有动它" ;; esac
    fi
    if [ -d "$LIB" ]; then
        case "$LIB" in */lib/md-notes) rm -rf "${LIB:?}"; say "装的那几份删掉了：$(short "$LIB")" ;; *) die "路径不对，没有删：$LIB" ;; esac
    fi
    say "卸载好了。你的笔记、旁边的批注文件、图片和 ~/.local/share/md-notes 里的记录都没有动。"
}

main() {
    case "${1:-install}" in
        install) cmd_install ;;
        rollback) cmd_rollback ;;
        status) cmd_status ;;
        uninstall) cmd_uninstall ;;
        *) warn "用法：./install.sh [install|rollback|status|uninstall]"; return 2 ;;
    esac
}

main "$@"; exit $?
