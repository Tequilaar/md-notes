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
from tests.actions import approve_all
from tests.core_fixture import SHEET

GUIDE = "给AI的说明_MD批注.md"
MAY_IMPORT = {
    "mdnote_markup": {"mdnote_core"},
    "mdnote_tikz": {"mdnote_core", "mdnote_platform"},
    "mdnote_export": {"mdnote_core", "mdnote_ops", "mdnote_tikz", "mdnote_output", "mdnote_markup", "mdnote_platform"},
    "mdnote_server": {"mdnote_core", "mdnote_ops", "mdnote_tikz", "mdnote_export", "mdnote_maintain", "mdnote_platform", "mdnote_collect"},
    "mdnote": {"mdnote_core", "mdnote_ops", "mdnote_server", "mdnote_tikz", "mdnote_export", "mdnote_platform"},
}
LAYER = (
    ("mdnote_platform_posix", "mdnote_platform_win"), ("mdnote_platform",),
    ("mdnote_anchors",),
    ("mdnote_core",), ("mdnote_tables", "mdnote_output", "mdnote_structure"),
    ("mdnote_lookups", "mdnote_entries", "mdnote_guard"),
    ("mdnote_history", "mdnote_threads"), ("mdnote_storage",), ("mdnote_document",),
    ("mdnote_comments", "mdnote_proposals"), ("mdnote_practice", "mdnote_collect"), ("mdnote_round_sheet", "mdnote_retest"), ("mdnote_ops",),
    ("mdnote_maintain",),
)
for i, group in enumerate(LAYER):
    for name in group:
        if name == "mdnote_platform_win" and not (ROOT / (name + ".py")).is_file():
            continue  # 基线尚无 Windows 实现，加入文件后自动纳入同一检查。
        MAY_IMPORT[name] = {m for lower in LAYER[:i] for m in lower}
        if name != "mdnote_platform":
            MAY_IMPORT[name].difference_update(LAYER[0])  # 两端都须经过分发器
MODULES = tuple(sorted(p.stem for p in ROOT.glob("mdnote*.py")))


def scripts():
    return [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "static").rglob("*.js"))
            if not set(p.parts).intersection({"katex", "markdown-it", "codemirror"})]


def app_source():
    return "\n".join(read(f) for f in scripts() if f not in ("static/render.js", "static/export.js"))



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
    skip = ("static/katex/", "static/markdown-it/", "static/codemirror/", "app/build.noindex/", ".git/")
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
        app, render = app_source(), read("static/render.js")
        self.assertEqual(js_list(render, "LABELS"), list(core.LABELS))
        self.assertIn("LABELS = R.LABELS", app, "页面的标签要从 render.js 拿，不另写一份")
        self.assertEqual(js_list(render, "KINDS"), list(ops.KINDS))
        self.assertRegex(app, r"const \{[^}]*\bKINDS\b[^}]*\} = R;", "页面的分类名要从 render.js 拿，不另写一份")
        import mdnote
        for who in (js_keys(app, "WHO"), list(mdnote.WHO)):
            self.assertEqual(who, ["user", *core.AGENTS, "tool"])

    def test_one_filter_rule_for_the_page_and_the_export(self):
        """按标签看时留下什么：只在 render.js 的 keep 里写一次。页面和导出都问它，谁也不另写一份。"""
        app, runner, render, py = app_source(), read("static/export.js"), read("static/render.js"), read("mdnote_export.py")
        self.assertEqual(len(re.findall(r"\bfunction keep\(", render)), 1)
        self.assertEqual(app.count("R.keep("), 2, "页面问两次：点筛选时定下显示哪些（filter），画的时候问哪些段不显示（marks）")
        self.assertEqual(runner.count("R.keep("), 1)
        # 页面上把条目、表格行藏起来的只有这两处，凭的都是 keep 给的结果；别处再写一个「藏起来」，就是另写了一份规则
        self.assertEqual(len(re.findall(r"classList\.(?:toggle|add)\('off'", app)), 2)
        self.assertIn("n.el.classList.toggle('off', !!f && off.has(p.key))", app)
        self.assertIn("r.classList.toggle('off', !!f && !f.rows.has(p.key + rowText(r)))", app)
        self.assertIn("off = f ? R.keep(S.doc.parts, l, null, f.items).off : null", app)
        self.assertIn("if (k.items.has(p.key)) trs(p).filter(r => k.row(r.dataset.lab)).forEach(r => rows.add(p.key + rowText(r)));", app)
        self.assertIn("S.shown = { items: k.items, rows };", app)
        self.assertNotRegex(app + runner, r"\.includes\(\s*(?:l|only|S\.filter)\s*\)", "「这一行的标签对不对得上」只在 keep 里判断")
        for name, src in (("static/export.js", runner), ("mdnote_export.py", py),
                          ("mdnote_markup.py", read("mdnote_markup.py"))):
            for label in core.LABELS:
                self.assertNotIn(label, src, f"{name} 里不该按某一个标签写规则")
        self.assertNotRegex(app, r"===\s*'必抄'|'必抄'\s*===", "页面里不该再有「必抄时怎样」的判断，问 R.keep")
        for name in ("isEx", "lone", "isItem", "hidesAnswer", "nest", "toc", "target"):      # 这些也只在 render.js 里有一份
            self.assertNotRegex(app + runner, r"\b(?:const|function)\s+" + name + r"\s*(?:=\s*(?:\(|\w+\s*=>)|\()", name)
            self.assertRegex(render, r"\b" + name + r"\b")

    def test_the_page_gets_version_and_guide_from_the_server(self):
        import mdnote_server as srv
        page, app = read("static/index.html"), app_source()
        for k in ("{{TOKEN}}", "{{VERSION}}", "{{RELEASE}}", "{{GUIDE}}"):
            self.assertEqual(page.count(k), 1, k)
        self.assertIn("meta[name=mdnote-version]", app)
        self.assertIn("meta[name=mdnote-release]", app)
        self.assertTrue((ROOT / srv.GUIDE).is_file())
        self.assertEqual(srv.GUIDE, GUIDE)
        self.assertRegex(core.VERSION, r"^\d+\.\d+(\.\d+)?(rc[1-9]\d*)?$")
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
    def test_windows_backend_receives_shared_errors_and_export_checks(self):
        import runpy
        from types import ModuleType

        # 假后端不导入上层模块，只使用分发器传来的异常和核对函数。
        def unavailable(*args, error, **checks):
            raise error("暂不可用", 501)

        win = ModuleType("mdnote_platform_win")
        for name in ("default_data_dir", "canonical_path", "file_state", "is_readonly_locked",
                     "is_reparse_or_link", "hydrate_cloud", "reveal_path", "open_url", "spawn_daemon",
                     "find_js_engine", "find_pdf_browser", "display_dir"):
            setattr(win, name, mock.Mock())
        calls = {"file_lock": 1, "append_line_locked": 3, "exchange_write": 3, "replace_export": 3,
                 "pick_md_file": 0, "stop_server": 3, "tikz_sandbox": 2}
        for name in calls:
            setattr(win, name, mock.Mock(side_effect=unavailable))
        with mock.patch.object(sys, "platform", "win32"), mock.patch.dict(sys.modules, {win.__name__: win}):
            api = runpy.run_path(str(ROOT / "mdnote_platform.py"))
        self.assertIs(api["backend"], win)
        for name, count in calls.items():
            with self.subTest(entry=name):
                with self.assertRaises(api["NoteError"]) as caught:
                    api[name](*range(count))
                self.assertEqual((str(caught.exception), caught.exception.status), ("暂不可用", 501))
                expected = {k: api[k] for k in ("check", "identity")} if name == "replace_export" else {}
                getattr(win, name).assert_called_once_with(*range(count), error=api["NoteError"], **expected)

    def test_direction(self):
        std = getattr(sys, "stdlib_module_names", None)          # 3.10 起才有；没有就只查自己人之间的方向
        self.assertEqual(set(MODULES), set(MAY_IMPORT))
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
        for f in [*scripts(), "static/index.html"]:
            self.assertNotIn(".local/share", read(f), f)


class SharedFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, MDNOTE_DATA=str(self.root / "records"))
        env.start()
        self.addCleanup(env.stop)
        self.text = "# 方向 🧭\n\n向北。\n"
        self.original = self.text.replace("\n", "\r\n").encode("utf-8-sig")
        path = self.root / "example.md"
        path.write_bytes(self.original)
        self.d = core.Doc(path)

    def test_new_baseline_is_lf_and_source_keeps_bom_crlf(self):
        d = self.d
        self.assertIsNone(d.accepted())
        d.accept_text("# 方向 🧭\r\n\r向北。\r\n")
        self.assertEqual(d.acc_path.read_bytes(), self.text.encode("utf-8"))
        self.assertEqual(d.accepted(), d.read())
        self.assertEqual(d.path.read_bytes(), self.original)
        self.assertEqual(d._encode(d.read(), self.original), self.original)

    def test_old_baseline_normalized_only_in_memory(self):
        d = self.d
        d.home.mkdir(parents=True)
        for nl in ("\r\n", "\r"):
            with self.subTest(newline=nl):
                old = self.text.replace("\n", nl).encode("utf-8")
                d.acc_path.write_bytes(old)
                self.assertEqual(d.accepted(), d.read())
                self.assertEqual(ops.view(d)["pending"], [])
                self.assertEqual(d.acc_path.read_bytes(), old)
                self.assertEqual(d.path.read_bytes(), self.original)

    def test_json_is_lf_even_with_windows_text_defaults(self):
        def windows_open(path, mode, *, encoding, newline=None):
            return open(path, mode, encoding=encoding, newline="\r\n" if newline is None else newline)

        dest, obj = self.root / "settings.json", {"方向": ["北🧭", "南"]}
        with mock.patch.object(core, "open", windows_open, create=True):
            core.write_json(dest, obj)
        self.assertEqual(dest.read_bytes(), json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8"))


class Commands(unittest.TestCase):
    def test_windows_show_writes_utf8_to_pipes_and_accepts_stringio(self):
        import mdnote
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, MDNOTE_DATA=tmp):
            path = Path(tmp) / "sample.md"
            path.write_bytes("# L-01 🧭\n方向\n".encode("utf-8"))
            # 只替换命令入口看到的平台，保留当前系统的文件路径规则。
            win = SimpleNamespace(name="nt", path=os.path, environ=os.environ)
            with mock.patch.object(mdnote, "os", win), mock.patch.object(ops, "KEEP"):
                with io.TextIOWrapper(io.BytesIO(), encoding="cp1252", write_through=True) as out, \
                     io.TextIOWrapper(io.BytesIO(), encoding="cp1252", write_through=True) as err, \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(mdnote.main(["show", str(path), "L-01"]), 0)
                    self.assertIn("🧭", out.buffer.getvalue().decode("utf-8"))
                    self.assertEqual(mdnote.main(["show", str(path), "L-99"]), 1)
                    self.assertIn("mdnote：", err.buffer.getvalue().decode("utf-8"))
                    self.assertEqual((out.errors, err.errors), ("replace", "replace"))
                with contextlib.redirect_stdout(io.StringIO()) as capture, contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(mdnote.main(["show", str(path), "L-01"]), 0)
                    self.assertIn("🧭", capture.getvalue())

    def test_every_command_in_the_guide_exists_and_every_command_is_documented(self):
        have, guide, readme = subcommands(), read(GUIDE), read("README.md")
        self.assertGreaterEqual(len(have), 14)
        self.assertEqual(len(have), len(set(have)))
        named = lambda text: set(re.findall(r"\bmdnote[ \t]+([a-z][a-z0-9-]*)", text))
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
        if "rc" in core.VERSION:
            candidate = core.VERSION.split("rc")[0]
            self.assertIn("候选版 `" + core.VERSION + "`", read("CHANGELOG.md").split("\n## " + vers[0])[0])
            self.assertGreater(tuple(map(int,candidate.split("."))), tuple(map(int,vers[0].split("."))))
        else:
            self.assertEqual(vers[0], core.VERSION)
        self.assertEqual(vers, sorted(vers, key=lambda v: [int(x) for x in v.split(".")], reverse=True), "新的在上")
        for v, body in zip(vers, re.split(r"^## +.+$", read("CHANGELOG.md"), flags=re.M)[2:]):
            for line in ("格式和命令：", "能不能直接退回："):
                self.assertEqual(body.count(line), 1, f"{v} 少了固定的一行「{line}」")

    def test_candidate_has_release_notes(self):
        sections = re.split(r"^## +.+$", read("CHANGELOG.md"), flags=re.M)
        body = sections[1 if "rc" in core.VERSION else 2]
        for field in ("格式和命令：", "能不能直接退回："):
            self.assertEqual(body.count(field), 1, field)
        self.assertNotIn("可直接新增条目", read("manifest.toml"))

    def test_every_new_server_address_is_listed(self):
        """1.2 以后多出来的服务地址，更新记录里都要写到。"""
        in_1_2 = {"/api/" + n for n in ("add ask attempt comment decide delete doc drafts edit files forget image label mode open pending ping place "
                                        "reanchor remove reply restore restore-log rev reveal save state tikz undo unremove").split()}
        now = set(re.findall(r"""["'](/api/[a-z_/-]+)["']""", read("mdnote_server.py")))
        self.assertIn("/api/ping", now)
        log = read("CHANGELOG.md")
        self.assertEqual([a for a in sorted(now - in_1_2) if not re.search(re.escape(a) + r"(?![a-z_/-])", log)], [])


class OldReader(unittest.TestCase):
    """现在的代码写下的东西，1.2 版照样读得了：退回上一版要是安全的。"""

    def setUp(self):
        if os.name != "posix":
            self.skipTest("v1.2–v1.4 历史标签依赖 POSIX fcntl，须在 POSIX 端独立验收")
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
        ops.open_document(d)
        c = ops.comment(d, "user", "L-02", "为什么？", 10, 14, ask=True)["id"]
        ops.comment(d, "user", "L-02", "", 10, 14, mark=True)
        s = ops.suggest(d, "claude", "L-02", "每个量词都要变。", "每跨过一个量词都要变。", "更准")["id"]
        ops.decide(d, s, True)
        ops.add(d, "codex", "item", "L", "新条目", "内容。")
        approve_all(d)
        ops.forget("没有这个编号")
        other = self.p.with_name("T.md")                          # 接过一次记录的文件夹里多了 moved.jsonl，记录文件夹里多了 forgotten.jsonl
        other.write_text(SHEET, encoding="utf-8")
        o = core.Doc(other)
        core.remember(o)
        ops.open_document(o)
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

    def test_old_code_skips_lookups_and_tags_without_losing_them(self):
        """1.3 新加的三种记录（look、lookoff、tag）和跟着改名的那一行：1.2 读到就跳过，别的照常；它接着写，这些记录一行不少。"""
        d = core.Doc(self.p)
        core.remember(d)
        ops.open_document(d)
        raw = lambda k: next(p for p in ops.view(d)["parts"] if p["key"] == k)
        row = next(n for n, l in enumerate(raw("L-01")["raw"].split("\n")) if "否定 ∀" in l)
        a = ops.look(d, "user", "L-02")["id"]
        b = ops.look(d, "user", "L-01", row, raw("L-01")["hash"])["id"]
        ops.unlook(d, "user", a)
        t = ops.look(d, "user", "L-03")["id"]
        ops.save(d, "L-01", raw("L-01")["hash"], raw("L-01")["raw"].replace("| 否定 ∀ |", "| 全称的否定 |").rstrip("\n"))      # 那一行改了名字：多一条跟着走的记录
        ops.save(d, "L-03", raw("L-03")["hash"], raw("L-03")["raw"].replace("L-03 另一条", "L-03 改了标题的一条").rstrip("\n"))      # 条目的标题在工具里改了：也多一条，带着新标题
        row = next(n for n, l in enumerate(raw("L-01")["raw"].split("\n")) if "否定 ⇒" in l)
        m = ops.look(d, "user", "L-01", row, raw("L-01")["hash"])["id"]
        ops.save(d, "L-01", raw("L-01")["hash"], "\n".join(l.replace("| 否定 ∃ |", "| 否定 ⇒ |") for l in raw("L-01")["raw"].split("\n") if "否定 ⇒" not in l).rstrip("\n"))      # 删了一行，它的名字给了另一行：多一条「对不上了」
        c = ops.comment(d, "user", "L-02", "这一步怎么来的？", 10, 14, ask=True, tags=["缺一步"])["id"]
        only = ops.comment(d, "user", "L-02", "", tags=["找不到", "看不懂"])["id"]
        ops.tag(d, "user", c, "看不懂")
        ops.tag(d, "user", only, "找不到", False)
        new = lambda: [json.loads(l) for l in d.log.read_text(encoding="utf-8").splitlines()]
        mine = lambda: [e for e in new() if e["t"] in ("look", "lookoff", "tag") or e["t"] == "anchor" and e["to"] in (b, t, m) or e.get("tags")]
        wrote = mine()
        self.assertEqual(sorted({e["t"] for e in wrote}), ["anchor", "comment", "look", "lookoff", "tag"])
        self.assertTrue(all("title" in e for e in wrote if e["t"] == "look"), "每一次「查过」都记着当时的标题")
        self.assertEqual([{k: e[k] for k in ("row", "title", "lost") if k in e} for e in wrote if e["t"] == "anchor"],
                         [{"row": "全称的否定"}, {"title": "改了标题的一条"}, {"lost": True}], "跟着走的三种记法都写下了")
        before = ops.view(d)
        for cmd in (("check",), ("show",), ("show", "L-02"), ("todo",)):
            rc, out = oldreader.run(self.code, self.data, cmd[0], str(self.p), *cmd[1:])
            self.assertEqual(rc, 0, out)
            self.assertNotIn("读不出来", out)
            self.assertNotIn("Traceback", out)
        self.assertIn("这一步怎么来的？", out)
        old = oldreader.view(self.code, self.data, self.p)             # 1.2 的页面：批注都在，正文一样，没有报坏行
        self.assertEqual(old["problems"], [])
        self.assertEqual([x["id"] for x in old["comments"]], [c, only])
        self.assertEqual([(x["text"], x["status"]) for x in old["comments"]], [("这一步怎么来的？", "open"), ("", "note")])
        self.assertEqual([p["raw"] for p in old["parts"]], [p["raw"] for p in before["parts"]])
        rc, out = oldreader.run(self.code, self.data, "reply", "--by", "codex", str(self.p), c, inp="少写了一步，见下一行。")
        self.assertEqual(rc, 0, out)
        rc, out = oldreader.run(self.code, self.data, "reply", "--by", "codex", str(self.p), only, inp="在 L-03 里。")      # 只有标签的那条，1.2 也回得了
        self.assertEqual(rc, 0, out)
        self.assertEqual(mine(), wrote, "旧代码写过以后，新加的记录一行不少、一字不差")
        v = ops.view(d)                                               # 旧代码写完，新代码接着读
        self.assertEqual(v["looks"], before["looks"])
        self.assertEqual({(g["unit"], g["row"]): g["n"] for g in v["looks"]}, {("L-01", "全称的否定"): 1, ("L-03", None): 1})
        self.assertEqual(v["looks_lost"], {"L-01": 1})
        self.assertEqual([(x["tags"], len(x["replies"])) for x in v["comments"]], [(["看不懂", "缺一步"], 1), (["看不懂"], 1)])
        self.assertEqual(v["problems"], [])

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

    def test_numbered_example_folder_is_the_made_up_one(self):
        """说明里举例用的带编号的文件夹名，只用编出来的这一个，不拿真的文件夹名来举例。"""
        bad = [f"{n}：{m}" for n in tracked() if n.endswith(".md") for m in re.findall(r"\d+_[\u4e00-\u9fff]+", read(n)) if m != "07_课程笔记"]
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
                if host not in fine | made_up and not re.fullmatch(r"(.+\.)?example(\.(com|org|net))?", host):      # example.org、什么.example：专门留给举例的名字，谁也注册不了
                    bad.append(f"{n}：{m[0]}")
        self.assertEqual(bad, [], "举例请用 example.org（要装坏人就用 evil.example）；确实需要别的网址，先想清楚它是不是和某个人、某个学校有关")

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
