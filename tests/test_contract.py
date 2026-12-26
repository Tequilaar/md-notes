"""约定：几处必须一致、文字说不牢的东西，用测试钉住。都很小，跑得快。

1. 两边都有的常数一样（Python 和页面；最低 Python 版本的几处写法）
2. 谁能引用谁（core 只用标准库；ops 只引用 core；服务和命令行引用它们；谁也不引用命令行）
3. 说明里写到的命令都真的有；每个命令都在「给AI的说明」或 README 里提到
4. /api/ping 有别的程序要读的那几项
5. CHANGELOG 最上面发布的版本 = core.VERSION
6. 1.2 版的代码读得了现在写下的东西（tests/oldreader.py）
另外：公开仓库里不该出现的东西（个人路径、邮箱、不相干的网址）。
"""
import argparse, ast, contextlib, io, json, os, re, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.request
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mdnote_core as core, mdnote_ops as ops
from tests import oldreader
from tests.test_core import SHEET

GUIDE = "给AI的说明_MD批注.md"
MODULES = ("mdnote_core", "mdnote_ops", "mdnote_tikz", "mdnote_server", "mdnote")
MAY_IMPORT = {"mdnote_core": set(), "mdnote_ops": {"mdnote_core"}, "mdnote_tikz": {"mdnote_core"},
              "mdnote_server": {"mdnote_core", "mdnote_ops", "mdnote_tikz"}, "mdnote": {"mdnote_core", "mdnote_ops", "mdnote_server", "mdnote_tikz"}}


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def js_list(src: str, name: str) -> list:
    m = re.search(r"\b(?:const|,)\s*" + name + r"\s*=\s*\[([^\]]*)\]", src)
    assert m, f"在 JS 里没有找到 {name}"
    return re.findall(r"'([^']*)'", m[1])


def js_keys(src: str, name: str) -> list:
    m = re.search(r"\b(?:const|,)\s*" + name + r"\s*=\s*\{([^}]*)\}", src)
    assert m, f"在 JS 里没有找到 {name}"
    return re.findall(r"(\w+)\s*:", m[1])


def tracked() -> list:
    """仓库里的文件（不算第三方的和构建出来的）。"""
    git = shutil.which("git")
    r = subprocess.run([git, "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True) if git else None
    names = r.stdout.decode().split("\0") if r and r.returncode == 0 and r.stdout else [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file()]
    skip = ("static/katex/", "static/markdown-it/", "app/build.noindex/", ".git/")
    return [n for n in names if n and not n.startswith(skip) and "__pycache__" not in n and (ROOT / n).is_file()]


def subcommands() -> list:
    """mdnote 现在有哪些命令：让它照常建好命令表，记下名字。"""
    import mdnote
    names, add, keep = [], argparse._SubParsersAction.add_parser, ops.KEEP

    def rec(self, name, **kw):
        names.append(name)
        return add(self, name, **kw)
    try:
        with mock.patch.object(argparse._SubParsersAction, "add_parser", rec), contextlib.redirect_stderr(io.StringIO()), contextlib.suppress(SystemExit):
            mdnote.main([])
    finally:
        ops.KEEP = keep
    return names


class Constants(unittest.TestCase):
    def test_labels_kinds_and_agents_are_the_same_on_both_sides(self):
        app, render = read("static/app.js"), read("static/render.js")
        self.assertEqual(js_list(render, "LABELS"), list(core.LABELS))
        self.assertIn("LABELS = R.LABELS", app, "页面的标签要从 render.js 拿，不另写一份")
        self.assertEqual(js_list(app, "KINDS"), list(ops.KINDS))
        import mdnote
        for who in (js_keys(app, "WHO"), list(mdnote.WHO)):
            self.assertEqual(who, ["user", *core.AGENTS, "tool"])

    def test_the_page_gets_version_and_guide_from_the_server(self):
        import mdnote_server as srv
        page, app = read("static/index.html"), read("static/app.js")
        for k in ("{{TOKEN}}", "{{VERSION}}", "{{RELEASE}}", "{{GUIDE}}"):
            self.assertEqual(page.count(k), 1, k)
        self.assertIn("meta[name=mdnote-version]", app)
        self.assertIn("meta[name=mdnote-release]", app)
        self.assertTrue((ROOT / srv.GUIDE).is_file())
        self.assertEqual(srv.GUIDE, GUIDE)
        self.assertRegex(core.VERSION, r"^\d+\.\d+(\.\d+)?$")
        self.assertNotIn(core.VERSION, app + page, "版本号只写在 mdnote_core.VERSION 一处")

    def test_minimum_python_is_written_the_same_everywhere(self):
        sh, cli = read("install.sh"), read("mdnote.py")
        m = re.search(r'^MIN="(\d+)\.(\d+)"$', sh, re.M)
        self.assertTrue(m)
        want = f"({m[1]}, {m[2]})"
        self.assertIn(f"sys.version_info >= {want}", sh)
        self.assertIn(f"sys.version_info < {want}", cli)
        self.assertIn(f"sys.version_info >= {want}", read("tests/run.sh"))
        for doc in ("README.md", "AGENTS.md"):
            self.assertIn(f"Python {m[1]}.{m[2]}", read(doc), doc)
        self.assertTrue(cli.startswith("#!/usr/bin/env python3\n"))
        self.assertGreaterEqual(sys.version_info[:2], (int(m[1]), int(m[2])))


class Imports(unittest.TestCase):
    def test_direction(self):
        std = getattr(sys, "stdlib_module_names", None)          # 3.10 起才有；没有就只查自己人之间的方向
        for name in MODULES:
            tree, seen = ast.parse(read(name + ".py")), set()
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    seen |= {a.name.split(".")[0] for a in n.names}
                elif isinstance(n, ast.ImportFrom):
                    self.assertEqual(n.level, 0, name)
                    seen.add(n.module.split(".")[0])
            ours = {m for m in seen if m.startswith("mdnote")}
            self.assertLessEqual(ours, MAY_IMPORT[name], f"{name} 不该引用 {sorted(ours - MAY_IMPORT[name])}")
            if std:
                self.assertEqual(sorted(seen - ours - set(std)), [], f"{name} 只能用标准库")

    def test_the_page_and_tests_do_not_reach_into_the_data_folder_layout(self):
        """页面只说 HTTP：静态文件里不出现本机记录文件夹的路径。"""
        for f in ("static/app.js", "static/render.js", "static/index.html"):
            self.assertNotIn(".local/share", read(f), f)


class Commands(unittest.TestCase):
    def test_every_command_in_the_guide_exists_and_every_command_is_documented(self):
        have, guide, readme = subcommands(), read(GUIDE), read("README.md")
        self.assertGreaterEqual(len(have), 14)
        self.assertEqual(len(have), len(set(have)))
        named = lambda text: set(re.findall(r"\bmdnote[ \t]+([a-z][a-z-]*)", text))
        self.assertEqual(sorted(named(guide) - set(have)), [], "「给AI的说明」里写了不存在的命令")
        self.assertEqual(sorted(named(readme) - set(have)), [], "README 里写了不存在的命令")
        self.assertEqual(sorted(set(have) - named(guide) - named(readme)), [], "这些命令哪份说明里都没提")

    def test_flags_of_moved_are_the_documented_ones(self):
        """mdnote moved 的参数：说明里写到的都真的有，真的有的两份说明里都写到了。"""
        flags = lambda text: set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text))
        have = flags(subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "moved", "--help"], capture_output=True, text=True).stdout) - {"--help"}
        self.assertGreaterEqual(len(have), 2, have)
        for doc, head in ((GUIDE, "文件搬了家或改了名"), ("README.md", "搬家和改名")):
            m = re.search(r"^## " + head + r"\n(.*?)(?=^## |\Z)", read(doc), re.S | re.M)
            self.assertTrue(m, f"{doc} 里没有「{head}」这一节")
            self.assertEqual(flags(m[1]), have, f"{doc}「{head}」")

    def test_version_flag(self):
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "--version"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, core.VERSION))

    def test_guide_and_agents_link_to_each_other(self):
        self.assertIn("(AGENTS.md)", read(GUIDE))
        self.assertIn(f"({GUIDE})", read("AGENTS.md"))
        self.assertIn(f"({GUIDE})", read("README.md"))
        self.assertEqual(read("CLAUDE.md").strip(), "@AGENTS.md")
        self.assertLessEqual(len(read("AGENTS.md").splitlines()), 110, "AGENTS.md 要短：一百行上下")


class Ping(unittest.TestCase):
    def test_ping_has_what_other_programs_read(self):
        with tempfile.TemporaryDirectory() as t, socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            s.close()
            data = Path(os.path.realpath(t)) / "data"
            env = {**os.environ, "MDNOTE_DATA": str(data), "MDNOTE_OPEN_DRYRUN": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            p = subprocess.Popen([sys.executable, str(ROOT / "mdnote.py"), "serve", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                j = None
                for _ in range(80):
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
                            j = json.loads(r.read())
                        break
                    except OSError:
                        time.sleep(0.1)
                self.assertIsNotNone(j, "服务没有起来")
                self.assertEqual((j["app"], j["version"], j["data"]), ("mdnote", core.VERSION, core.sha(str(data))))
                self.assertEqual(j["release"], "", "从源码文件夹直接运行时没有安装编号")
                self.assertIn("started_at", j)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                    page = r.read().decode()
                self.assertIn(f'<meta name="mdnote-version" content="{core.VERSION}">', page)
                self.assertIn('<meta name="mdnote-release" content="">', page)
                self.assertNotIn("{{", page)
                self.assertIn(GUIDE, page)
            finally:
                p.terminate()
                p.wait(10)


class Changelog(unittest.TestCase):
    def test_top_released_version_is_the_code_version(self):
        heads = re.findall(r"^## +(.+?)\s*$", read("CHANGELOG.md"), re.M)
        self.assertEqual(heads[0], "未发布")
        released = [re.match(r"(\d+(?:\.\d+)+)", h) for h in heads[1:]]
        self.assertTrue(all(released), heads)
        vers = [m[1] for m in released]
        self.assertEqual(vers[0], core.VERSION)
        self.assertEqual(vers, sorted(vers, key=lambda v: [int(x) for x in v.split(".")], reverse=True), "新的在上")
        for v, body in zip(vers, re.split(r"^## +.+$", read("CHANGELOG.md"), flags=re.M)[2:]):
            for line in ("格式和命令：", "能不能直接退回："):
                self.assertEqual(body.count(line), 1, f"{v} 少了固定的一行「{line}」")


class OldReader(unittest.TestCase):
    """现在的代码写下的东西，1.2 版照样读得了：退回上一版要是安全的。"""

    def setUp(self):
        self.code = oldreader.old_code()
        if not self.code:
            self.skipTest("没有 git 或没有 v1.2 这个标签")
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.data = Path(os.path.realpath(self.t.name)) / "data"
        self.env = mock.patch.dict(os.environ, {"MDNOTE_DATA": str(self.data)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.p = Path(os.path.realpath(self.t.name)) / "课程" / "S.md"
        self.p.parent.mkdir()
        self.p.write_text(SHEET, encoding="utf-8")

    def test_old_code_reads_what_the_new_code_wrote(self):
        d = core.Doc(self.p)
        core.remember(d)
        ops.view(d)
        c = ops.comment(d, "user", "L-02", "为什么？", 10, 14, ask=True)["id"]
        ops.comment(d, "user", "L-02", "", 10, 14, mark=True)
        s = ops.suggest(d, "claude", "L-02", "每个量词都要变。", "每跨过一个量词都要变。", "更准")["id"]
        ops.decide(d, s, True)
        ops.add(d, "codex", "item", "L", "新条目", "内容。")
        ops.view(d)
        ops.forget("没有这个编号")
        other = self.p.with_name("T.md")                          # 接过一次记录的文件夹里多了 moved.jsonl，记录文件夹里多了 forgotten.jsonl
        other.write_text(SHEET, encoding="utf-8")
        o = core.Doc(other)
        core.remember(o)
        ops.view(o)
        ops.forget(o.id)
        os.rename(other, other.with_name("U.md"))
        ops.moved(str(other), str(other.with_name("U.md")))
        self.assertTrue((self.data / ops.GONE).exists() and (core.Doc(other.with_name("U.md")).home / "moved.jsonl").exists())
        for f in (self.p, other.with_name("U.md")):
            rc, out = oldreader.run(self.code, self.data, "check", str(f))
            self.assertEqual(rc, 0, out)
            rc, out = oldreader.run(self.code, self.data, "show", str(f), "L-02")
            self.assertEqual(rc, 0, out)
            self.assertIn("### L-02", out)
        rc, out = oldreader.run(self.code, self.data, "todo", str(self.p))
        self.assertEqual(rc, 0, out)
        self.assertIn("为什么？", out)
        rc, out = oldreader.run(self.code, self.data, "reply", "--by", "codex", str(self.p), c, inp="因为……")
        self.assertEqual(rc, 0, out)
        rc, out = oldreader.run(self.code, self.data, "status", "--json")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(json.loads(out)["items"]), 2)
        v = ops.view(d)                                           # 旧代码写完，新代码接着读
        self.assertEqual(v["comments"][0]["replies"][0]["text"], "因为……")
        self.assertEqual(v["notes"], [])

    def test_helper_runs_the_old_version(self):
        rc, out = oldreader.run(self.code, self.data, "--help")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("moved", out, "这应该是 1.2 的代码")


class Hygiene(unittest.TestCase):
    """公开仓库：不带个人的路径、邮箱；不写死某一台电脑上的解释器。"""

    def test_nothing_personal_in_tracked_files(self):
        bad = []
        for n in tracked():
            try:
                text = (ROOT / n).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if n == "tests/test_contract.py":
                continue
            for pat, what in ((r"/Users/(?!\[)[A-Za-z0-9._-]+", "个人文件夹的路径"), (r"~/Projects/", "私人的目录布局"), (r"[A-Za-z0-9._+-]+@(?!example\.(?:com|org|net)\b)[A-Za-z0-9-]+\.[A-Za-z]{2,}", "邮箱")):      # example.com 一类是专门留给举例用的
                for m in re.finditer(pat, text):
                    bad.append(f"{n}：{what}「{m[0]}」")
        self.assertEqual(bad, [])

    def test_no_web_addresses_except_the_expected_ones(self):
        """仓库里的网址只该是这几种：本机的、专门留给举例用的、这个仓库所在的网站、文件格式规定要写的。学校、课程、个人网站的一个都不该有。"""
        fine = {"127.0.0.1", "localhost", "github.com", "www.w3.org", "www.apple.com"}
        made_up = {"x", "evil", "a.b", "evil.com"}                # 测试里随手编的
        bad = []
        for n in tracked():
            if n == "tests/test_contract.py":
                continue
            try:
                text = (ROOT / n).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for m in re.finditer(r"https?://([A-Za-z0-9.-]+)", text):
                host = m[1].rstrip(".").lower()
                if host not in fine | made_up and not re.fullmatch(r"(.+\.)?example\.(com|org|net)", host):
                    bad.append(f"{n}：{m[0]}")
        self.assertEqual(bad, [], "举例请用 example.org；确实需要别的网址，先想清楚它是不是和某个人、某个学校有关")

    def test_no_hard_coded_interpreter_outside_the_app(self):
        """app/ 归启动器那一包管，这里不查。install.sh 里的是「挨个找」的候选，不是写死。"""
        for n in tracked():
            if n.startswith("app/") or n in ("install.sh", "tests/test_contract.py", "mdnote_tikz.py") or not n.endswith((".py", ".sh", ".mjs", ".js", ".toml")):
                continue
            self.assertNotIn("/opt/homebrew/bin/python3", read(n), n)
        for n in tracked():
            if n.endswith(".py") and read(n).startswith("#!"):
                self.assertTrue(read(n).startswith("#!/usr/bin/env python3\n"), n)


if __name__ == "__main__":
    unittest.main()
