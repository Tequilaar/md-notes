"""命令行自己的几件事：todo 说不说批注少了几条、帮助里写的命令能不能照着用、端口和数据文件夹怎么定。只用临时文件夹里自编的内容。"""
import contextlib, io, os, plistlib, re, socket, subprocess, sys, tempfile, unittest, urllib.request
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote, mdnote_core as core, mdnote_ops as ops
from tests.core_fixture import Base

ROOT = Path(__file__).resolve().parents[1]


def cli(*a):
    out, keep = io.StringIO(), ops.KEEP
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = mdnote.main(list(a))
    finally:
        ops.KEEP = keep                                            # 命令行会把它关掉（只看不记）；真用的时候一条命令一个进程，这里要自己放回去
    return rc, out.getvalue()


class Todo(Base):
    def test_says_how_many_comment_lines_are_missing(self):
        for i in range(3):
            ops.comment(self.d, "user", "L-01", f"第 {i} 条")
        ops.maintain(self.d)                                       # 服务处理了写请求，本机就有第二份
        rc, out = cli("todo", str(self.p))
        self.assertEqual(rc, 0, out)
        self.assertNotIn("补回来", out)
        self.d.log.write_text("", encoding="utf-8")
        files = lambda: {p: p.read_bytes() for p in (*Path(os.environ["MDNOTE_DATA"]).rglob("*"), *self.p.parent.rglob("*")) if p.is_file()}
        before = files()
        rc, out = cli("todo", str(self.p))
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"少了 3 条.*「补回来」")
        self.assertEqual(files(), before, "只说，不替用户补，什么都不写")


class Help(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for guard in (mock.patch.dict(os.environ, MDNOTE_DATA=tmp.name, MDNOTE_PORT="49392"),
                      mock.patch.object(mdnote, "notify", return_value=None),
                      mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("帮助不应联网"))):
            guard.start()
            self.addCleanup(guard.stop)

    def test_commands_in_the_overview_can_be_used_as_written(self):
        """帮助最上面那几行里的命令：照着填上，参数要对得上。"""
        seen = []
        for args in re.findall(r"mdnote ((?:open|todo|show|reply)\b.*?)(?:  |$)", mdnote.__doc__, re.M):
            name, *rest = [x.strip("[]") for x in args.split()]
            with mock.patch.object(mdnote, "cmd_" + name, lambda a: 0):
                rc, out = cli(name, *rest)
            self.assertEqual((args, rc), (args, 0), out)
            seen.append(name)
        self.assertEqual(seen, ["open", "todo", "show", "reply"])
        self.assertNotIn("打开网页", mdnote.__doc__)


class Port(unittest.TestCase):
    """安装时换过端口（写在应用里）：命令不写 MDNOTE_PORT 也要找对。"""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        self.app = self.tmp / "MD 批注.app"
        (self.app / "Contents").mkdir(parents=True)
        self.built(18950)
        env = {k: v for k, v in os.environ.items() if not k.startswith("MDNOTE_")}
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(mdnote, "APP", self.app), mock.patch.object(core, "data_dir", lambda: self.tmp / "data")):
            p.start()
            self.addCleanup(p.stop)

    def built(self, port):
        with open(self.app / "Contents/Info.plist", "wb") as f:
            plistlib.dump({"MDNoteWindow": True, **({"MDNotePort": port} if port is not None else {})}, f)

    def start(self):
        """start() 会怎么起服务。不真的运行任何东西：第一次问没有服务，起过以后就有了。"""
        ran, ping = [], lambda port, *a: {"app": "mdnote"} if ran else None
        with mock.patch.object(mdnote, "ping", ping), mock.patch.object(mdnote.time, "sleep"), mock.patch.object(mdnote.subprocess, "run", lambda a, **k: ran.append(a)), \
                mock.patch.object(mdnote.subprocess, "Popen", lambda a, **k: ran.append(a)):
            return mdnote.start(), ran[0]

    def test_the_port_the_app_was_built_with(self):
        port, ran = self.start()
        self.assertEqual((port, ran[0], ran[4]), (18950, "open", "http://127.0.0.1:18950/api/ping"))
        self.assertEqual((mdnote.window_app(18950), mdnote.window_app(core.DEFAULT_PORT)), (self.app, None))
        for odd in (None, 0, "x"):                                 # 没写、写得不对：默认的端口
            self.built(odd)
            self.assertEqual(mdnote.usual_port(), core.DEFAULT_PORT)

    def test_an_explicit_port_or_data_folder_still_wins(self):
        with mock.patch.dict(os.environ, {"MDNOTE_PORT": "18951"}):
            port, ran = self.start()
        self.assertEqual((port, ran[-3:]), (18951, ["serve", "--port", "18951"]))
        with mock.patch.dict(os.environ, {"MDNOTE_DATA": str(self.tmp / "data")}):
            self.assertEqual(mdnote.usual_port(), core.DEFAULT_PORT)


class RelativeData(unittest.TestCase):
    def test_command_and_service_use_the_same_folder(self):
        """MDNOTE_DATA 写成相对路径：命令和它启动的服务用的是同一个文件夹，服务认得刚打开的文件，也停得掉。"""
        with tempfile.TemporaryDirectory() as t, socket.socket() as s:
            t = Path(os.path.realpath(t))
            (t / "home").mkdir(); (t / "work").mkdir()
            (t / "work/t.md").write_text("# T\n\nx\n", encoding="utf-8")
            s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
            env = {"PATH": os.environ["PATH"], "HOME": str(t / "home"), "MDNOTE_DATA": "rel", "MDNOTE_PORT": str(port), "MDNOTE_OPEN_DRYRUN": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            run = lambda *a: subprocess.run([sys.executable, str(ROOT / "mdnote.py"), *a], env=env, cwd=t / "work", capture_output=True, text=True, timeout=60)
            try:
                r = run("open", "--no-browser", "t.md")
                self.assertEqual(r.returncode, 0, r.stderr)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/files", timeout=5) as x:
                    self.assertIn('"name": "t"', x.read().decode("utf-8"))
                self.assertIn("已停止", run("stop").stdout)
                self.assertFalse((t / "home/rel").exists())
            finally:
                for d in ("work", "home"):                          # 没停掉的，按它自己记下的进程号停
                    pid = core.read_json(t / d / "rel/server.json", {}).get("pid")
                    if pid:
                        with contextlib.suppress(OSError):
                            os.kill(pid, 15)


if __name__ == "__main__":
    unittest.main()
