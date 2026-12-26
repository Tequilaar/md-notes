"""install.sh 的演练：装、再装、退回、卸载。全在临时文件夹里，用临时的端口。

不碰真的 ~/.local、/Applications、~/.local/share/md-notes 和 8802 端口：每次调用都给了临时的
MDNOTE_PREFIX、MDNOTE_APPDIR、MDNOTE_DATA、MDNOTE_PORT 和 HOME，并且不真的打开应用（MDNOTE_OPEN_DRYRUN）。
"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mdnote_core as core

SKIP = shutil.ignore_patterns(".git", "build.noindex", "__pycache__", "*.pyc", ".DS_Store", "node_modules")
GIT = shutil.which("git")
# 假的 app/build.sh：按约定（MDNOTE_SCRIPT、MDNOTE_PYTHON、MDNOTE_PORT、MDNOTE_APP_NAME；Info.plist 里写 MDNoteScript 和 MDNoteBuildHash；
# 最后一行输出应用的位置）造一个空壳应用，里面的程序只会等着。这样不用真的构建，也不会有窗口。
STUB = r'''#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
name="${MDNOTE_APP_NAME:-MD 批注}"; out="build.noindex/$name.app"
script="$MDNOTE_SCRIPT"; [ -z "${STUB_IGNORES_SCRIPT:-}" ] || script="$(cd .. && pwd)/mdnote.py"
hash=$(printf '%s|%s|%s|%s' "$script" "$MDNOTE_PYTHON" "${MDNOTE_PORT:-8802}" "$(cat stamp 2>/dev/null || true)" | shasum | cut -c1-12)
case "${1:-build}" in
    build) ;;
    hash) if [ -n "${STUB_HAS_HASH:-}" ]; then echo "$hash"; exit 0; else echo "用法：app/build.sh [build]" >&2; exit 1; fi ;;
    *) exit 1 ;;
esac
rm -rf "$out"; mkdir -p "$out/Contents/MacOS"; echo x >> builds
printf '#include <unistd.h>\nint main(void) { for (;;) pause(); }\n' > build.noindex/wait.c
cc -o "$out/Contents/MacOS/MDNotes" build.noindex/wait.c
cat > "$out/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleShortVersionString</key><string>9.0</string>
<key>MDNoteScript</key><string>$script</string>
<key>MDNotePython</key><string>$MDNOTE_PYTHON</string>
<key>MDNoteBuildHash</key><string>$hash</string>
</dict></plist>
EOF
echo "一些别的输出"
echo "$(pwd)/$out"
'''


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(port: int, path: str = "/api/ping"):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=1) as r:
            return r.read()
    except OSError:
        return None


def ping(port: int):
    b = get(port)
    return json.loads(b) if b else None


def until(f, secs: float = 8.0):
    end = time.time() + secs
    while time.time() < end:
        x = f()
        if x:
            return x
        time.sleep(0.1)
    return f()


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return True
    return False


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        t = self.tmp = Path(os.path.realpath(self.t.name))
        self.src = t / "源码 src"                                # 路径里有空格和中文
        shutil.copytree(ROOT, self.src, ignore=SKIP)
        self.prefix, self.apps, self.home, self.data = t / "前缀 prefix", t / "应用 apps", t / "home", t / "data"
        self.home.mkdir()
        self.lib, self.link, self.port = self.prefix / "lib/md-notes", self.prefix / "bin/mdnote", free_port()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "TMPDIR": str(t), "MDNOTE_PREFIX": str(self.prefix), "MDNOTE_APPDIR": str(self.apps),
                    "MDNOTE_NO_APP": "1", "MDNOTE_PORT": str(self.port), "MDNOTE_DATA": str(self.data), "MDNOTE_OPEN_DRYRUN": "1", "MDNOTE_PYTHON": sys.executable,
                    "MDNOTE_BUNDLE_ID": "local.md-notes.test", "MDNOTE_APP_NAME": "MD 批注 Test", "GIT_CONFIG_NOSYSTEM": "1"}
        self.md = t / "课程 I" / "笔记.md"
        self.md.parent.mkdir()
        self.md.write_text((ROOT / "tests/sample.md").read_text(encoding="utf-8"), encoding="utf-8")
        self.procs = []
        self.addCleanup(self.stop_all)

    def stop_all(self):
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
        pid = core.read_json(self.data / "server.json", {}).get("pid")      # 测试里通过命令启动的那个服务
        if pid and not gone(pid) and (ping(self.port) or {}).get("app") == "mdnote":
            os.kill(pid, 15)
            until(lambda: gone(pid), 5)

    def sh(self, *args, src=None, cwd=None, shell="/bin/bash", drop=(), **env):
        e = {k: v for k, v in {**self.env, **env}.items() if k not in drop}
        r = subprocess.run([shell, str((src or self.src) / "install.sh"), *args], env=e, cwd=cwd, capture_output=True, text=True, timeout=180)
        return r.returncode, r.stdout + r.stderr

    def cli(self, *args, **env):
        """装好的命令。用跑测试的这个 Python，不靠 PATH 里的。"""
        r = subprocess.run([sys.executable, str(self.link), *args], env={**self.env, **env}, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip()

    def serve(self, script, port, data):
        p = subprocess.Popen([sys.executable, str(script), "serve", "--port", str(port)], env={**self.env, "MDNOTE_DATA": str(data)},
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(p)
        self.assertTrue(until(lambda: ping(port)), "服务没有起来")
        return p

    def service(self):
        """像平时那样用命令把服务叫起来（在 MDNOTE_PORT 上），返回它的进程号。"""
        self.cli("open", "--no-browser", str(self.md))
        return core.read_json(self.data / "server.json", {})["pid"]

    def cur(self, name="current"):
        try:
            return os.readlink(self.lib / name)
        except OSError:
            return None

    def change(self, version=None, mark="x"):
        """源码改一点，下一次装出来就是另一份。"""
        js = self.src / "static/app.js"
        js.write_text(js.read_text(encoding="utf-8") + f"\n/* {mark} */\n", encoding="utf-8")
        if version:
            c = self.src / "mdnote_core.py"
            c.write_text(c.read_text(encoding="utf-8").replace(f'VERSION = "{core.VERSION}"', f'VERSION = "{version}"'), encoding="utf-8")


class Install(Base):
    def test_install_update_rollback_uninstall(self):
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        a = self.cur()
        self.assertRegex(a, rf"^releases/{core.VERSION}\+nogit\.[0-9a-f]{{7}}$")
        self.assertIn(a[9:], out)
        self.assertIsNone(self.cur("previous"))
        self.assertNotIn("刷新", out, "第一次装，没有开着的页面")
        self.assertIn("不在 PATH 里", out)
        self.assertEqual(os.readlink(self.link), str(self.lib / "current/mdnote.py"))
        self.assertEqual(self.cli("--version"), core.VERSION)
        for f in ("mdnote_core.py", "static/app.js", "static/katex/katex.min.js", "给AI的说明_MD批注.md", "install.sh"):
            self.assertEqual((self.lib / a / f).read_bytes(), (self.src / f).read_bytes(), f)
        rc, out = self.sh()                                     # 什么都没改再装一次：不多出一份，也不动 previous
        self.assertEqual((rc, self.cur(), self.cur("previous"), len(os.listdir(self.lib / "releases"))), (0, a, None, 1), out)
        self.assertIn("已经是这一版", out)

        # 从 A 启动两个服务：一个在别的端口（和这次安装无关的），一个是平时用的那个
        p2 = free_port()
        other = self.serve(self.link, p2, self.tmp / "data2")
        self.assertEqual(ping(p2)["release"], a[9:])
        js_a = get(p2, "/static/app.js")
        pid = self.service()
        self.assertEqual(ping(self.port)["release"], a[9:])

        # 第二版 B
        self.change("9.9", "B")
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        b = self.cur()
        self.assertRegex(b, r"^releases/9\.9\+nogit\.[0-9a-f]{7}$")
        self.assertIn("开着的页面请刷新一下", out)
        self.assertEqual((self.cur("previous"), self.cli("--version")), (a, "9.9"))
        self.assertTrue(until(lambda: gone(pid)), "平时用的旧服务应该被停掉")
        self.assertIsNone(ping(self.port))
        # current 换到 B 以后，从 A 启动的那个服务还是 A：版本、页面文件都没有变
        self.assertIsNone(other.poll())
        self.assertEqual((ping(p2)["version"], ping(p2)["release"]), (core.VERSION, a[9:]))
        self.assertEqual(get(p2, "/static/app.js"), js_a)
        self.assertNotIn(b"/* B */", js_a)
        self.assertIn(b'content="' + core.VERSION.encode() + b'"', get(p2, "/"))
        pid = self.service()                                    # 下一次启动，用的就是 B
        self.assertEqual((ping(self.port)["version"], ping(self.port)["release"]), ("9.9", b[9:]))
        self.assertIn(b"/* B */", get(self.port, "/static/app.js"))
        rc, out = self.sh("status")
        self.assertEqual(rc, 0, out)
        self.assertIn(b[9:], out)
        self.assertIn("正在运行，版本 9.9", out)

        # 退回 A，再退一次回到 B
        rc, out = self.sh("rollback")
        self.assertEqual((rc, self.cur(), self.cur("previous"), self.cli("--version")), (0, a, b, core.VERSION), out)
        self.assertTrue(until(lambda: gone(pid)), "退回以后旧服务也要停")
        self.assertEqual(self.sh("rollback")[0], 0)
        self.assertEqual((self.cur(), self.cur("previous")), (b, a))

        # 端口上是别的程序：不动它
        alien = subprocess.Popen([sys.executable, "-m", "http.server", str(self.port), "--bind", "127.0.0.1"], cwd=str(self.home), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(alien)
        self.assertTrue(until(lambda: get(self.port, "/")))
        rc, out = self.sh("rollback")
        self.assertEqual(rc, 0, out)
        self.assertIn("没有动它", out)
        self.assertIsNone(alien.poll())
        self.assertIn("被别的程序占着", self.sh("status")[1])

        # 卸载：装的东西没了；笔记、批注文件、本机的记录原样
        log = self.md.with_name("笔记.批注.jsonl")
        log.write_text('{"id":"c-1","at":"2026-01-01T00:00:00.000Z","by":"user","t":"comment","unit":"","text":"留着"}\n', encoding="utf-8")
        before = {str(p.relative_to(self.tmp)): p.read_bytes() for d in (self.data, self.md.parent) for p in d.rglob("*") if p.is_file() and p.name not in ("server.json", "server.log")}
        rc, out = self.sh("uninstall")
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.lib.exists() or self.link.exists() or self.link.is_symlink())
        self.assertTrue(until(lambda: other.poll() is not None), "卸载时，从这个文件夹启动的服务都要停")
        self.assertIsNone(alien.poll())
        after = {str(p.relative_to(self.tmp)): p.read_bytes() for d in (self.data, self.md.parent) for p in d.rglob("*") if p.is_file() and p.name not in ("server.json", "server.log")}
        self.assertEqual(before, after)
        self.assertTrue(before)
        self.assertEqual(self.sh("status")[0], 1)
        self.assertNotEqual(self.sh("rollback")[0], 0)
        self.assertEqual([n for n in os.listdir(self.home) if n != "Library"], [], "不该往家目录里装任何东西")      # Library：有的 Python 自己会建缓存

    def test_keeps_three_newest_and_what_is_in_use(self):
        names = []
        for i in range(2):
            self.change(mark=f"v{i}")
            self.assertEqual(self.sh()[0], 0)
            names.append(self.cur()[9:])
        p2 = free_port()
        used = self.serve(self.lib / "releases" / names[0] / "mdnote.py", p2, self.tmp / "data2")      # 第一份有服务在用
        # 第二份也有服务在用，可它们是通过命令的链接、通过 current 启动的（应用就是这样启动服务的）：命令行里看不出是哪一份
        p3, p4 = free_port(), free_port()
        by_link, by_cur = self.serve(self.link, p3, self.tmp / "data3"), self.serve(self.lib / "current/mdnote.py", p4, self.tmp / "data4")
        for i in range(2, 6):
            self.change(mark=f"v{i}")
            self.assertEqual(self.sh()[0], 0)
            names.append(self.cur()[9:])
        have = set(os.listdir(self.lib / "releases"))
        self.assertEqual(have, {*names[:2], *names[-3:]}, "留最新的三份，正在用的那两份也不删")
        self.assertEqual((self.cur()[9:], self.cur("previous")[9:]), (names[-1], names[-2]))
        self.assertEqual(ping(p2)["release"], names[0])
        for port in (p3, p4):
            self.assertEqual(ping(port)["release"], names[1])
            self.assertIn(b"mdnote-version", get(port, "/") or b"", "它用的那一份被删了，页面就出不来")
            self.assertIn(b"/* v1 */", get(port, "/static/app.js") or b"")
        for p in (used, by_link, by_cur):
            p.terminate(); p.wait(5)
        self.change(mark="last")
        self.assertEqual(self.sh()[0], 0)
        self.assertEqual(set(os.listdir(self.lib / "releases")), {*names[-2:], self.cur()[9:]})
        self.sh("rollback")                                     # previous 比最新的三份旧时也留着
        for i in range(3):
            self.change(mark=f"w{i}")
            self.assertEqual(self.sh()[0], 0)
        self.assertIn(self.cur("previous")[9:], os.listdir(self.lib / "releases"))
        self.assertEqual([n for n in os.listdir(self.lib / "releases") if n.startswith(".")], [])

    def test_a_broken_copy_is_never_switched_to(self):
        self.assertEqual(self.sh()[0], 0)
        a = self.cur()
        c = self.src / "mdnote_core.py"
        c.write_text(c.read_text(encoding="utf-8") + "\nthis is not python\n", encoding="utf-8")
        rc, out = self.sh()
        self.assertNotEqual(rc, 0)
        self.assertIn("没有换上去", out)
        self.assertEqual((self.cur(), self.cli("--version"), os.listdir(self.lib / "releases")), (a, core.VERSION, [a[9:]]))
        # 坏的是服务用的那个文件：mdnote --version 用不到它，照样要查出来，而且不能把正在运行的好服务停掉
        shutil.copy(ROOT / "mdnote_core.py", c)
        pid = self.service()
        srv = self.src / "mdnote_server.py"
        srv.write_text(srv.read_text(encoding="utf-8") + "\ndef broken(:\n", encoding="utf-8")
        rc, out = self.sh()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("没有换上去", out)
        self.assertIn("SyntaxError", out)
        self.assertEqual((self.cur(), os.listdir(self.lib / "releases"), gone(pid)), (a, [a[9:]], False))
        self.assertEqual(ping(self.port)["release"], a[9:])
        shutil.copy(ROOT / "mdnote_server.py", srv)
        (self.src / "static/index.html").unlink()                 # 页面文件没拷全
        rc, out = self.sh()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("static/index.html", out)
        self.assertEqual((self.cur(), gone(pid)), (a, False))

    def test_old_python_is_refused(self):
        fake = self.tmp / "python3"
        fake.write_text("#!/bin/sh\nexit 1\n")
        fake.chmod(0o755)
        rc, out = self.sh(MDNOTE_PYTHON=str(fake))
        self.assertNotEqual(rc, 0)
        self.assertIn("3.9", out)
        self.assertFalse((self.lib / "current").exists())

    def test_takes_over_from_the_1_2_layout(self):
        """1.2 的装法：命令直接链接到源码文件夹里的 mdnote.py，服务也是从那里启动的。"""
        old = self.tmp / "旧 old"
        shutil.copytree(self.src, old)
        self.link.parent.mkdir(parents=True)
        os.symlink(old / "mdnote.py", self.link)
        pid = self.service()
        self.assertEqual(ping(self.port)["release"], "")
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertEqual(os.readlink(self.link), str(self.lib / "current/mdnote.py"))
        self.assertTrue(until(lambda: gone(pid)), "从旧位置启动的服务应该被停掉")
        self.assertIn("已经改成指向新装的这一份", out)
        self.service()
        self.assertEqual(ping(self.port)["release"], self.cur()[9:])
        self.assertTrue((old / "mdnote.py").exists())

    def test_a_foreign_command_is_left_alone(self):
        self.link.parent.mkdir(parents=True)
        self.link.write_text("别人的程序\n", encoding="utf-8")
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertIn("没有动它", out)
        self.assertEqual(self.link.read_text(encoding="utf-8"), "别人的程序\n")
        self.assertEqual(self.sh("uninstall")[0], 0)
        self.assertTrue(self.link.exists())

    def test_status_and_uninstall_when_there_is_no_app(self):
        """没有装应用的电脑（比如没有 swiftc）：status 要说「没有装」；应用的位置上放着别的东西时，不当成自己的。"""
        self.assertEqual(self.sh()[0], 0)
        rc, out = self.sh("status", drop=("MDNOTE_NO_APP",))
        self.assertEqual(rc, 0, out)
        self.assertIn("应用：没有装", out)
        self.assertNotIn("File Doesn", out)
        self.assertNotIn("指向别处", out)
        self.assertFalse(self.apps.exists(), "看一眼状态，不该建出任何东西")
        mine = self.apps / "MD 批注 Test.app" / "我的东西.txt"      # 同名的文件夹，里面没有 Info.plist：不是这个工具装的
        mine.parent.mkdir(parents=True)
        mine.write_text("留着", encoding="utf-8")
        rc, out = self.sh("uninstall", drop=("MDNOTE_NO_APP",))
        self.assertEqual(rc, 0, out)
        self.assertIn("不是这个工具装的应用", out)
        self.assertEqual(mine.read_text(encoding="utf-8"), "留着")

    def test_relative_prefix_and_sh(self):
        """前缀写成相对路径：链接里记的要是完整路径。写成 sh install.sh 也能用。"""
        rc, out = self.sh(cwd=str(self.tmp), shell="/bin/sh", MDNOTE_PREFIX="相对 rel/", MDNOTE_APPDIR="相对 apps")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("syntax error", out)
        link = self.tmp / "相对 rel/bin/mdnote"
        self.assertEqual(os.readlink(link), str(self.tmp / "相对 rel/lib/md-notes/current/mdnote.py"))
        r = subprocess.run([sys.executable, str(link), "--version"], env=self.env, capture_output=True, text=True, cwd=str(self.home))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, core.VERSION), r.stderr)
        rc, out = self.sh("status", cwd=str(self.tmp), shell="/bin/sh", MDNOTE_PREFIX="相对 rel", MDNOTE_APPDIR="相对 apps")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"命令：{link}", out)
        self.assertEqual(self.sh("uninstall", cwd=str(self.tmp), MDNOTE_PREFIX="相对 rel", MDNOTE_APPDIR="相对 apps")[0], 0)
        self.assertFalse(link.is_symlink() or (self.tmp / "相对 rel/lib/md-notes").exists())

    def test_path_hint_says_how(self):
        line = """echo 'export PATH="$HOME/.local/bin:$PATH"' >> """
        rc, out = self.sh(MDNOTE_PREFIX=str(self.home / ".local"), SHELL="/bin/zsh")      # 默认的位置（这里的家目录是临时的）
        self.assertEqual(rc, 0, out)
        self.assertIn(line + "~/.zshrc\n", out)
        self.assertIn("~/.local/bin/mdnote", out)
        self.assertIn(line + "~/.zshrc\n", self.sh(MDNOTE_PREFIX=str(self.home / ".local"), drop=("SHELL",))[1])      # 没说用的是哪个 shell：按 macOS 默认的
        self.assertIn(line + "~/.bash_profile\n", self.sh(MDNOTE_PREFIX=str(self.home / ".local"), SHELL="/bin/bash")[1])
        other = self.sh(MDNOTE_PREFIX=str(self.home / ".local"), SHELL="/opt/homebrew/bin/fish")[1]      # 别的 shell 写法不一样：只说要做什么
        self.assertNotIn("echo '", other)
        self.assertIn("把 ~/.local/bin 加进 PATH", other)
        rc, out = self.sh(MDNOTE_PREFIX=str(self.home / ".local"), PATH=f"{self.home}/.local/bin:{os.environ['PATH']}")
        self.assertNotIn("不在 PATH 里", out)

    def test_an_interrupted_install_is_finished_by_the_next_run(self):
        """上一次装到一半被强行打断：current 已经换了，旧服务却还在运行；还留下了半成品。再运行一次要收拾干净。"""
        self.assertEqual(self.sh()[0], 0)
        a = self.cur()
        self.change(mark="B")
        self.assertEqual(self.sh()[0], 0)
        b = self.cur()
        old = self.serve(self.lib / a / "mdnote.py", self.port, self.data)      # 和「换完链接就断了」一样：端口上还是 A 的服务
        self.assertEqual(ping(self.port)["release"], a[9:])
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        junk = [self.lib / f"releases/.tmp-{dead.pid}", self.lib / f"current.new.{dead.pid}", self.lib / f"previous.new.{dead.pid}", self.link.with_name(f"mdnote.new.{dead.pid}")]
        live = [self.lib / f"releases/.tmp-{os.getpid()}", self.lib / f"current.new.{os.getpid()}"]      # 进程还在的（另一个正在装的）不动
        for f in (junk[0], live[0]):
            (f / "static").mkdir(parents=True)
            (f / "mdnote.py").write_text("x")
        for f in (*junk[1:], live[1]):
            os.symlink("releases/x", f)
        rc, out = self.sh()
        self.assertEqual((rc, self.cur()), (0, b), out)
        self.assertIn("已经是这一版", out)
        self.assertTrue(until(lambda: old.poll() is not None), "还在运行的旧服务，这一回要停掉")
        self.assertIn("开着的页面请刷新一下", out)
        self.assertEqual([f.name for f in junk if f.exists() or f.is_symlink()], [])
        self.assertTrue(live[0].is_dir() and live[1].is_symlink())
        self.assertEqual(sorted(n for n in os.listdir(self.lib / "releases") if not n.startswith(".")), sorted([a[9:], b[9:]]))
        pid = self.service()                                         # 现在运行的是 B：再装一次什么都不停
        rc, out = self.sh()
        self.assertEqual((rc, gone(pid)), (0, False), out)
        self.assertNotIn("刷新", out)

    @unittest.skipUnless(GIT, "没有 git")
    def test_a_copy_inside_someone_elses_git_repository(self):
        """下载的一份（没有 .git）放在别人的 git 仓库里面，比如家目录用 git 管着：不照那个仓库的清单来。"""
        g = lambda *a: subprocess.run([GIT, "-c", "user.name=test", "-c", "user.email=test", *a], cwd=self.tmp / "outer", env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        for ignore in ("*\n", "别的/\n"):                           # 那个仓库忽略了这里；没有忽略
            outer = self.tmp / "outer"
            src = outer / "下载" / "md-notes"
            shutil.copytree(self.src, src)
            (outer / ".gitignore").write_text(ignore, encoding="utf-8")
            g("init", "-q"); g("add", "-f", ".gitignore"); g("commit", "-q", "-m", "x")
            rc, out = self.sh(src=src)
            self.assertEqual(rc, 0, out)
            self.assertRegex(self.cur(), rf"^releases/{core.VERSION}\+nogit\.[0-9a-f]{{7}}$")
            self.assertEqual((self.lib / self.cur() / "static/app.js").read_bytes(), (src / "static/app.js").read_bytes())
            self.assertEqual(self.sh("uninstall")[0], 0)
            shutil.rmtree(outer)

    @unittest.skipUnless(GIT, "没有 git")
    def test_names_in_a_git_checkout(self):
        g = lambda *a: subprocess.run([GIT, "-c", "user.name=test", "-c", "user.email=test", *a], cwd=self.src, env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        (self.src / ".gitignore").write_text("app/build.noindex/\n__pycache__/\n*.pyc\n.DS_Store\n忽略的.txt\n", encoding="utf-8")
        g("init", "-q"); g("add", "-A"); g("commit", "-q", "-m", "x")
        sha = g("rev-parse", "--short=7", "HEAD")
        self.assertEqual(self.sh()[0], 0)
        self.assertEqual(self.cur(), f"releases/{core.VERSION}+{sha}")
        (self.src / "新写的.py").write_text("x = 1\n", encoding="utf-8")        # 还没提交的新文件要带上，被忽略的不带
        (self.src / "忽略的.txt").write_text("x", encoding="utf-8")
        (self.src / "LICENSE").unlink()                                          # 工作区里删掉的不带
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        d = self.cur()
        self.assertRegex(d, rf"^releases/{core.VERSION}\+{sha}\.dirty\.[0-9a-f]{{7}}$")
        self.assertEqual(self.cur("previous"), f"releases/{core.VERSION}+{sha}")
        have = set(os.listdir(self.lib / d))
        self.assertTrue({"新写的.py", "mdnote.py", "static"} <= have and not {"忽略的.txt", "LICENSE", ".git"} & have, have)
        self.assertTrue((self.lib / f"releases/{core.VERSION}+{sha}/LICENSE").exists(), "装好的那一份不再改动")
        (self.src / "新写的.py").write_text("x = 2\n", encoding="utf-8")        # 再改：又是新的一份，不去改已经装好的
        self.assertEqual(self.sh()[0], 0)
        self.assertNotEqual(self.cur(), d)
        self.assertEqual((self.lib / d / "新写的.py").read_text(), "x = 1\n")


@unittest.skipUnless(shutil.which("cc") and shutil.which("swiftc"), "没有编译器")
class App(Base):
    """应用那一步，用假的 build.sh。真的应用由 tests/app.sh 测。"""

    def setUp(self):
        super().setUp()
        (self.src / "app/build.sh").write_text(STUB, encoding="utf-8")
        del self.env["MDNOTE_NO_APP"]
        self.app = self.apps / "MD 批注 Test.app"
        self.plist = lambda k: subprocess.run(["/usr/libexec/PlistBuddy", "-c", f"Print :{k}", str(self.app / "Contents/Info.plist")], capture_output=True, text=True).stdout.strip()

    def test_app_is_replaced_only_when_its_inputs_change(self):
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.plist("MDNoteScript"), str(self.lib / "current/mdnote.py"))
        self.assertEqual(self.plist("MDNotePython"), sys.executable)
        mark = self.app / "Contents/还是原来那个"
        mark.write_text("x")
        self.assertEqual(self.sh()[0], 0)                        # 什么都没变
        self.change("9.9", "B")                                  # 只改了 Python 和页面：应用不换
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertTrue(mark.exists(), "应用的输入没变，就不该换掉装着的应用")
        self.assertEqual(self.cli("--version"), "9.9")
        self.assertIn("MD 批注 Test.app", self.sh("status")[1])

        running = subprocess.Popen([str(self.app / "Contents/MacOS/MDNotes")])      # 应用开着，这回它的输入变了
        self.procs.append(running)
        time.sleep(0.3)
        (self.src / "app/stamp").write_text("2")
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertFalse(mark.exists(), "输入变了，应用要换成新的")
        self.assertTrue(until(lambda: running.poll() is not None), "换应用之前要让旧的退出")
        self.assertIn("演练：没有真的重新打开应用", out)
        self.assertIn("应用装好了", out)

        self.assertEqual(self.sh("uninstall")[0], 0)
        self.assertFalse(self.app.exists() or self.lib.exists())

    def test_half_built_app_left_by_an_interrupted_install_is_cleared(self):
        """换应用换到一半被强行打断，会在应用文件夹里留下一个名字以点开头的半成品。下次安装清掉它；别的进程正在装的那个、还有不管应用的那种安装，都不碰它。"""
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        stale, live = self.apps / f".MD 批注 Test.new-{dead.pid}.app", self.apps / f".MD 批注 Test.new-{os.getpid()}.app"
        for f in (stale, live):
            (f / "Contents").mkdir(parents=True)
        self.assertEqual(self.sh(MDNOTE_NO_APP="1")[0], 0)
        self.assertTrue(stale.exists() and live.exists(), "说了不管应用，就不该去动应用文件夹")
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertFalse(stale.exists())
        self.assertTrue(live.exists() and self.app.exists())

    def test_unchanged_app_is_not_even_rebuilt_when_build_sh_can_tell(self):
        builds = lambda: len((self.src / "app/builds").read_text().split())
        self.assertEqual(self.sh(STUB_HAS_HASH="1")[0], 0)
        self.assertEqual(builds(), 1)
        self.change(mark="B")
        rc, out = self.sh(STUB_HAS_HASH="1")
        self.assertEqual((rc, builds()), (0, 1), out)             # build.sh 说得出指纹：一样就不构建
        self.assertEqual(self.sh()[0], 0)
        self.assertEqual(builds(), 2)                             # 说不出：构建一次来比，但装着的那个不换
        (self.src / "app/stamp").write_text("2")
        rc, out = self.sh(STUB_HAS_HASH="1")
        self.assertEqual((rc, builds()), (0, 3), out)
        self.assertIn("应用装好了", out)

    def test_python_only_update_restarts_a_running_app(self):
        self.assertEqual(self.sh()[0], 0)
        running = subprocess.Popen([str(self.app / "Contents/MacOS/MDNotes")])
        self.procs.append(running)
        time.sleep(0.3)
        self.change(mark="B")
        rc, out = self.sh()
        self.assertEqual(rc, 0, out)
        self.assertTrue(until(lambda: running.poll() is not None), "换了版本：开着的应用要退出再打开，服务才会用新的一份")
        self.assertIn("演练：没有真的重新打开应用", out)
        self.assertNotIn("应用装好了", out)

    def test_build_that_ignores_the_contract_is_not_installed(self):
        rc, out = self.sh(STUB_IGNORES_SCRIPT="1")              # 像 1.2 的 build.sh：把源码文件夹的路径写进应用
        self.assertEqual(rc, 1, out)
        self.assertIn("还不认 MDNOTE_SCRIPT", out)
        self.assertFalse(self.app.exists())
        self.assertEqual(self.cli("--version"), core.VERSION)     # 命令照样装好了

    def test_someone_elses_app_is_left_alone(self):
        (self.app / "Contents").mkdir(parents=True)
        (self.app / "Contents/Info.plist").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>CFBundleName</key><string>别的</string></dict></plist>\n', encoding="utf-8")
        rc, out = self.sh()
        self.assertEqual(rc, 1, out)
        self.assertIn("不是这个工具装的应用", out)
        self.assertEqual(os.listdir(self.app / "Contents"), ["Info.plist"])
        self.sh("uninstall")
        self.assertTrue(self.app.exists())


if __name__ == "__main__":
    unittest.main()
