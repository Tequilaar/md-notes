"""导出目标、已有文件、命令行和服务接口。"""
import concurrent.futures
import datetime as dt
import hashlib
import http.client
import itertools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote_core as core
import mdnote_export as ex
import mdnote_ops as ops
import mdnote_server as srv
from mdnote_core import NoteError
from tests import oldreader
from tests.export_fixture import Base, ROOT, WHEN


class Files(Base):
    def snap(self, folder):
        return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}

    def test_default_goes_to_the_exports_folder(self):
        before = self.snap(self.dir)
        r = ex.export(self.doc("sample.md"), {}, when=WHEN)
        p = Path(r["path"])
        self.assertEqual((p.parent, p.name), (core.data_dir() / "exports", "sample-20260102-030405.html"))
        self.assertEqual((r["name"], r["bytes"], r["pdf"]), (p.name, p.stat().st_size, None))
        self.assertEqual(oct(p.stat().st_mode)[-3:], "600")
        self.assertEqual(ex.export(self.doc("sample.md"), {}, when=WHEN)["name"], "sample-20260102-030405-2.html")      # 同一秒再导一次：不盖掉前一个
        self.assertEqual(self.snap(self.dir), before, "MD 旁边什么都不该多、什么都不该变")
        self.assertFalse([n for n in os.listdir(core.data_dir() / "exports") if n.endswith(".tmp")])

    def test_output_path(self):
        d, out = self.doc("sample.md"), self.root / "out"
        out.mkdir()
        self.assertEqual(Path(ex.export(d, {}, str(out / "a.html"), when=WHEN)["path"]), out / "a.html")
        self.assertEqual(oct((out / "a.html").stat().st_mode)[-3:], "644")
        first = (out / "a.html").read_bytes()
        ex.export(d, {"columns": 2}, str(out / "a.html"), when=WHEN)                                           # 自己点名的地方：可以再写一次
        self.assertNotEqual((out / "a.html").read_bytes(), first)
        self.assertEqual(Path(ex.export(d, {}, str(out), when=WHEN)["path"]), out / "sample-20260102-030405.html")      # 给的是文件夹
        md = (self.dir / "sample.md").read_bytes()
        for bad in (str(self.dir / "sample.md"), str(out / "a.txt"), str(out / "a"), str(d.log), str(out / "没有这个文件夹" / "a.html")):
            with self.subTest(bad), self.assertRaises(NoteError):
                ex.export(d, {}, bad, when=WHEN)
        self.assertEqual((self.dir / "sample.md").read_bytes(), md)
        self.assertEqual(sorted(os.listdir(out)), ["a.html", "sample-20260102-030405.html"])

    def test_a_link_at_the_output_name_is_refused(self):
        """-o 点的名字是一个指向别处的链接（替身）：写进去改的是它指的那个文件，比如用户的 MD。不写，原样留着。"""
        d, out = self.doc("plain.md"), self.root / "links"
        out.mkdir()
        md = self.dir / "sample.md"
        own = Path(ex.export(d, {}, str(out / "own.html"), when=WHEN)["path"])
        (out / "to-md.html").symlink_to(md)
        (out / "to-own.html").symlink_to(own)                  # 就算指的是这个工具自己导出的文件也不写：用户点的不是那个名字
        (out / "to-nothing.html").symlink_to(out / "没有这个.html")
        before, names = self.snap(self.dir), sorted(os.listdir(out))
        own_bytes = own.read_bytes()
        with mock.patch.object(ex, "build", side_effect=AssertionError("不该走到排版这一步")):
            for name in ("to-md.html", "to-own.html", "to-nothing.html"):
                for pdf in (False, True):
                    with self.subTest(name, pdf=pdf), self.assertRaises(NoteError) as e:
                        ex.export(d, {}, str(out / name), pdf=pdf, when=WHEN)
                    self.assertRegex(str(e.exception), "这个位置是一个指向别处的链接（替身）.*所以没有导出.*换一个文件名")
        self.assertEqual((self.snap(self.dir), sorted(os.listdir(out)), own.read_bytes()), (before, names, own_bytes))
        self.assertEqual(md.read_bytes(), (ROOT / "tests" / "sample.md").read_bytes(), "MD 还是 MD")
        self.assertFalse((out / "没有这个.html").exists())
        (self.root / "links-alias").symlink_to(out, target_is_directory=True)      # 文件夹是替身没关系：写的还是用户点名的那个文件名
        self.assertEqual(Path(ex.export(d, {}, str(self.root / "links-alias" / "b.html"), when=WHEN)["path"]), out / "b.html")
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "plain.md"), "-o", str(out / "to-md.html")], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("替身", r.stderr)
        self.assertEqual(self.snap(self.dir), before)

    def test_named_output_only_replaces_our_own_export(self):
        """-o 点的名字上已经有文件：是这个工具以前导出的就换掉，并且说一声；别的文件一律不动。"""
        d, out = self.doc("plain.md"), self.root / "named"
        out.mkdir()
        mine = {"index.html": "<!DOCTYPE html>\n<title>我自己的网页</title>\n", "empty.html": "", "notes.htm": "随手记的\n",
                "fake.html": "x" * 5000 + '<meta name="generator" content="MD 批注 1.3">'}      # 那一行得在文件开头才算
        for n, t in mine.items():
            (out / n).write_text(t, encoding="utf-8")
        with mock.patch.object(ex, "build", side_effect=AssertionError("不该走到排版这一步")):
            for n in mine:
                with self.subTest(n), self.assertRaises(NoteError) as e:
                    ex.export(d, {}, str(out / n), when=WHEN)
                self.assertRegex(str(e.exception), "这个位置已经有一个文件，不是这个工具导出的，所以没有动它.*换一个文件名，或者先把它挪开")
        self.assertEqual({n: (out / n).read_text(encoding="utf-8") for n in mine}, mine)
        self.assertEqual(sorted(os.listdir(out)), sorted(mine), "没有留下临时文件")
        a = ex.export(d, {}, str(out / "a.html"), when=WHEN)
        self.assertEqual(a["notes"], [], "新的名字：不用说什么")
        first = (out / "a.html").read_bytes()
        b = ex.export(d, {"columns": 2}, str(out / "a.html"), when=WHEN)
        self.assertEqual(b["notes"], ["这个位置上原来那一份导出被换掉了"])
        self.assertNotEqual((out / "a.html").read_bytes(), first)
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "plain.md"), "-o", str(out / "a.html")], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("注意：这个位置上原来那一份导出被换掉了", r.stdout)
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "plain.md"), "-o", str(out / "index.html")], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("不是这个工具导出的", r.stderr)
        self.assertEqual(sorted(os.listdir(out)), sorted([*mine, "a.html"]))

    def test_a_file_that_appears_while_laying_out_is_not_replaced(self):
        """查的时候那个名字还空着，排版的这一会儿别人在那里放了一个文件：也不盖。"""
        d, out, real = self.doc("plain.md"), self.root / "race", ex.build
        out.mkdir()

        def slow(*a, **k):
            r = real(*a, **k)
            (out / "new.html").write_text("别人刚放的", encoding="utf-8")
            return r
        with mock.patch.object(ex, "build", side_effect=slow), self.assertRaises(NoteError) as e:
            ex.export(d, {}, str(out / "new.html"), when=WHEN)
        self.assertEqual(e.exception.status, 409)
        self.assertIn("刚刚多出来一个同名的文件", str(e.exception))
        self.assertEqual((out / "new.html").read_text(encoding="utf-8"), "别人刚放的")
        self.assertEqual(os.listdir(out), ["new.html"])

    def test_exports_in_the_same_second_each_get_their_own_file(self):
        """同一秒里同时导出几份（页面上点一次、AI 那边又导一次）：各得各的文件，谁也不盖谁，报的名字就是自己那一份。"""
        when, labels, real = dt.datetime(2026, 1, 2, 3, 4, 6), ["必抄", "待定", "可删", "必抄", "待定", "可删"], ex.build
        gate = threading.Barrier(len(labels))

        def together(*a, **k):                                 # 都排好版了再一起去写：正好撞在一起
            r = real(*a, **k)
            gate.wait(timeout=120)
            return r
        with mock.patch.object(ex, "draw", return_value=("bad", "测试里不画")), mock.patch.object(ex, "build", side_effect=together):
            with concurrent.futures.ThreadPoolExecutor(len(labels)) as pool:
                got = list(pool.map(lambda l: ex.export(self.doc("sample.md"), {"only": l}, when=when), labels))
        names = sorted(g["name"] for g in got)
        self.assertEqual(names, sorted(["sample-20260102-030406.html"] + [f"sample-20260102-030406-{n}.html" for n in range(2, 7)]))
        for l, g in zip(labels, got):
            self.assertIn(f"只有标签是「{l}」的条目", Path(g["path"]).read_text(encoding="utf-8"), "报的名字里放的就是自己导出的那一份")
            self.assertEqual(g["bytes"], Path(g["path"]).stat().st_size)
        self.assertFalse([n for n in os.listdir(core.data_dir() / "exports") if n.endswith(".tmp")])
        folder, data = self.root / "many", [bytes([65 + i]) * 100 for i in range(24)]      # 只是起名这一步：二十四个一起来
        folder.mkdir()
        gate2 = threading.Barrier(len(data))

        def one(b):
            gate2.wait(timeout=60)
            return ex._write_new(folder, "s", ".html", b, 0o600)
        with concurrent.futures.ThreadPoolExecutor(len(data)) as pool:
            paths = list(pool.map(one, data))
        self.assertEqual(sorted(p.name for p in paths), sorted(["s.html"] + [f"s-{n}.html" for n in range(2, 25)]))
        self.assertEqual([p.read_bytes() for p in paths], data)
        self.assertEqual(len(os.listdir(folder)), 24)

    def test_pdf_beside_a_named_output_never_replaces_someone_elses_pdf(self):
        """-o 讲义.html --pdf：旁边已经有一个 讲义.pdf、不是这个工具做的，不动它。只换上一次和这份 HTML 一起做出来、内容没变过的那一份。"""
        d, out = self.doc("plain.md"), self.root / "pdfs"
        out.mkdir()
        (out / "lecture.pdf").write_bytes(b"%PDF-1.4 mine")
        made = (b"%%PDF-1.4 made %d" % i for i in itertools.count(1))
        ls = lambda: sorted(os.listdir(out))
        meta = lambda: re.search(r'<meta name="mdnote-pdf" content="([^"]*)">', (out / "lecture.html").read_text(encoding="utf-8"))[1]
        with mock.patch.object(ex, "to_pdf", side_effect=lambda page: next(made)):
            a = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)
            self.assertEqual((Path(a["pdf"]).name, a["notes"]), ("lecture-2.pdf", ["同名的 PDF 已经有了，不是这个工具上一次一起导出的那一份，所以没有动它；这一次的 PDF 叫 lecture-2.pdf"]))
            self.assertEqual(((out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (b"%PDF-1.4 mine", b"%PDF-1.4 made 1"))
            self.assertEqual(meta(), hashlib.sha256(b"%PDF-1.4 made 1").hexdigest()[:32] + " lecture-2.pdf")
            self.assertEqual(ex.audit((out / "lecture.html").read_text(encoding="utf-8")), [])
            b = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)      # 再导一次：换的是上次那一对
            self.assertEqual((Path(b["pdf"]).name, b["notes"]), ("lecture-2.pdf", ["这个位置上原来那一份导出和当时一起做的 PDF被换掉了"]))
            self.assertEqual(((out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (b"%PDF-1.4 mine", b"%PDF-1.4 made 2"))
            self.assertEqual(ls(), ["lecture-2.pdf", "lecture.html", "lecture.pdf"])
            (out / "lecture-2.pdf").write_bytes(b"%PDF-1.4 my own slides")              # 用户后来把自己的 PDF 放在了这个名字上
            c = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)
            self.assertEqual(Path(c["pdf"]).name, "lecture-3.pdf")
            self.assertIn("所以没有动它；这一次的 PDF 叫 lecture-3.pdf", c["notes"][0])
            self.assertEqual(c["notes"][1], "这个位置上原来那一份导出被换掉了")
            self.assertEqual(((out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (b"%PDF-1.4 mine", b"%PDF-1.4 my own slides"))
            theirs = b"%PDF-1.4 theirs"                                                 # 文件里记的名字被改成了别的文件（连指纹都对得上）：名字不是「同名、同名加号」的不认
            for bad, target in (("../lecture.pdf", self.root / "lecture.pdf"), ("other.pdf", out / "other.pdf"), ("sub/lecture.pdf", out / "sub" / "lecture.pdf"), ("lecture.pdf.pdf", out / "lecture.pdf.pdf")):
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(theirs)
                page = (out / "lecture.html").read_text(encoding="utf-8")
                (out / "lecture.html").write_text(page.replace(meta(), hashlib.sha256(theirs).hexdigest()[:32] + " " + bad), encoding="utf-8")
                with self.subTest(bad):
                    self.assertEqual(meta().split(" ", 1)[1], bad)
                    r = ex.export(d, {}, str(out / "lecture.html"), pdf=True, when=WHEN)
                    self.assertRegex(Path(r["pdf"]).name, r"^lecture-\d+\.pdf$")
                    self.assertEqual((target.read_bytes(), (out / "lecture.pdf").read_bytes(), (out / "lecture-2.pdf").read_bytes()), (theirs, b"%PDF-1.4 mine", b"%PDF-1.4 my own slides"))
            (out / "solo.html").unlink(missing_ok=True)                                 # 记着的那一份是个替身：不顺着它写出去
            r = ex.export(d, {}, str(out / "solo.html"), pdf=True, when=WHEN)
            self.assertEqual((Path(r["pdf"]).name, r["notes"]), ("solo.pdf", []))
            kept = (out / "solo.pdf").read_bytes()
            (out / "elsewhere.pdf").write_bytes(kept)
            (out / "solo.pdf").unlink()
            (out / "solo.pdf").symlink_to(out / "elsewhere.pdf")
            r = ex.export(d, {}, str(out / "solo.html"), pdf=True, when=WHEN)
            self.assertEqual(Path(r["pdf"]).name, "solo-2.pdf")
            self.assertEqual((out / "elsewhere.pdf").read_bytes(), kept)
            self.assertTrue((out / "solo.pdf").is_symlink())
        self.assertFalse([n for n in ls() if n.endswith(".tmp")])
        # 名字由工具起的（没有 -o、或者 -o 给的是文件夹）：HTML 和 PDF 同名，从不盖已有的
        (out / "plain-20260102-030405.pdf").write_bytes(b"%PDF-1.4 mine too")
        with mock.patch.object(ex, "to_pdf", return_value=b"%PDF-1.4 made"):
            r = ex.export(d, {}, str(out), pdf=True, when=WHEN)
        self.assertEqual((Path(r["path"]).name, Path(r["pdf"]).name), ("plain-20260102-030405.html", "plain-20260102-030405-2.pdf"))
        self.assertEqual((out / "plain-20260102-030405.pdf").read_bytes(), b"%PDF-1.4 mine too")
        self.assertNotIn("mdnote-pdf", Path(r["path"]).read_text(encoding="utf-8"))

    def test_pdf_without_chrome_is_a_plain_message(self):
        with mock.patch.dict(os.environ, {"MDNOTE_CHROME": str(self.root / "没有 Chrome")}):
            r = ex.export(self.doc("sample.md"), {}, str(self.root / "p.html"), pdf=True, when=WHEN)
        self.assertIsNone(r["pdf"])
        self.assertEqual(len(r["notes"]), 1)
        self.assertRegex(r["notes"][0], r"没找到 Google Chrome，PDF 没有做。可以用浏览器打开导出的 HTML 再打印，或者在「MD 批注」的窗口里用「导出 PDF…」")
        self.assertTrue((self.root / "p.html").exists())
        self.assertFalse((self.root / "p.pdf").exists())

    def test_reveal_only_inside_the_exports_folder(self):
        r = ex.export(self.doc("plain.md"), {}, when=WHEN)
        folder = core.data_dir() / "exports"
        with mock.patch.object(ex.subprocess, "Popen") as popen:
            self.assertEqual(ex.reveal(r["name"]), {"path": str(Path(os.path.realpath(folder)) / r["name"]), "dry": True})      # 测试里不真的打开访达
            (folder / "link.html").symlink_to(self.dir / "sample.md")
            (folder / "sub").mkdir()
            (folder / "sub" / "a.html").write_text("x")
            (folder / "note.txt").write_text("x")
            for bad in ("../token", "/etc/passwd", "sub/a.html", "note.txt", "link.html", "没有.html", ".hidden.html", "", None, 3, ["a.html"], r["path"], "..", "sub",
                        "a\x00.html", r["name"] + "\x00.html", "a\nb.html", "\ud800.html", "a\x7f.pdf"):      # 带控制字符的名字：说「不行」，不是出错
                with self.subTest(bad), self.assertRaises(NoteError):
                    ex.reveal(bad)
            popen.assert_not_called()
            with mock.patch.dict(os.environ, {"MDNOTE_OPEN_DRYRUN": ""}):      # 不是测试时才叫访达；这里把它换掉了，看它要叫的是什么
                self.assertFalse(ex.reveal(r["name"])["dry"])
            popen.assert_called_once_with(["open", "-R", str(Path(os.path.realpath(folder)) / r["name"])])


class Cli(Base):
    def run_(self, *args, **env):
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), *args], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout, r.stderr

    def test_export_command(self):
        md, out = self.dir / "sample.md", self.root / "cli"
        out.mkdir()
        before = md.read_bytes()
        rc, o, e = self.run_("export", str(md))
        self.assertEqual(rc, 0, e)
        m = re.fullmatch(r"已导出：(.+/data/exports/sample-\d{8}-\d{6}\.html)（\d+ KB）\n", o)
        self.assertTrue(m, o)
        self.assertEqual(ex.audit(Path(m[1]).read_text(encoding="utf-8")), [])
        rc, o, e = self.run_("export", str(md), "--only", "必抄", "--solutions", "hide", "--no-examples", "--columns", "2", "--marks", "-o", str(out / "a.html"), "--json")
        self.assertEqual(rc, 0, e)
        j = json.loads(o)
        self.assertEqual((j["path"], j["items"], j["pdf"], j["notes"]), (str(out / "a.html"), [2, 4], None, []))
        page = (out / "a.html").read_text(encoding="utf-8")
        self.assertIn('<body class="x c2">', page)
        self.assertIn("只有标签是「必抄」的条目：2 条（全文 4 条） · 不含例题 · 不含解答 · 打印时分 2 栏 · 带着我做的标记，不含批注</p>", page)
        rc, o, e = self.run_("export", str(md), "--examples", "--solutions", "show", "-o", str(out / "b.html"))
        self.assertEqual(rc, 0, e)
        self.assertIn("例题 2 道", (out / "b.html").read_text(encoding="utf-8"))
        rc, o, e = self.run_("export", str(md), "-o", str(out / "c.html"), "--pdf", MDNOTE_CHROME="/nonexistent/chrome")
        self.assertEqual(rc, 0, e)
        self.assertIn("注意：这台 Mac 上没找到 Google Chrome", o)
        self.assertEqual(md.read_bytes(), before)
        self.assertFalse(core.Doc(md).log.exists(), "导出不往批注记录里写")

    def test_errors_and_help(self):
        md = self.dir / "sample.md"
        for args, code, words in ((("--only", "重要"), 2, "invalid choice"), (("--columns", "7"), 1, "栏数应该是 1 到 4"), (("--columns", "0"), 1, "栏数应该是 1 到 4"), (("-o", str(self.dir / "x.md")), 1, "输出的文件名要以 .html 结尾"),
                                  (("--solutions", "open"), 2, "invalid choice")):
            rc, o, e = self.run_("export", str(md), *args)
            self.assertEqual(rc, code, e)
            self.assertIn(words, e)
        rc, o, e = self.run_("export", str(self.dir / "plain.md"), "--only", "必抄")
        self.assertEqual((rc, e), (1, "mdnote：这个文件不是带标签的小抄，没法按标签导出\n"))
        rc, o, e = self.run_("export", str(self.dir / "没有.md"))
        self.assertEqual(rc, 1)
        self.assertFalse((self.dir / "x.md").exists())
        rc, o, e = self.run_("export", "--help")
        self.assertEqual(rc, 0)
        flat = re.sub(r"\s+", "", o)                               # 帮助里的长句子会折行，比的时候不看空白
        for w in ("批注不在里面", "--only", "--solutions", "--no-examples", "--columns", "--marks", "--pdf", "-o", "不改 MD", "不放在 MD 旁边",
                  "是这个工具以前导出的就换掉并且说一声，别的文件不动、这一次不导出", "PDF（A4）", "就不动它，另起一个名字", "一栏里放不下的表格和公式会横跨所有的栏"):
            self.assertIn(w.replace(" ", ""), flat)

    def test_old_version_still_reads_everything(self):
        """导出不加新的记录：导出前后，批注记录一个字节都不变，1.2 版照样读得了这个文件夹。"""
        code = oldreader.old_code()
        if not code:
            self.skipTest("没有 git 或没有 v1.2 这个标签")
        md = self.dir / "old.md"
        shutil.copy(ROOT / "tests" / "sample.md", md)
        d = core.Doc(md)
        core.remember(d)
        ops.comment(d, "user", "L-02", "为什么？", 10, 14, ask=True)
        ops.comment(d, "user", "L-02", "", 10, 14, mark=True)
        log, text = d.log.read_bytes(), md.read_bytes()
        rc, o, e = self.run_("export", str(md), "--marks", "--only", "待定")
        self.assertEqual(rc, 0, e)
        self.assertEqual((d.log.read_bytes(), md.read_bytes()), (log, text))
        self.assertEqual(sorted(n for n in os.listdir(self.dir) if n.startswith("old.")), sorted(["old.md", d.log.name]))
        for args, words in ((("check", str(md)), ""), (("todo", str(md)), "为什么？"), (("show", str(md), "L-02"), "### L-02")):
            rc, out = oldreader.run(code, core.data_dir(), *args)
            self.assertEqual(rc, 0, out)
            self.assertIn(words, out)


class Server(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        threading.Thread(target=srv.serve, args=(port,), daemon=True).start()
        for _ in range(100):
            time.sleep(.05)
            if (core.data_dir() / "server.json").exists():
                break
        cls.d = core.Doc(cls.dir / "sample.md")
        core.remember(cls.d)

    def req(self, method, path, body=None, host=None, headers=None, token=True):
        c = http.client.HTTPConnection("127.0.0.1", srv.PORT, timeout=120)
        h = {"Host": host or f"127.0.0.1:{srv.PORT}", **(headers or {})}
        if method == "POST" and token:
            h["X-Mdnote-Token"] = srv.TOKEN
        c.request(method, path, json.dumps(body).encode() if body is not None else None, h)
        r = c.getresponse()
        b = r.read()
        c.close()
        return r.status, json.loads(b) if b[:1] == b"{" else b

    def test_export_and_reveal(self):
        md = (self.dir / "sample.md").read_bytes()
        s, j = self.req("POST", "/api/export", {"f": self.d.id, "only": "必抄", "solutions": "show", "examples": False, "columns": 2, "marks": True})
        self.assertEqual((s, j["ok"], j["items"], j["pdf"]), (200, True, [2, 4], None))
        self.assertRegex(j["name"], r"^sample-\d{8}-\d{6}(-\d+)?\.html$")
        self.assertNotIn("path", j, "页面只拿到文件名")
        page = (core.data_dir() / "exports" / j["name"]).read_text(encoding="utf-8")
        self.assertEqual(ex.audit(page), [])
        self.assertIn('<body class="x c2">', page)
        self.assertEqual((self.dir / "sample.md").read_bytes(), md)
        # 在访达里显示：只认本机、带令牌、导出文件夹里的文件；测试里不真的打开
        s, r = self.req("POST", "/api/export/reveal", {"name": j["name"]})
        self.assertEqual((s, r["dry"], Path(r["path"]).name), (200, True, j["name"]))
        self.assertEqual(Path(r["path"]).parent, Path(os.path.realpath(core.data_dir() / "exports")))
        self.assertEqual(self.req("POST", "/api/export/reveal", {"name": j["name"]}, token=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/export/reveal", {"name": j["name"]}, host="evil.example")[0], 403)
        self.assertEqual(self.req("POST", "/api/export/reveal", {"name": j["name"]}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.req("POST", "/api/export", {"f": self.d.id}, token=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/export", {"f": self.d.id}, headers={"Origin": "http://evil.example"})[0], 403)
        (core.data_dir() / "exports" / "link.html").symlink_to(self.dir / "sample.md")
        for bad, code in (("../token", 403), ("/etc/passwd", 403), (str(self.dir / "sample.md"), 403), ("link.html", 404), ("没有.html", 404), ("token", 403), ("", 403), (None, 403), ({"a": 1}, 403), ("a\x00.html", 403), (j["name"] + "\x00", 403), ("\ud800.html", 403)):
            s, r = self.req("POST", "/api/export/reveal", {"name": bad})
            self.assertEqual((s, r["ok"]), (code, False), bad)
        with self.assertRaises(NoteError) as e:                  # 就算服务哪天不只听本机，这个动作也只认本机
            ex.reveal(j["name"], "192.0.2.7")
        self.assertEqual(e.exception.status, 403)
        self.assertEqual(self.req("GET", "/api/export/reveal?name=" + j["name"])[0], 404)
        self.assertEqual(self.req("GET", "/exports/" + j["name"])[0], 404, "导出的文件不经服务往外给")

    def test_bad_requests(self):
        self.assertEqual(self.req("POST", "/api/export", {"f": "nope"})[0], 404)
        for c in (9, 0, 2.5, "两"):
            s, r = self.req("POST", "/api/export", {"f": self.d.id, "columns": c})
            self.assertEqual((s, r["error"]), (400, "栏数应该是 1 到 4"), c)
        s, r = self.req("POST", "/api/export", {"f": self.d.id, "only": "重要"})
        self.assertEqual(s, 400)
        with mock.patch.dict(os.environ, {"MDNOTE_CHROME": "/nonexistent/chrome"}):
            s, r = self.req("POST", "/api/export", {"f": self.d.id, "pdf": True})
        self.assertEqual((s, r["pdf"]), (200, None))
        self.assertIn("没找到 Google Chrome", r["notes"][0])


if __name__ == "__main__":
    unittest.main()
