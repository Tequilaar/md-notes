"""底层测试。只用临时文件夹里自编的内容，不碰真实课程文件。"""
import json, os, sys, tempfile, threading, unittest, multiprocessing
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote_core as core, mdnote_ops as ops
from mdnote_core import Doc, NoteError, split

SHEET = """---
course: Test
format: cheatsheet-v1
---

# Test Cheat Sheet

## L · Logic

### L-01 公式表
标签：必抄

| 名称 | 公式 | 标签 |
|---|---|---|
| 否定 ∀ | $\\neg\\forall x\\,P(x)$ | |
| 否定 ∃ | $\\neg\\exists x\\,P(x)$ | 可删 |
| 否定 ⇒ | $\\neg(A\\Rightarrow B)$ | |

### L-02 把 ¬ 往里推
标签：待定

先把 ¬ 写在最外面，再往里推。每个量词都要变。

1. 先翻量词
2. 再拆蕴含
3. 最后检查 ¬ 是不是**贴着谓词**

#### L-02e1 不是所有学生都交了作业

写成 FOL。

##### 解答

> 先翻量词，再拆蕴含。

### L-03 另一条
标签：可删

结束。
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        os.environ["MDNOTE_DATA"] = self.t.name + "/data"
        self.dir = Path(self.t.name, "课程")
        self.dir.mkdir()
        self.p = self.dir / "Test_CheatSheet.md"
        self.p.write_text(SHEET, encoding="utf-8")
        self.d = Doc(self.p)
        ops.UNDO.clear()
        self.v()

    def tearDown(self):
        self.t.cleanup()

    def v(self, d=None):
        return ops.view(d or self.d)

    def part(self, key, v=None):
        return next(p for p in (v or self.v())["parts"] if p["key"] == key)

    def text(self):
        return self.p.read_text(encoding="utf-8")

    def comment(self, unit, quote, text="问题", nth=0):
        p = self.part(unit)
        s = core.find_all(p["raw"], quote)[nth]
        return ops.comment(self.d, "user", unit, text, s, s + len(quote), p["hash"])["id"]

    def pos(self, cid):
        v = self.v()
        c = next(c for c in v["comments"] if c["id"] == cid)
        q = c["pos"]
        return (q["st"], q["unit"], self.part(q["unit"], v)["raw"][q["s"]:q["e"]] if "s" in q else None)

    def raises(self, word, f, *a, **k):
        with self.assertRaises(NoteError) as c:
            f(*a, **k)
        self.assertIn(word, str(c.exception))
        return c.exception


class Split(Base):
    def test_roundtrip_and_keys(self):
        parts = split(SHEET)
        self.assertEqual("".join(p["raw"] for p in parts), SHEET)
        self.assertEqual([p["key"] for p in parts][:4], ["front", "", "Test Cheat Sheet", "Test Cheat Sheet/L · Logic"])
        self.assertIn("L-02e1/解答", [p["key"] for p in parts])

    def test_code_fence_hides_headings(self):
        t = "## A\n```\n# not a heading\n```\n## B\n"
        self.assertEqual([p["title"] for p in split(t)], ["A", "B"])
        t = "## A\n````\n```\n# x\n````\n## B\n"
        self.assertEqual([p["title"] for p in split(t)], ["A", "B"])

    def test_no_change_on_open(self):
        self.assertEqual(self.text(), SHEET)
        self.assertFalse(self.d.log.exists())
        self.assertEqual(sorted(os.listdir(self.dir)), ["Test_CheatSheet.md"])

    def test_cli_snapshot_does_not_create_accepted_or_mirror(self):
        """命令行只看：不记认可的版本，也不往批注第二份里抄。页面的服务来看的时候才记。"""
        from unittest.mock import patch
        p = self.dir/"new.md"
        p.write_text(SHEET, encoding="utf-8")
        d = Doc(p)
        with patch.object(ops, "KEEP", False):
            ops.comment(d, "codex", "L-02", "AI 用命令行写的一条")      # 只有 AI 写过：不算在页面里用过，照常开始
            st = ops.load(d)
            self.assertTrue(st["strict"])
            self.assertIsNone(st["loose"])
        self.assertFalse(d.home.exists())
        ops.load(d)
        self.assertTrue(d.acc_path.is_file())
        self.assertTrue((d.home/"comments.mirror.jsonl").is_file())

    def test_cli_still_reports_lost_log_lines(self):
        """命令行不往第二份里抄，但主文件比第二份少了几条，它照样说得出来。"""
        from unittest.mock import patch
        a = ops.comment(self.d, "user", "L-03", "第一条")["id"]
        ops.comment(self.d, "user", "L-03", "第二条")
        ops.load(self.d)                                           # 服务看过一次：两条都抄进了第二份
        mirror = self.d.home/"comments.mirror.jsonl"
        lines = [l for l in self.d.log.read_bytes().split(b"\n") if l.strip()]
        self.d.log.write_bytes(b"".join(l + b"\n" for l in lines if a.encode() in l))      # 主文件被弄丢了一行
        before = mirror.read_bytes()
        with patch.object(ops, "KEEP", False):
            st = ops.load(self.d)
        self.assertEqual([n for n in st["notes"] if n["kind"] == "lost"], [{"kind": "lost", "n": 1}])
        self.assertEqual(mirror.read_bytes(), before)

    def test_course_default_and_explicit_override(self):
        for folder in ("07_课程笔记", "12 学习笔记", "个人学习笔记"):
            p = self.dir/folder/"lecture.md"
            p.parent.mkdir()
            p.write_text("## A\noriginal\n")
            d = Doc(p)
            self.assertTrue(self.v(d)["strict"])
            p.write_text("## A\nexternal\n")
            self.assertTrue(ops.load(d)["pending"])
            self.assertIn("original", d.accepted())
            self.assertFalse(d.strict([{"t":"mode","by":"user","strict":False}], p.read_text()))
        self.assertTrue(self.d.strict([], "---\nformat: course-note-v1\n---\n"))
        self.assertFalse(Doc(self.dir/"plain.md").strict([], "## 1.1 正文"))

    def test_plain_md_without_headings(self):
        p = self.dir / "x.md"
        p.write_text("只有一段\n", encoding="utf-8")
        v = self.v(Doc(p))
        self.assertEqual(len(v["parts"]), 1)
        self.assertFalse(v["strict"] or v["sheet"])


class Anchors(Base):
    NEG = "\\neg(\\neg P(x)\\land\\neg Q(x)\\land\\neg R(x)\\land\\neg S(x))"

    def loc(self, before, quote, nth, after):
        s = core.find_all(before, quote)[nth]
        a = core.make_anchor(before, s, s + len(quote))
        st, x, y = core.locate(after, a)
        return st, after[y:y + 6] if x >= 0 else None

    def test_each_negation_is_its_own(self):
        for n, i in enumerate(core.find_all(self.NEG, "\\neg")):
            st, x, _ = core.locate(self.NEG, core.make_anchor(self.NEG, i, i + 4))
            self.assertEqual((st, x), ("ok", i), n)

    def test_never_jumps_to_another_negation(self):
        after = "(\\neg P(x)\\land\\neg Q(x)\\land\\neg R(x)\\land\\neg S(x)\\land\\neg T(x))"
        self.assertEqual(self.loc(self.NEG, "\\neg", 2, after), ("ok", " Q(x)\\"))
        swapped = "\\neg(\\neg P(x)\\land\\neg R(x)\\land\\neg Q(x)\\land\\neg S(x))"
        st, right = self.loc(self.NEG, "\\neg", 2, swapped)
        self.assertFalse(st == "ok" and right != " Q(x)\\", (st, right))

    def test_table_rows_swapped(self):
        a = "| 否定 ∀ | 「不是所有」 |\n| 否定 ∃ | 「没有一个」 |\n"
        b = "| 否定 ∃ | 「没有一个」 |\n| 否定 ∀ | 「不是所有」 |\n"
        st, right = self.loc(a, "否定", 1, b)
        self.assertFalse(st == "ok" and not right.startswith(" ∃"), (st, right))

    def test_short_word_no_fuzzy(self):
        self.assertNotEqual(self.loc("这里的谓词要写对，量词也是。", "谓词", 0, "这里的要写对，量词也是。")[0], "ok")

    def test_edit_before_after_inside(self):
        c = self.comment("L-02", "贴着谓词")
        raw = self.part("L-02")["raw"]
        for new in (raw.replace("先把", "第一步先把"), raw.replace("**\n", "**，完\n")):
            ops.save(self.d, "L-02", self.part("L-02")["hash"], new)
            self.assertEqual(self.pos(c), ("ok", "L-02", "贴着谓词"))
        raw = self.part("L-02")["raw"]
        ops.save(self.d, "L-02", self.part("L-02")["hash"], raw.replace("贴着谓词", "紧挨着谓词 P"))
        self.assertEqual(self.pos(c)[2], "紧挨着谓词 P")
        self.assertEqual(self.v()["comments"][0]["was"], "贴着谓词")
        ops.save(self.d, "L-02", self.part("L-02")["hash"], self.part("L-02")["raw"].replace("最后检查 ¬ 是不是", "检查一下"))
        self.assertEqual(self.pos(c)[2], "紧挨着谓词 P")

    def test_two_edits_in_one_save(self):
        c = self.comment("L-02", "再拆蕴含")
        raw = self.part("L-02")["raw"].replace("先把 ¬", "把 ¬").replace("最后检查", "检查")
        ops.save(self.d, "L-02", self.part("L-02")["hash"], raw)
        self.assertEqual(self.pos(c), ("ok", "L-02", "再拆蕴含"))

    def test_heading_renamed_children_follow(self):
        p = self.dir / "n.md"
        p.write_text("# A\n\n## B 一\n\n文字一\n\n### C\n\n文字二在这里\n", encoding="utf-8")
        d = Doc(p)
        v = ops.view(d)
        c = next(x for x in v["parts"] if x["title"] == "C")
        s = c["raw"].find("文字二")
        cid = ops.comment(d, "user", c["key"], "x", s, s + 3, c["hash"])["id"]
        whole = ops.comment(d, "user", c["key"], "整段")["id"]
        b = next(x for x in v["parts"] if x["title"] == "B 一")
        ops.save(d, b["key"], b["hash"], b["raw"].replace("B 一", "B 二"))
        got = {x["id"]: x["pos"] for x in ops.view(d)["comments"]}
        self.assertEqual((got[cid]["st"], got[cid]["unit"]), ("ok", "A/B 二/C"))
        self.assertEqual((got[whole]["st"], got[whole]["unit"]), ("whole", "A/B 二/C"))

    def test_comment_never_dropped(self):
        c = self.comment("L-02", "每个量词都要变")
        self.p.write_text(SHEET.replace("## L ·", "## M ·").replace("### L-02 把 ¬ 往里推", "### M-07 别的").replace("每个量词都要变", "x"), encoding="utf-8")
        ops.set_mode(self.d, False)
        self.assertEqual([x["id"] for x in self.v()["comments"]], [c])


class Log(Base):
    NASTY = ["-->", "]]", "$5 和 $", "```\ncode", "| a | b |", "### L-09 假条目", "\n\n空行\n\n", "<img src=x onerror=alert(1)>", "🙂 é ü \u2028 x", "字" * 4000, "<<<<<<< 原文"]

    def test_nasty_texts_survive(self):
        ids = [ops.comment(self.d, "user", "L-03", t)["id"] for t in self.NASTY]
        got = {c["id"]: c["text"] for c in self.v()["comments"]}
        self.assertEqual([got[i] for i in ids], self.NASTY)
        self.assertEqual(self.text(), SHEET)

    def test_torn_last_line(self):
        a = ops.comment(self.d, "user", "L-03", "批注一")["id"]
        ops.comment(self.d, "user", "L-03", "批注二")
        data = self.d.log.read_bytes()
        cut = data[:data.rindex("二".encode()) + 1]
        self.d.log.write_bytes(cut)
        c = ops.comment(self.d, "user", "L-03", "批注三")["id"]
        v = self.v()
        self.assertEqual({x["id"] for x in v["comments"]} & {a, c}, {a, c})
        self.assertEqual(sum("读不出来" in p for p in v["problems"]), 1)
        self.assertTrue(self.d.log.read_bytes().startswith(cut))

    def test_lost_log_can_come_back(self):
        a = ops.comment(self.d, "user", "L-03", "一")["id"]
        self.v()
        self.d.log.unlink()
        v = self.v()
        self.assertEqual(v["notes"], [{"kind": "lost", "n": 1}])
        self.d.restore_log()
        self.assertEqual([c["id"] for c in self.v()["comments"]], [a])

    def test_copy_is_merged_by_time(self):
        a = ops.comment(self.d, "user", "L-03", "一")["id"]
        ops.simple(self.d, "user", "state", a, state="resolved")
        old = {"id": "s-old", "at": "2020-01-01T00:00:00.000Z", "by": "user", "t": "state", "to": a, "state": "open"}
        self.d.log.with_name("Test_CheatSheet.批注 2.jsonl").write_text(json.dumps(old) + "\n", encoding="utf-8")
        v = self.v()
        self.assertEqual(v["comments"][0]["status"], "resolved")
        self.assertTrue(any("副本" in p for p in v["problems"]))

    def test_unreadable_log_is_an_error(self):
        ops.comment(self.d, "user", "L-03", "一")
        os.chmod(self.d.log, 0)
        try:
            with self.assertRaises(NoteError):
                self.v()
        finally:
            os.chmod(self.d.log, 0o644)

    def test_wrong_shape_is_a_bad_line(self):
        """格式是 JSON、可是缺了东西或者类型不对的一行：和坏行一样留着并报告，别的批注照样看得到。"""
        good = ops.comment(self.d, "user", "L-03", "好的一条")["id"]
        at = {"at": "2026-01-01T00:00:00.000Z", "by": "user"}
        wrong = [{"id": "a1", "t": "comment"},                                          # 没有 by 和 at
                 {"id": "a2", "t": "comment", **at, "unit": ["L-03"], "text": "x"},
                 {"id": "a3", "t": "comment", **at, "unit": "L-03", "anchor": "zzz", "text": "x"},
                 {"id": "a4", "t": "comment", **at, "unit": "L-03", "anchor": {"pre": "x"}, "text": "x"},
                 {"id": "a5", "t": "comment", **at, "unit": "L-03", "anchor": {"quote": "结束", "pre": None}, "text": "x"},
                 {"id": "a6", "t": "comment", **at, "unit": "L-03", "text": 5},
                 {"id": "a7", "t": "suggest", **at, "unit": "L-03", "kind": "replace", "why": "没有原文"},
                 {"id": "a8", "t": "suggest", **at, "unit": "L-03", "old": "结束", "new": "完", "base": []},
                 {"id": "a9", "t": "tag", **at, "to": [good], "tag": "找不到", "on": True},
                 {"id": "b1", "t": "add", **at, "kind": "item", "unit": "L", "title": "没有内容"},
                 {"id": "b2", "t": "reply", **at, "to": {}, "text": "x"},
                 {"id": "b3", "t": "decide", **at, "to": good, "ok": True, "step": [1]},
                 {"id": "b4", "t": "anchor", **at, "to": good, "unit": 3}]
        head = self.d.log.read_bytes()
        n = head.count(b"\n")
        for k, e in enumerate(wrong):
            with self.subTest(e):
                raw = head + json.dumps(e, ensure_ascii=False).encode() + b"\n"
                self.d.log.write_bytes(raw)
                v = self.v()
                self.assertEqual([c["id"] for c in v["comments"]], [good])
                self.assertEqual(sum(f"第 {n + 1} 行读不出来" in p for p in v["problems"]), 1)
                self.assertTrue(any(f"第 {n + 1} 行读不出来" in p for p in ops.check(self.d)))
                self.assertEqual(self.d.log.read_bytes(), raw, "不改写批注文件")
        self.d.log.write_bytes(head + b'{"id":"z1","t":"later","to":[1],"by":5}\n' + b"[" * 100000 + b"\n")      # 不认识的种类照样放行；套得太深的算坏行
        self.assertEqual(sum("读不出来" in p for p in self.v()["problems"]), 1)
        self.assertIn("z1", [e["id"] for e in self.d.events()[0]])

    def test_bad_line_in_the_second_copy_is_not_a_loss(self):
        ops.comment(self.d, "user", "L-03", "一")
        self.v()
        with open(self.d.home / core.MIRROR, "ab") as f:                # 1.2 版会把这样的行也抄进第二份
            f.write(b'{"id":"a1","t":"comment"}\n')
        self.assertEqual(self.v()["notes"], [])
        before = self.d.log.read_bytes()
        self.d.restore_log()
        self.assertEqual(self.d.log.read_bytes(), before)

    def test_log_linked_to_another_folder_is_not_written(self):
        other = Path(self.t.name, "别处.txt")
        other.write_bytes(b"not mine\n")
        self.d.log.unlink(missing_ok=True)
        self.d.log.symlink_to(other)
        md = self.p.read_bytes()
        h = self.part("L-03")
        for f in (lambda: ops.comment(self.d, "user", "L-03", "一"), lambda: ops.look(self.d, "user", "L-03"), lambda: ops.set_mode(self.d, False),
                  lambda: ops.save(self.d, "L-03", h["hash"], h["raw"].replace("结束", "完了")), lambda: ops.set_label(self.d, "L-03", "必抄")):
            self.raises("链接", f)
        self.assertEqual((other.read_bytes(), self.p.read_bytes()), (b"not mine\n", md))
        self.assertTrue(any("链接" in p for p in self.v()["problems"]))      # 照样打得开，也说得出来
        other.write_text(json.dumps({"id": "a-1", "at": core.now(), "by": "claude", "t": "add", "kind": "item", "unit": "L", "title": "排着队的", "text": "字"}) + "\n")
        self.v()
        self.v()
        self.assertEqual(self.p.read_bytes(), md, "记不下「已经写进去了」，就先不写进正文")
        self.d.log.unlink()
        self.d.log.symlink_to(Path(self.t.name, "还没有.jsonl"))              # 指着一个还不存在的文件：也不替它建
        self.raises("链接", self.d.append, {"id": "x"})
        self.assertFalse(Path(self.t.name, "还没有.jsonl").exists())
        self.d.log.unlink()
        (self.dir / "记录.jsonl").touch()
        self.d.log.symlink_to("记录.jsonl")                                   # 指着同一个文件夹里的：照常
        ops.comment(self.d, "user", "L-03", "一")
        self.assertEqual(len(self.v()["comments"]), 1)

    def test_status(self):
        c = self.comment("L-02", "再拆蕴含")
        st = lambda: self.v()["comments"][0]["status"]
        self.assertEqual(st(), "note")                          # 默认是写给自己看的
        ops.reply(self.d, "user", c, "再补一句")
        self.assertEqual(st(), "note")
        ops.simple(self.d, "user", "ask", c, ask=True)
        self.assertEqual(st(), "open")
        ops.simple(self.d, "user", "ask", c, ask=False)
        self.assertEqual(st(), "note")
        ops.reply(self.d, "claude", c, "答")
        self.assertEqual(st(), "answered")
        ops.reply(self.d, "user", c, "还是不懂")
        self.assertEqual(st(), "open")
        ops.simple(self.d, "user", "state", c, state="resolved")
        self.assertEqual(st(), "resolved")

    def test_short_keeps_original(self):
        c = ops.comment(self.d, "user", "L-03", "嗯就是那个这个不能写在变量前面")["id"]
        ops.simple(self.d, "claude", "short", c, text="¬ 不能写在变量前")
        x = self.v()["comments"][0]
        self.assertEqual((x["short"], x["text"]), ("¬ 不能写在变量前", "嗯就是那个这个不能写在变量前面"))
        self.raises("自己写的", ops.simple, self.d, "claude", "edit", c, text="x")

    def test_same_comment_sent_twice(self):
        for _ in range(2):
            ops.comment(self.d, "user", "L-03", "一", cid="c-20261224-abcdef")
        self.assertEqual(len(self.v()["comments"]), 1)


def _spam(args):
    path, data, n = args
    os.environ["MDNOTE_DATA"] = data
    d = Doc(path)
    for i in range(60):
        d.event("comment", "codex", unit="L-03", anchor=None, text=f"{n}-{i} " + "长" * 3000)


def _remember(a):
    base, data, n = a
    os.environ["MDNOTE_DATA"] = data
    for i in range(15):
        f = Path(base, f"同时-{n}-{i}.md")
        f.write_text("# 标题\n", encoding="utf-8")
        core.remember(Doc(f))
        if i % 5 == 4:                                         # 中间夹着「从列表里移出」，它也整份重写这张表
            ops.forget(Doc(f).id)


class Parallel(Base):
    def test_known_files_from_many_processes(self):
        """几个进程同时登记不同的文件（比如同时运行几条 mdnote open）：每一个都要留在 files.json 里，移出去的那几个都不在。"""
        with multiprocessing.Pool(6) as p:
            p.map(_remember, [(self.t.name, os.environ["MDNOTE_DATA"], n) for n in range(6)])
        got = {Path(f["path"]).name for f in core.known().values()}
        want = {f"同时-{n}-{i}.md" for n in range(6) for i in range(15) if i % 5 != 4}
        self.assertEqual(want - got, set())
        self.assertEqual({x for x in got if x.startswith("同时-")} - want, set())
        self.assertEqual([x for x in os.listdir(os.environ["MDNOTE_DATA"]) if x.endswith(".tmp")], [])

    def test_four_writers(self):
        with multiprocessing.Pool(4) as p:
            p.map(_spam, [(str(self.p), os.environ["MDNOTE_DATA"], n) for n in range(4)])
        ev, bad = self.d.events()
        self.assertEqual((len(ev), bad), (240, []))

    def test_foreign_write_during_save(self):
        """工具保存 L-03 的瞬间，别的程序改了 L-01：两处都要在。"""
        real, hit = self.d._put, []

        def put(data):
            if not hit:
                hit.append(1)
                self.p.write_text(self.text().replace("否定 ∀", "否定全称"), encoding="utf-8")
            return real(data)
        self.d._put = put
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束", "真的结束"))
        self.assertIn("否定全称", self.text())
        self.assertIn("真的结束", self.text())

    def test_foreign_write_same_part(self):
        real, hit = self.d._put, []

        def put(data):
            if not hit:
                hit.append(1)
                self.p.write_text(self.text().replace("结束。", "别人写的。"), encoding="utf-8")
            return real(data)
        p = self.part("L-03")
        self.d._put = put
        self.raises("别处改过", ops.save, self.d, "L-03", p["hash"], p["raw"].replace("结束", "我的"))
        self.assertIn("别人写的。", self.text())
        self.assertNotIn("我的", self.text())
        self.assertEqual([x for x in os.listdir(self.dir) if x.endswith(".tmp")], [])


class Between(Base):
    """工具读完、还没写进去的那一瞬间，别的程序改了同一条：不写，把那处改动拿出来让用户看。"""

    def race(self, act, old, new):
        real, hit = self.d._put, []

        def put(data):
            if not hit:
                hit.append(1)
                self.p.write_text(self.text().replace(old, new), encoding="utf-8")
            return real(data)
        self.d._put = put
        self.raises("别处改过", act)
        self.d._put = real
        self.assertTrue(hit)
        self.assertEqual(self.text(), SHEET.replace(old, new), "别人写的留着，工具的没有写进去")
        self.assertNotIn(new, self.d.accepted(), "没有问过用户，不能算认可")
        self.assertEqual([p["kind"] for p in self.v()["pending"]], ["changed"])

    def test_row_label(self):                                  # 上面插进一行：标签不能落到另一行上
        p = self.part("L-01")
        n = next(i for i, l in enumerate(p["raw"].split("\n")) if "否定 ⇒" in l)
        self.race(lambda: ops.set_label(self.d, "L-01", "必抄", n, p["hash"]), "| 否定 ∃ |", "| 别人加的 | 9 | |\n| 否定 ∃ |")

    def test_item_label(self):
        self.race(lambda: ops.set_label(self.d, "L-03", "必抄"), "结束。", "别人写的。")

    def test_accepted_suggestion(self):
        s = ops.suggest(self.d, "claude", "L-02", "先翻量词\n", "先换量词\n", "更清楚")["id"]
        self.race(lambda: ops.decide(self.d, s, True), "最后检查", "最后再看一遍")
        self.assertEqual([x["state"] for x in self.v()["suggestions"]], ["open"])

    def test_delete(self):
        self.race(lambda: ops.delete(self.d, "L-03"), "结束。", "结束。\n\n别人刚加的一大段")


class Approval(Base):
    def sug(self, unit, old, new, by="codex"):
        return ops.suggest(self.d, by, unit, old, new, "理由")["id"]

    def test_suggestion_does_not_touch_file(self):
        s = self.sug("L-02", "每个量词都要变。", "¬ 每跨过一个量词，∀ 和 ∃ 互换。")
        self.assertEqual(self.text(), SHEET)
        c = self.comment("L-02", "再拆蕴含")
        ops.decide(self.d, s, True)
        self.assertEqual(self.text(), SHEET.replace("每个量词都要变。", "¬ 每跨过一个量词，∀ 和 ∃ 互换。"))
        self.assertEqual(self.pos(c), ("ok", "L-02", "再拆蕴含"))
        self.assertEqual(self.v()["undo"], "接受建议")
        ops.undo(self.d)
        self.assertEqual(self.text(), SHEET)
        self.assertEqual([x["id"] for x in self.v()["suggestions"]], [s])
        self.assertEqual(self.v()["pending"], [])

    def test_return_and_stale(self):
        s = self.sug("L-02", "每个量词都要变。", "x。")
        ops.decide(self.d, s, False, "不好")
        self.assertEqual((self.text(), self.v()["returned"]), (SHEET, 1))
        s = self.sug("L-02", "先翻量词", "翻量词")
        p = self.part("L-02")
        ops.save(self.d, "L-02", p["hash"], p["raw"].replace("往里推。", "往里推！"))
        self.raises("再点一次", ops.decide, self.d, s, True)
        ops.decide(self.d, s, True, confirm=True)
        self.assertIn("1. 翻量词\n", self.text())

    def test_bad_suggestions_refused(self):
        self.raises("0 次", self.sug, "L-02", "没有这句", "x")
        self.raises("切断", self.sug, "L-02", "每个量词都要变。", "x\n### L-09 新")
        self.raises("切断", self.sug, "L-02", "每个量词都要变。", "x\n#### 小结")
        self.raises("不能换行", self.sug, "L-01", "否定 ∀", "否定\n全称")
        self.sug("L-02", "每个量词都要变。", "y。")
        self.raises("同一处", self.sug, "L-02", "量词都要变", "z", by="claude")
        self.assertEqual(self.text(), SHEET)

    def test_unclosed_fence_refused(self):
        p = self.part("L-01")
        self.raises("别的条目", ops.save, self.d, "L-01", p["hash"], p["raw"].replace("| 名称", "```\n| 名称"))
        self.assertEqual(self.text(), SHEET)

    def test_delete_row_keeps_table(self):
        row = "| 否定 ∃ | $\\neg\\exists x\\,P(x)$ | 可删 |"
        ops.decide(self.d, self.sug("L-01", row, ""), True)
        self.assertEqual(self.text(), SHEET.replace(row + "\n", ""))

    def test_multi_line_in_quote_stays_in_quote(self):
        ops.decide(self.d, self.sug("L-02e1/解答", "先翻量词，再拆蕴含。", "先翻量词。\n再拆蕴含。"), True)
        self.assertIn("> 先翻量词。\n> 再拆蕴含。\n", self.text())

    def test_bar_in_table_formula(self):
        ops.decide(self.d, self.sug("L-01", "$\\neg\\forall x\\,P(x)$", "$P(a|b)$"), True)
        self.assertIn("$P(a\\mid b)$", self.text())

    def test_direct_edit_is_asked(self):
        bad = SHEET.replace("每个量词都要变。", "量词不用变。").replace("## L · Logic", "## L · Logik").replace("结束。", "结束！")
        bad = bad.replace("### L-03", "### L-04 直接加的\n\n新内容\n\n### L-03")
        self.p.write_text(bad, encoding="utf-8")
        v = self.v()
        self.assertIn("每个量词都要变。", self.part("L-02", v)["raw"])
        self.assertTrue(self.part("L-02", v)["locked"])
        self.assertIn("新内容", self.part("L-04", v)["raw"])
        kinds = sorted((p["key"], p["kind"]) for p in v["pending"])
        self.assertIn(("L-02", "changed"), kinds)
        self.assertIn(("L-03", "changed"), kinds)
        self.raises("先决定", ops.save, self.d, "L-02", self.part("L-02", v)["hash"], "### L-02 x\ny")
        ops.pending(self.d, "L-02", False)
        self.assertIn("每个量词都要变。", self.text())
        self.assertIn("结束！", self.text())
        ops.pending(self.d, "L-03", True)
        self.assertNotIn("L-03", [p["key"] for p in self.v()["pending"]])
        self.assertIn("结束！", self.part("L-03")["raw"])

    def test_keep_all_never_accepts_losses(self):
        t = SHEET.replace("结束。", "完。")
        t = t[:t.index("### L-02")] + t[t.index("### L-03"):]
        self.p.write_text(t, encoding="utf-8")
        self.assertEqual({p["kind"] for p in self.v()["pending"]}, {"changed", "missing"})
        ops.pending(self.d, None, True)
        left = self.v()["pending"]
        self.assertEqual({p["kind"] for p in left}, {"missing"})
        for k in [p["key"] for p in left]:
            ops.pending(self.d, k, False)
        self.assertEqual(self.v()["pending"], [])
        self.assertEqual([p["key"] for p in split(self.text())], [p["key"] for p in split(SHEET)])

    def test_emptied_file(self):
        self.p.write_text("", encoding="utf-8")
        v = self.v()
        self.assertTrue(v["danger"])
        self.assertIn("L-02", [p["key"] for p in v["parts"]])
        self.raises("恢复", ops.save, self.d, "L-02", "x", "### L-02 y")
        ops.restore_all(self.d)
        self.assertEqual(self.text(), SHEET)
        self.assertFalse(self.v()["pending"])

    def test_save_other_part_while_pending(self):
        self.p.write_text(SHEET.replace("每个量词都要变。", "量词不用变。"), encoding="utf-8")
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束", "完"))
        v = self.v()
        self.assertEqual([x["key"] for x in v["pending"]], ["L-02"])
        self.assertIn("完。", self.part("L-03", v)["raw"])

    def test_strict_off(self):
        ops.set_mode(self.d, False)
        self.p.write_text(SHEET.replace("结束。", "完。"), encoding="utf-8")
        self.assertEqual(self.v()["pending"], [])
        ops.set_mode(self.d, True)
        self.assertIn("完。", self.part("L-03")["raw"])

    def test_delete_takes_examples_and_undo(self):
        self.comment("L-02", "再拆蕴含")
        ops.delete(self.d, "L-02")
        self.assertNotIn("L-02", self.text())
        self.assertIsNone(self.v()["comments"][0]["pos"]["unit"])
        ops.undo(self.d)
        self.assertEqual(self.text(), SHEET)
        self.assertEqual(self.v()["comments"][0]["pos"]["st"], "ok")


class Adds(Base):
    def test_item_and_example(self):
        ops.add(self.d, "claude", "item", "L", "新条目", "正文 $x$")
        ops.add(self.d, "codex", "item", "L", "又一条", "正文")
        ops.add(self.d, "codex", "example", "L-02", "例二", "题目\n--- 解答 ---\n答案")
        self.assertEqual(self.text(), SHEET)
        v = self.v()
        keys = [p["key"] for p in v["parts"]]
        self.assertEqual(keys[-5:], ["L-02e2", "L-02e2/解答", "L-03", "L-04", "L-05"])
        self.assertEqual(self.part("L-04", v)["label"], "待定")
        self.assertEqual(v["pending"], [])
        self.assertEqual(len(v["merged"]), 3)
        self.v()
        self.assertEqual(self.text().count("新条目"), 1)

    def test_numbers_never_reused(self):
        ops.add(self.d, "claude", "item", "L", "四", "x")
        self.v()
        ops.delete(self.d, "L-04")
        ops.add(self.d, "claude", "item", "L", "五", "y")
        self.assertIn("L-05", [p["key"] for p in self.v()["parts"]])

    def test_refusals(self):
        self.raises("模块", ops.add, self.d, "claude", "item", "Z", "x", "y")
        self.raises("级标题", ops.add, self.d, "claude", "item", "L", "x", "## 坏\n")
        self.raises("配对", ops.add, self.d, "claude", "item", "L", "x", "```\n没关")
        self.raises("控制字符", ops.add, self.d, "claude", "item", "L", "x", "$\forall$")


class Review(Base):
    """2026-12-24 四位审查者找到的问题，每条一个测试。"""

    def outside(self, a, b):
        self.assertIn(a, self.text())
        self.p.write_text(self.text().replace(a, b), encoding="utf-8")

    def sheet(self, text, name="n.md", strict=None):
        p = self.dir / name
        p.write_bytes(text.encode())
        d = Doc(p)
        if strict is not None:
            ops.set_mode(d, strict)
        ops.view(d)
        return d

    def test_other_case_is_the_same_file(self):
        other = Doc(self.dir / "test_cheatsheet.md")
        self.assertEqual((other.id, other.path.name), (self.d.id, "Test_CheatSheet.md"))
        (self.dir / "test_cheatsheet.批注.jsonl").write_text(json.dumps({"id": "c-1", "at": "2026", "by": "user", "t": "comment", "unit": "L-02", "text": "旧的"}) + "\n")
        self.assertEqual([c["text"] for c in self.v()["comments"]], ["旧的"])

    def test_delete_suggestion_notices_new_example(self):
        s = ops.suggest_delete(self.d, "codex", "L-02", "重复")["id"]
        self.assertEqual(self.v()["suggestions"][0]["pos"]["kids"], 1)
        ops.add(self.d, "user", "example", "L-02", "我写的", "半小时")
        self.v()
        self.raises("再点一次", ops.decide, self.d, s, True)
        self.assertIn("半小时", self.text())
        ops.decide(self.d, s, True, confirm=True)
        self.assertNotIn("L-02", self.text())

    def test_ai_cannot_set_labels_or_touch_plain_md(self):
        self.raises("先不要写标签", ops.add, self.d, "claude", "item", "L", "x", "标签：必抄\n\n正文")
        self.raises("先不要写标签", ops.add, self.d, "claude", "item", "L", "x", "| 名 | 标签 |\n|---|---|\n| a | 可删 |")
        ops.add(self.d, "claude", "item", "L", "x", "| 名 | 标签 |\n|---|---|\n| a | |")
        d = self.sheet("# T\n\n## A · 引言\n\n字\n")
        self.raises("不是 cheat sheet", ops.add, d, "codex", "item", "A", "x", "y")

    def test_new_module(self):
        self.raises("没有「P」", ops.add, self.d, "claude", "item", "P", "贝叶斯", "x")
        self.raises("开头", ops.add, self.d, "claude", "item", "P", "贝叶斯", "x", "Q · 别的")
        for _ in range(2):
            ops.add(self.d, "claude", "item", "P", "贝叶斯", "x", "P · Probability")
        v = self.v()
        self.assertEqual(self.text().count("## P · Probability\n\n### P-01 贝叶斯\n标签：待定\n"), 1)
        self.assertEqual((v["parts"][-1]["id"], v["pending"], v["refused"]), ("P-02", [], []))

    def test_quote_not_doubled(self):
        s = ops.suggest(self.d, "codex", "L-02e1/解答", "先翻量词，再拆蕴含。", "先翻量词。\n> 再拆蕴含。\n最后检查。", "x")["id"]
        ops.decide(self.d, s, True)
        self.assertIn("> 先翻量词。\n> 再拆蕴含。\n> 最后检查。\n", self.text())

    def test_solution_line_with_spaces(self):
        ops.add(self.d, "codex", "example", "L-02", "例", "题目\n --- 解答 ---  \n答案")
        self.v()
        self.assertIn("题目\n\n##### 解答\n\n答案", self.text())

    def test_returned_suggestion_talks_back(self):
        s = ops.suggest(self.d, "codex", "L-02", "每个量词都要变。", "x。", "短")["id"]
        ops.decide(self.d, s, False, "看不懂")
        self.assertEqual(self.v()["suggestions"], [])
        r = ops.reply(self.d, "codex", s, "意思是互换")["id"]
        self.assertEqual([(x["id"], x["turn"], x["replies"][0]["text"]) for x in self.v()["suggestions"]], [(s, "answered", "意思是互换")])
        ops.reply(self.d, "user", r, "那写清楚")                      # 接在某条回复上，也算同一串
        self.assertEqual((ops.load(self.d)["suggestions"][0]["turn"], self.v()["suggestions"]), ("todo", []))
        n = ops.suggest(self.d, "codex", "L-02", "每个量词都要变。", "∀ 和 ∃ 互换。", "写清楚")
        self.assertEqual((n["re"], ops.load(self.d)["suggestions"][0]["turn"], self.v()["suggestions"][0]["before"]), (s, None, "看不懂"))

    def test_attempt_keeps_open_question(self):
        self.outside("先翻量词，再拆蕴含。", "错的一步")
        self.assertEqual(len(self.v()["pending"]), 1)
        self.raises("先决定", ops.attempt, self.d, "L-02e1", "![](images/a.png)")
        self.assertIn("先翻量词，再拆蕴含。", self.part("L-02e1/解答")["raw"])

    def test_every_part_has_its_own_name(self):
        for t in ("开头\n\n# \n\n正文\n", "---\na: b\n---\n# front\nx\n", "# 例子\n# 例子~2\n# 例子\n# 例子\n"):
            k = [p["key"] for p in split(t)]
            self.assertEqual(len(k), len(set(k)), k)
        d = self.sheet("开头\n\n# \n\n正文\n", strict=True)
        self.assertEqual(ops.view(d)["pending"], [])

    def test_delete_never_takes_a_neighbours_example(self):
        a, b = self.text().index("### L-02 "), self.text().index("#### L-02e1")
        self.p.write_text(self.text()[:a] + self.text()[b:], encoding="utf-8")
        self.assertEqual([p["key"] for p in self.v()["pending"]], ["L-02"])
        self.raises("先决定", ops.delete, self.d, "L-01")
        self.assertIn("L-02e1", self.text())

    def test_missing_heading_does_not_multiply(self):
        t = "# T\n\n## A\n\n甲\n\n### 小节\n\n内容内容\n\n## B\n\n乙\n"
        d = self.sheet(t, strict=True)
        d.path.write_text(t.replace("## A\n\n甲\n\n", ""), encoding="utf-8")
        one = [p["key"] for p in ops.view(d)["pending"]]
        for _ in range(4):
            self.assertEqual([p["key"] for p in ops.view(d)["pending"]], one)
        self.assertEqual(one, ["T/A"])
        ops.pending(d, "T/A", False)
        self.assertEqual((d.read(), ops.view(d)["pending"]), (t, []))

    def test_restore_child_brings_its_parent(self):
        t = "# T\n\n## A\n\n甲\n\n### 小节\n\n内容\n\n## B\n\n乙\n\n## C\n\n丙\n"
        d = self.sheet(t, strict=True)
        d.path.write_text("# T\n\n## B\n\n乙\n\n## C\n\n丙\n", encoding="utf-8")
        ops.view(d)
        ops.pending(d, "T/A/小节", False)
        self.assertEqual((d.read(), ops.view(d)["pending"]), (t, []))

    def test_decide_on_what_was_shown(self):
        self.outside("每个量词都要变。", "第一版")
        seen = {p["key"]: p["v"] for p in self.v()["pending"]}
        self.outside("第一版", "第二版")
        self.raises("又被改了一次", ops.pending, self.d, "L-02", False, seen)
        self.assertIn("第二版", self.text())
        ops.pending(self.d, "L-02", True, {p["key"]: p["v"] for p in self.v()["pending"]})
        self.assertEqual(self.v()["pending"], [])
        self.raises("又回来了", ops.restore_all, self.d)

    def test_save_leaves_other_lines_alone(self):
        t = "# T\n\nold\n\n```bash\n| awk '{print $1|$2}'\n```\n\n|$5|$6|\n|---|---|\n|$x|y$|b|\n"
        d = self.sheet(t)
        p = next(p for p in ops.view(d)["parts"] if p["key"] == "T")
        ops.save(d, "T", p["hash"], p["raw"].replace("old", "new"))
        self.assertEqual(d.read(), t.replace("old", "new"))

    def test_undo_leaves_other_comments_alone(self):
        c = self.comment("L-02", "贴着谓词")
        self.outside("先把 ¬ 写在最外面", "大家先把 ¬ 写在最外面")
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束", "完"))
        ops.undo(self.d)
        ops.pending(self.d, "L-02", True)
        self.assertEqual(self.pos(c), ("ok", "L-02", "贴着谓词"))

    def test_undo_rename_and_twin_titles(self):
        d = self.sheet("# T\n\n## 例子\n\n甲\n\n## 例子\n\n乙\n")
        a, b = (ops.comment(d, "user", k, k)["id"] for k in ("T/例子", "T/例子~2"))
        where = lambda: {c["id"]: c["pos"]["unit"] for c in ops.view(d)["comments"]}
        ops.delete(d, "T/例子")
        self.assertEqual(where(), {a: None, b: "T/例子"})
        ops.undo(d)
        self.assertEqual(where(), {a: "T/例子", b: "T/例子~2"})
        p = next(p for p in ops.view(d)["parts"] if p["key"] == "T")
        ops.save(d, "T", p["hash"], p["raw"].replace("# T", "# U"))
        self.assertEqual(where(), {a: "U/例子", b: "U/例子~2"})
        ops.undo(d)
        self.assertEqual(where(), {a: "T/例子", b: "T/例子~2"})

    def test_undo_only_its_own(self):                           # 撤销只退自己那一处，中间别处的改动都留着
        ids = lambda: self.v()["undo_id"]
        one = self.part("L-01")["raw"]
        ops.delete(self.d, "L-01"); a = ids()
        ops.delete(self.d, "L-03"); b = ids()
        ops.add(self.d, "claude", "item", "L", "AI 加的", "内容")
        v = self.v()
        self.assertEqual((v["undo"], v["undo_id"]), ("删除", b))       # AI 加了东西，照样能撤销
        ops.undo(self.d, a)
        self.assertEqual(self.part("L-01")["raw"], one)
        self.assertNotIn("L-03 ", self.text())
        self.assertIn("AI 加的", self.text())
        self.raises("已经撤销过", ops.undo, self.d, a)
        ops.undo(self.d)
        self.assertIn("### L-03 ", self.text())
        self.assertIn("AI 加的", self.text())
        self.assertEqual(self.v()["pending"], [])
        self.raises("没有可以撤销的", ops.undo, self.d)

    def test_undo_same_part_in_order(self):
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束", "完")); a = self.v()["undo_id"]
        ops.set_label(self.d, "L-03", "必抄")
        t = self.text()
        self.raises("先撤销后面", ops.undo, self.d, a)
        self.assertEqual(self.text(), t)
        ops.undo(self.d); ops.undo(self.d)
        self.assertEqual(self.part("L-03")["raw"], p["raw"])
        self.assertEqual(self.v()["pending"], [])

    def test_undo_own_add(self):
        t = self.text()
        ops.add(self.d, "user", "item", "L", "我加的", "内容")
        self.assertEqual(self.v()["undo"], "加条目")
        ops.undo(self.d)
        self.assertEqual(self.text(), t)
        self.assertEqual((self.v()["pending"], self.v()["undo"]), ([], None))
        ops.add(self.d, "claude", "item", "L", "AI 加的", "内容")
        self.assertIsNone(self.v()["undo"])

    def test_undo_keeps_outside_change(self):
        ops.delete(self.d, "L-01")
        self.v()
        self.outside("结束", "完")                                 # 别的程序同时改了 L-03
        ops.undo(self.d)
        v = self.v()
        self.assertEqual([p["key"] for p in v["pending"]], ["L-03"])
        self.assertIn("L-01", [p["key"] for p in v["parts"]])
        self.assertIn("完", self.text())

    def test_carry_random(self):
        import random
        r = random.Random(5)
        for _ in range(400):
            base = ["# T\n\n"] + [f"## S{i}\n\n字 {i}\n\n" for i in range(8)]
            def mix(tag, base=base):
                out, i = list(base), r.randrange(1, len(base))
                k = r.choice(("del", "edit", "ins"))
                if k == "del": del out[i:i + r.randrange(1, 3)]
                elif k == "edit": out[i] = out[i].replace("字", tag)
                else: out.insert(i, f"## {tag}\n\n新\n\n")
                return k, i, out
            (ka, ia, a), (kb, ib, b) = mix("甲"), mix("乙")
            t = ops.carry("".join(base), "".join(a), "".join(b))
            if t is None:
                self.assertLess(abs(ia - ib), 3)
                continue
            back = ops.carry("".join(a), "".join(base), t)       # 把甲退掉，剩下的正好是乙（两边挨着时，谁先谁后不管）
            if back is not None:
                self.assertEqual(sorted(p["raw"] for p in core.split(back)), sorted(p["raw"] for p in core.split("".join(b))))
            for x, k in (("甲", ka), ("乙", kb)):
                self.assertEqual(x in t, k != "del")

    def test_two_suggestions_one_click_each(self):              # 接受了一条，同一段的另一条不用点两次
        a = ops.suggest(self.d, "claude", "L-03", "结束", "完", "短")["id"]
        b = ops.suggest_label(self.d, "claude", "L-03", "必抄", "常用")["id"]
        ops.decide(self.d, a, True)
        ops.decide(self.d, b, True)
        self.assertEqual(self.part("L-03")["raw"].count("标签：必抄"), 1)
        c = ops.suggest(self.d, "claude", "L-03", "完", "好", "短")["id"]
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].rstrip("\n") + "\n\n又一句\n")
        self.raises("又改过", ops.decide, self.d, c, True)

    def test_original_quote_is_kept(self):
        d = self.sheet("# T\n\n前面的话。这是旧的说法，后面还有话。\n\n另一段\n")
        i = next(p for p in ops.view(d)["parts"] if p["key"] == "T")["raw"].index("旧的说法")
        ops.comment(d, "user", "T", "为什么", i, i + 4)
        d.path.write_text(d.read().replace("旧的说法", "全新内容呢"), encoding="utf-8")
        p = next(p for p in ops.view(d)["parts"] if p["key"] == "T")
        ops.save(d, "T", p["hash"], p["raw"].replace("另一段", "另外一段"))
        self.assertEqual(ops.view(d)["comments"][0]["was"], "旧的说法")

    def test_finder_lock_and_open_fence(self):
        os.chflags(self.p, 2)
        try:
            p = self.part("L-03")
            self.raises("上了锁", ops.save, self.d, "L-03", p["hash"], p["raw"] + "x")
            self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])
        finally:
            os.chflags(self.p, 0)
        self.raises("没有配对", ops.suggest, self.d, "codex", "L-03", "结束。", "结束。\n```\nx", "y")

    def test_reading_commands_do_not_write_accepted(self):
        acc = self.d.accepted()
        self.p.write_text(self.text() + "\n### L-09 新\n标签：待定\n\nx\n", encoding="utf-8")
        ops.KEEP = False
        try:
            ops.load(self.d)
            self.assertEqual(self.d.accepted(), acc)
        finally:
            ops.KEEP = True
        self.v()
        self.assertIn("L-09", self.d.accepted())

    def test_drafts_of_two_windows(self):
        ops.save_drafts(self.d, {"new:a": {"t": 5, "v": {"text": "甲页"}}})
        ops.save_drafts(self.d, {"new:b": {"t": 6, "v": {"text": "乙页"}}, "new:a": {"t": 4, "v": None}})
        self.assertEqual({k: x["v"]["text"] for k, x in self.v()["drafts"].items()}, {"new:a": "甲页", "new:b": "乙页"})
        c = ops.comment(self.d, "user", "L-02", "前半句", cid="c-20261224-abcdef")["id"]
        ops.comment(self.d, "user", "L-02", "前半句，后半句", cid=c)
        self.assertEqual([x["text"] for x in self.v()["comments"]], ["前半句，后半句"])

    def test_unit_names(self):
        ps = self.v()["parts"]
        self.assertEqual([ops.resolve(ps, x) for x in ("l-02", "把 ¬ 往里推", "L-02e1/解答")], ["L-02", "L-02", "L-02e1/解答"])
        d = self.sheet("只有一段话\n")
        self.assertEqual(ops.resolve(ops.view(d)["parts"], "文件开头"), "")
        self.raises("相近的有：L-02", ops.resolve, ps, "L-2")


class UndoPlace(Base):
    """撤销回来的那一段要回到原处：第三次复查重现过的几种情形（2026-12-25）。"""
    F = "---\nformat: cheatsheet-v1\n---\n\n"
    FLAT = F + "# T\n\n## L · Logic\n\n### L-01 一\n标签：待定\n\n一一\n\n### L-02 二\n标签：待定\n\n二二\n"
    TAIL = "".join(f"\n### D{k} · 型{k}\n\n#### 知识点\n\n##### D{k}-01 x{k}\n标签：待定\n\nx{k}\n" for k in range(6, 12))
    TWO = F + "# T\n\n## D · 逻辑\n\n### D5 · FOL\n\n#### 题目\n\n##### D5-e1 题一\n\n题干\n\n###### 解答\n\nTrue。\n\n##### D5-e2 题二\n\n题干二\n\n###### 解答\n\nTrue。\n" + TAIL

    def mk(self, text):
        self.n = getattr(self, "n", 0) + 1
        p = self.dir / f"d{self.n}.md"
        p.write_text(text, encoding="utf-8")
        d = Doc(p)
        ops.view(d)
        return d

    def raw(self, d, key):
        return next(p for p in split(d.read()) if p["key"] == key)["raw"]

    def up(self, d, key):                                      # 一段的上级标题，从近到远
        ps, out, lv = split(d.read()), [], 9
        for p in reversed(ps[:core.index(ps, key) + 1]):
            if 0 < p["level"] < lv:
                out.append(p["title"])
                lv = p["level"]
        return out[1:]

    def outside(self, d, a, b):
        d.path.write_text(d.read().replace(a, b, 1), encoding="utf-8")

    def save(self, d, key, a, b):
        p = next(p for p in ops.view(d)["parts"] if p["key"] == key)
        ops.save(d, key, p["hash"], p["raw"].replace(a, b, 1))

    def test_same_solutions(self):                             # 两道题的解答一个字不差
        d = self.mk(self.TWO)
        ops.delete(d, "D5-e2"); ops.view(d)
        self.outside(d, "True。", "True，因为第一题的理由")
        ops.view(d); ops.undo(d)
        self.assertIn("第一题的理由", self.raw(d, "D5-e1/解答"))
        self.assertNotIn("第一题的理由", self.raw(d, "D5-e2/解答"))
        self.assertEqual([p["key"] for p in ops.view(d)["pending"]], ["D5-e1/解答"])
        d = self.mk(self.TWO)
        ops.delete(d, "D5-e2"); i = ops.view(d)["undo_id"]
        self.save(d, "D5-e1/解答", "True。", "True。我给题一写的理由")
        ops.undo(d, i)
        self.assertIn("我给题一写的理由", self.raw(d, "D5-e1/解答"))
        self.assertEqual(self.raw(d, "D5-e2/解答").strip(), "###### 解答\n\nTrue。")

    def test_same_solutions_plain_file(self):
        d = self.mk("# T\n\n## Aufgabe 1\n\n### Lösung\n\nTODO\n\n## Aufgabe 2\n\nNotiz\n\n### Lösung\n\nTODO\n" + "".join(f"\n## Aufgabe {k}\n\nx{k}\n" for k in range(3, 9)))
        ops.delete(d, "T/Aufgabe 2"); ops.view(d)
        self.outside(d, "TODO", "x = 5")
        ops.view(d); ops.undo(d)
        self.assertIn("x = 5", self.raw(d, "T/Aufgabe 1/Lösung"))
        self.assertIn("TODO", self.raw(d, "T/Aufgabe 2/Lösung"))

    def test_back_under_its_own_heading(self):                 # 删了一节最后一条，AI 接着加了新的一节
        d = self.mk(self.FLAT)
        ops.delete(d, "L-02"); ops.view(d)
        ops.add(d, "claude", "item", "S", "搜索条目", "内容", module="S · Search"); ops.view(d)
        ops.undo(d)
        self.assertEqual(self.up(d, "L-02"), ["L · Logic", "T"])
        self.assertEqual(self.up(d, "S-01"), ["S · Search", "T"])
        d = self.mk(self.TWO)
        last = "D11-01"
        ops.delete(d, last); ops.view(d)
        ops.add(d, "claude", "item", "D12", "新的", "内容", module="D12 · 新题型", to="知识点"); ops.view(d)
        ops.undo(d)
        self.assertEqual(self.up(d, last)[:2], ["知识点", "D11 · 型11"])
        self.assertEqual(self.up(d, "D12-01")[:2], ["知识点", "D12 · 新题型"])

    def test_empty_category(self):                             # 两个题型末尾都是空的「知识点」
        d = self.mk(self.F + "# T\n\n## D · 逻辑\n\n### D3 · 甲\n\n#### 知识点\n\n### D4 · 乙\n\n说明\n\n#### 知识点\n" + self.TAIL)
        ops.delete(d, "T/D · 逻辑/D4 · 乙"); ops.view(d)
        ops.add(d, "claude", "item", "D3", "AI 放进 D3", "内容", to="知识点"); ops.view(d)
        ops.undo(d)
        self.assertEqual(self.up(d, "D3-01")[:2], ["知识点", "D3 · 甲"])

    def test_child_without_parent_is_refused(self):
        d = self.mk(self.FLAT + "\n#### L-02e1 例\n\n题\n\n### L-03 三\n标签：待定\n\n三\n")
        ops.delete(d, "L-02e1"); i = ops.view(d)["undo_id"]
        ops.delete(d, "L-02"); t = d.read()
        with self.assertRaises(NoteError):
            ops.undo(d, i)
        self.assertEqual(d.read(), t)
        ops.undo(d); ops.undo(d)
        self.assertEqual(self.up(d, "L-02e1")[0], "L-02 二")

    def test_batch_add_keeps_outside_card(self):               # AI 和用户同时加，外面又改了 AI 那条
        d = self.mk(self.FLAT)
        ops.add(d, "claude", "item", "L", "AI 的", "AI 内容"); ops.add(d, "user", "item", "L", "我的", "我的内容"); ops.view(d)
        self.outside(d, "AI 内容", "AI 内容，外面改过")
        self.assertEqual([p["key"] for p in ops.view(d)["pending"]], ["L-03"])
        ops.undo(d)
        self.assertEqual([p["key"] for p in ops.view(d)["pending"]], ["L-03"])
        self.assertNotIn("外面改过", d.accepted())
        self.assertNotIn("我的内容", d.read() + d.accepted())

    def test_became_strict_later(self):
        d = self.mk("# 笔记\n\n## 甲\n\n一\n")
        self.save(d, "笔记/甲", "一", "一二")
        d.path.write_text(self.F + d.read(), encoding="utf-8")
        ops.view(d)
        ops.undo(d)
        self.assertNotIn("一二", d.read())
        self.assertNotIn("笔记/甲", [p["key"] for p in ops.view(d)["pending"]])

    def test_old_name_is_written_down(self):                   # 1.1 版记的旧名字：标题再改，批注也跟得上
        d = self.mk("# 练习\n\n## Q1-2 选哪个\n\n内容很短\n")
        d.event("comment", "user", unit="练习/Q1-2 选哪个", text="整段")
        self.save(d, "Q1-2", "选哪个", "选哪一个")
        self.save(d, "练习", "练习", "练习二")
        self.assertEqual([c["pos"]["st"] for c in ops.view(d)["comments"]], ["whole"])

    def test_twin_comment_stays(self):
        d = self.mk("# T\n\n## 例子\n\n甲\n\n## 例子\n\n乙\n")
        ops.delete(d, "T/例子"); ops.view(d)
        ops.comment(d, "user", "T/例子", "关于乙")
        ops.undo(d)
        self.assertIn("乙", self.raw(d, ops.view(d)["comments"][0]["pos"]["unit"]))

    def test_numbers_after_restart(self):
        d = self.mk(self.FLAT)
        ops.delete(d, "L-02"); ops.UNDO.clear()                 # 退出再打开
        ops.add(d, "claude", "item", "L", "新的", "内容"); ops.view(d)
        self.assertIn("### L-03 新的", d.read())

    def test_found_again_comment_follows(self):
        d = self.mk("# T\n\n## 例子\n\n甲\n")
        c = ops.comment(d, "user", "T/例子", "关于甲")["id"]
        ops.simple(d, "user", "del", c)
        self.save(d, "T/例子", "例子", "例子二")
        ops.unremove(d, c)
        self.assertEqual(ops.view(d)["comments"][0]["pos"]["unit"], "T/例子二")

    def test_random_same_text(self):                           # 随便改，撤销最近一次：每一段都还在自己的标题下面
        import random
        r = random.Random(11)
        for _ in range(150):
            d = self.mk(self.TWO)
            keys = [p["key"] for p in split(d.read()) if p["id"]]
            k = r.choice(keys); own = self.up(d, k); before = d.read()
            ops.delete(d, k); ops.view(d)
            n = r.randrange(3)
            if n == 0: ops.add(d, "claude", "item", r.choice(["D5", "D8", "D11"]), "AI", "内容", to=r.choice(["知识点", "易错"]))
            elif n == 1: ops.add(d, "claude", "item", "D12", "AI", "内容", module="D12 · 新", to="知识点")
            if ops.view(d)["undo"] != "删除":
                continue
            ops.undo(d)
            self.assertEqual(self.up(d, k), own)
            if n == 2: self.assertEqual(d.read(), before)


class Misc(Base):
    def test_labels(self):
        ops.set_label(self.d, "L-02", "必抄")
        self.assertIn("### L-02 把 ¬ 往里推\n标签：必抄\n", self.text())
        raw = self.part("L-01")["raw"]
        n = next(i for i, l in enumerate(raw.split("\n")) if "否定 ⇒" in l)
        ops.set_label(self.d, "L-01", "可删", row=n)
        self.assertIn("$\\neg(A\\Rightarrow B)$ | 可删 |", self.text())
        ops.suggest_label(self.d, "claude", "L-01", "必抄", "常考", row="否定 ∀")
        ops.suggest_label(self.d, "claude", "L-03", "必抄", "常考")
        for s in self.v()["suggestions"]:
            ops.decide(self.d, s["id"], True, confirm=True)
        self.assertIn("P(x)$ | 必抄 |\n", self.text())
        self.assertIn("### L-03 另一条\n标签：必抄\n", self.text())

    def test_crlf_and_bom_kept(self):
        data = b"\xef\xbb\xbf" + SHEET.replace("\n", "\r\n").encode()
        self.p.write_bytes(data)
        self.assertEqual(self.v()["pending"], [])
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束", "完"))
        self.assertEqual(self.p.read_bytes(), data.replace("结束".encode(), "完".encode()))

    def test_xattr_survives_save(self):
        import subprocess
        subprocess.run(["xattr", "-w", "test.tag", "v", str(self.p)], check=True)
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束", "完"))
        self.assertEqual(subprocess.run(["xattr", "-p", "test.tag", str(self.p)], capture_output=True, text=True).stdout.strip(), "v")

    def test_image(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 50
        a, b = ops.save_image(self.d, png), ops.save_image(self.d, png)
        self.assertNotEqual(a, b)
        self.assertTrue((self.dir / a).exists())
        self.raises("不是图片", ops.save_image, self.d, b"<svg onload=x>")
        p = self.part("L-02")
        ops.insert_after(self.d, "L-02", p["hash"], 4, f"![]({a})")
        self.assertIn(f"每个量词都要变。\n\n![]({a})\n\n1. 先翻量词", self.text())
        ops.attempt(self.d, "L-02e1", f"![]({b})")
        self.assertIn(f"写成 FOL。\n\n##### 我的做法\n\n![]({b})\n\n##### 解答", self.text())
        self.assertEqual(ops.check(self.d), [])

    def test_check(self):
        self.p.write_text("### L-01 a\n标签：乱\n\n| x | $P(a|b)$ |\n\n单数 $ 号\n\n![](images/none.png)\n\n### L-01 b\n```\n没关\n", encoding="utf-8")
        out = "\n".join(ops.check(self.d))
        for w in ("\\mid", "单数", "none.png", "重复", "没有配对", "不认识"):
            self.assertIn(w, out)

    def test_versions_kept(self):
        for i in range(3):
            p = self.part("L-03")
            ops.save(self.d, "L-03", p["hash"], p["raw"] + f"\n第 {i} 次")
        self.assertEqual(len(list((self.d.home / "versions").glob("*.md"))), 3)


class SourceFolder(unittest.TestCase):
    """源码文件夹里的那一份，不设 MDNOTE_DATA 就不用真正的记录；装好的那一份（没有 .git）照常。"""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.keep = {k: os.environ.get(k) for k in ("MDNOTE_DATA", "MDNOTE_LIVE", "HOME")}
        os.environ["HOME"] = self.t.name                       # 万一拦不住，写到的也只是临时文件夹
        os.environ.pop("MDNOTE_DATA", None)
        os.environ.pop("MDNOTE_LIVE", None)

    def tearDown(self):
        for k, v in self.keep.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.t.cleanup()

    def test_refuses_without_a_data_folder(self):
        from unittest import mock
        with mock.patch.object(core, "source_checkout", lambda: True):
            with self.assertRaises(NoteError) as c:
                core.data_dir()
            self.assertIn("MDNOTE_DATA", str(c.exception))
            self.assertRaises(NoteError, core.known)
            self.assertEqual(os.listdir(self.t.name), [])       # 什么都没有建
            os.environ["MDNOTE_LIVE"] = "yes"                  # 只认 1
            self.assertRaises(NoteError, core.data_dir)
            os.environ["MDNOTE_LIVE"] = "1"
            self.assertEqual(core.data_dir(), Path(self.t.name) / ".local/share/md-notes")
            os.environ.pop("MDNOTE_LIVE")
            os.environ["MDNOTE_DATA"] = self.t.name + "/d"
            self.assertEqual(core.data_dir(), Path(self.t.name + "/d"))

    def test_installed_copy_is_not_affected(self):
        from unittest import mock
        with mock.patch.object(core, "source_checkout", lambda: False):
            self.assertEqual(core.data_dir(), Path(self.t.name) / ".local/share/md-notes")

    def test_command_line_says_so(self):
        import subprocess
        root = Path(core.__file__).resolve().parent
        if not core.source_checkout():
            self.skipTest("这一份不在 git 仓库里")
        f = Path(self.t.name, "x.md")
        f.write_text("# 标题\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("MDNOTE_DATA", "MDNOTE_LIVE")}
        for a in (["todo", str(f)], ["status"], ["export", str(f)], ["open", "--no-browser", str(f)]):
            r = subprocess.run([sys.executable, str(root / "mdnote.py"), *a], capture_output=True, text=True, env={**env, "MDNOTE_OPEN_DRYRUN": "1", "MDNOTE_PORT": "1"})
            self.assertEqual(r.returncode, 1, a)
            self.assertIn("MDNOTE_DATA", r.stderr, a)
        self.assertEqual(sorted(os.listdir(self.t.name)), ["x.md"])
        r = subprocess.run([sys.executable, str(root / "mdnote.py"), "--version"], capture_output=True, text=True, env=env)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, core.VERSION))


class Deep(unittest.TestCase):
    """五级的 cheat sheet：模块 → 题型 → 分类 → 条目 → 解答。"""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        os.environ["MDNOTE_DATA"] = self.t.name + "/data"
        self.p = Path(self.t.name, "S.md")
        self.src = Path(__file__).with_name("sample5.md").read_text(encoding="utf-8")
        self.p.write_text(self.src, encoding="utf-8")
        self.d = core.Doc(self.p)
        self.v = lambda: ops.view(self.d)

    def add(self, unit, to="", kind="item", text="内容", **kw):
        ops.add(self.d, "claude", kind, unit, "新的", text, to=to, **kw)
        v = self.v()
        return v["merged"][-1]["unit"], self.d.read()

    def test_split(self):
        ps = core.split(self.src)
        ids = [p["id"] for p in ps if p["id"]]
        self.assertEqual(ids, ["A1-01", "D4-e1", "D5-01", "D5-02", "D5-e1", "D5-e2", "E1-01", "E1-02"])
        self.assertEqual([p["id"] for p in ps if core.is_item(p)], ["A1-01", "D5-01", "D5-02", "E1-01", "E1-02"])
        self.assertEqual([core.code_of(p) for p in ps if core.code_of(p)], ["A", "A1", "D", "D4", "D5", "E", "E1"])
        self.assertEqual("".join(p["raw"] for p in ps), self.src)
        self.assertTrue(self.v()["sheet"])

    def test_add_into_kind(self):
        uid, t = self.add("D5", "知识点")
        self.assertEqual(uid, "D5-03")
        self.assertLess(t.index("| 否定 ∃"), t.index("##### D5-03 新的\n标签：待定\n\n内容\n"))
        self.assertLess(t.index("##### D5-03"), t.index("#### 解答方法"))
        uid, t = self.add("D5", "易错")                          # 这一类还没有：补上标题，放在题目后面
        self.assertEqual(uid, "D5-04")
        self.assertIn("#### 易错\n\n##### D5-04 新的", t)
        self.assertLess(t.index("##### D5-e2"), t.index("##### D5-04"))
        self.assertLess(t.index("##### D5-04"), t.index("## E · 概率"))
        uid, t = self.add("D4", "知识点")                        # 排在「题目」前面
        self.assertEqual(uid, "D4-01")
        self.assertLess(t.index("#### 知识点\n\n##### D4-01"), t.index("##### D4-e1"))
        self.assertEqual(ops.check(self.d), [])

    def test_add_needs_kind_and_type(self):
        for unit, to, msg in (("D5", "", "--to"), ("D", "知识点", "D4、D5"), ("D9", "知识点", "没有「D9」"), ("D5", "随便", "没有「随便」"), ("D5", "题目", "example")):
            with self.assertRaises(NoteError) as x:
                self.add(unit, to)
            self.assertIn(msg, str(x.exception))
        self.assertEqual(self.d.read(), self.src)

    def test_new_type(self):
        uid, t = self.add("D9", "解答方法", module="D9 · 新题型")
        self.assertEqual(uid, "D9-01")
        self.assertIn("### D9 · 新题型\n\n#### 解答方法\n\n##### D9-01 新的", t)
        self.assertLess(t.index("### D9"), t.index("## E · 概率"))

    def test_page_buttons(self):                                 # 页面给的是那一段的名字
        k = next(p["key"] for p in core.split(self.src) if p["title"] == "知识点" and "D5" in p["key"])
        ops.add(self.d, "user", "item", k, "我加的", "内容")
        k2 = next(p["key"] for p in core.split(self.src) if p["title"] == "题目" and "D5" in p["key"])
        ops.add(self.d, "user", "example", k2, "我的题", "题\n--- 解答 ---\n答")
        self.assertEqual([m["unit"] for m in self.v()["merged"]], ["D5-03", "D5-e3"])

    def test_example(self):
        uid, t = self.add("D5", kind="example", text="题\n--- 解答 ---\n答")
        self.assertEqual(uid, "D5-e3")
        self.assertIn("##### D5-e3 新的\n\n题\n\n###### 解答\n\n答", t)
        uid, t = self.add("D5-02", kind="example", text="题")     # 写了条目的编号，也放进这个题型的「题目」
        self.assertEqual(uid, "D5-e4")
        uid, t = self.add("E1", kind="example", text="题")
        self.assertLess(t.index("#### 题目\n\n##### E1-e1"), t.index("#### 易错"))
        with self.assertRaises(NoteError):
            self.add("D5", kind="example", text="题\n\n###### 小标题")

    def test_label(self):
        ops.set_label(self.d, "D5-02", "必抄")
        self.assertEqual(self.d.read(), self.src.replace("写成 FOL\n标签：待定", "写成 FOL\n标签：必抄"))

    def test_picture_into_example(self):
        self.v()
        ops.attempt(self.d, "D5-e1", "![](images/a.png)")
        self.assertIn("交了作业。\n\n###### 我的做法\n\n![](images/a.png)\n\n###### 解答", self.d.read())

    def test_code_needs_dot(self):                               # 「BFS 的写法」「CNF 怎么写」不是题型
        ps = core.split("## D · 逻辑\n\n### D7 · 归结\n\n#### CNF 怎么写\n\n###### BFS 的写法\n\n### L：别的\n")
        self.assertEqual([core.code_of(p) for p in ps], ["D", "D7", "", "", "L"])

    def test_small_heading_is_no_module(self):
        self.d.write(lambda t: t.replace("先定外层", "先定外层\n\n###### CNF：写法\n\n内容", 1))
        self.assertEqual(self.add("D5", "知识点")[0], "D5-03")

    def test_tip_goes_to_its_module(self):                       # TD9 是 D 模块的小技巧
        uid, t = self.add("TD9", "知识点", module="TD9 · 小技巧")
        self.assertEqual(uid, "TD9-01")
        self.assertLess(t.index("### TD9 · 小技巧"), t.index("## E · 概率"))
        for unit, mod in (("X1", "X1 · 没有模块"), ("X", "X · 新模块")):
            for to in ("知识点", ""):
                with self.assertRaises(NoteError) as x:
                    self.add(unit, to, module=mod)
                self.assertIn("还没有 X 这个模块", str(x.exception))

    def test_bare_kind_is_not_guessed(self):                     # 「知识点」有好几处
        with self.assertRaises(NoteError) as x:
            self.add("知识点")
        self.assertIn("请写明是哪个题型", str(x.exception))
        self.assertEqual(self.d.read(), self.src)

    def test_add_checks_fence_at_once(self):                     # 没配对的 ``` 当场报错，字还留在表单里
        n = len(self.v()["refused"])
        with self.assertRaises(NoteError):
            self.add("D5", "知识点", text="~~~\n```\n代码\n```\n~~~~~\n````\n```")
        self.assertEqual(len(self.v()["refused"]), n)

    def test_names_from_1_1(self):                               # 1.1 版里 Q1-2 不算编号，名字是整条标题
        p = Path(self.t.name, "普通.md")
        p.write_text("# 练习\n\n## Q1-2 选哪个\n\n内容\n\n### 小节\n\n更多\n", encoding="utf-8")
        d = core.Doc(p)
        ops.view(d)
        for u in ("练习/Q1-2 选哪个", "练习/Q1-2 选哪个/小节"):
            d.event("comment", "user", unit=u, text="整段")
        self.assertEqual([c["pos"] for c in ops.view(d)["comments"]], [{"unit": "Q1-2", "st": "whole"}, {"unit": "Q1-2/小节", "st": "whole"}])

    def test_twin_headings_keep_apart(self):                    # 同名标题下的同名小节：删了第一个，它的批注不能跑到第二个那里
        p = Path(self.t.name, "同名.md")
        p.write_text("# 笔记\n\n## 练习\n\n### 解答\n\n甲\n\n## 练习\n\n### 解答\n\n乙\n", encoding="utf-8")
        d = core.Doc(p)
        ops.view(d)
        d.event("comment", "user", unit="笔记/练习/解答", text="甲的")
        p.write_text("# 笔记\n\n## 练习\n\n## 练习\n\n### 解答\n\n乙\n", encoding="utf-8")
        self.assertEqual(ops.view(d)["comments"][0]["pos"]["st"], "gone")
        ps = core.split("# 练习\n\n## Blatt 1\n\n### Q1-2 甲\n\n## Blatt 2\n\n### Q1-2 乙\n")
        self.assertEqual([p.get("was") for p in ps if p["id"]], ["练习/Blatt 1/Q1-2 甲", "练习/Blatt 2/Q1-2 乙"])

    def test_fence_at_end_of_file(self):
        n = self.d.read()
        with self.assertRaises(NoteError):
            self.add("E1", "易错", text="~~~\n```\n代码")
        self.assertEqual(self.d.read(), n)
        self.assertIn("````\n```\ncode\n````", self.add("E1", "易错", text="````\n```\ncode\n````")[1])

    def test_examples_have_no_label(self):
        with self.assertRaises(NoteError) as x:
            ops.suggest_label(self.d, "claude", "D5-e1", "必抄", "x")
        self.assertIn("题目没有标签", str(x.exception))

    def test_code_as_name(self):
        ps = core.split(self.src)
        self.assertEqual(ops.resolve(ps, "文件开头"), "front")
        with self.assertRaises(NoteError) as x:
            ops.resolve(ps, "量词")
        self.assertIn("D5-01", str(x.exception))
        self.assertEqual(ops.resolve(ps, "D5"), next(p["key"] for p in ps if p["title"].startswith("D5 ·")))
        self.assertEqual(ops.resolve(ps, "d5"), ops.resolve(ps, "D5"))
        with self.assertRaises(NoteError) as x:
            ops.resolve(ps, "D5-99")
        self.assertLess(len(str(x.exception)), 400)


class Mark(unittest.TestCase):
    setUp = Deep.setUp

    def mark(self, unit, q, **kw):
        raw = next(p["raw"] for p in self.v()["parts"] if p["key"] == unit)
        i = raw.index(q)
        return ops.comment(self.d, "user", unit, "", i, i + len(q), mark=True, **kw)["id"]

    def test_mark(self):
        m = self.mark("D5-02", "先定外层")
        c = self.v()["comments"][0]
        self.assertEqual((c["status"], c["mark"], c["text"], c["pos"]["st"]), ("mark", True, "", "ok"))
        with self.assertRaises(NoteError):
            ops.reply(self.d, "claude", m, "x")
        with self.assertRaises(NoteError):
            ops.comment(self.d, "user", "D5-02", "", mark=True)      # 标记要选中字
        with self.assertRaises(NoteError):
            ops.comment(self.d, "user", "D5-02", "  ")               # 批注不能是空的
        ops.simple(self.d, "user", "del", m)
        self.assertEqual(self.v()["comments"], [])
        self.assertEqual(self.d.read(), self.src)

    def test_mark_follows_text(self):
        self.mark("D5-02", "再写里层")
        p = next(p for p in self.v()["parts"] if p["key"] == "D5-02")
        ops.save(self.d, "D5-02", p["hash"], p["raw"].replace("先定外层", "第一步，先定最外层"))
        c = self.v()["comments"][0]
        self.assertEqual(c["pos"]["st"], "ok")
        p = next(p for p in self.v()["parts"] if p["key"] == "D5-02")
        self.assertEqual(p["raw"][c["pos"]["s"]:c["pos"]["e"]], "再写里层")

    def test_ask_on_save(self):
        c = ops.comment(self.d, "user", "D5-02", "为什么", ask=True)["id"]
        self.assertEqual(self.v()["comments"][0]["status"], "open")
        ops.reply(self.d, "claude", c, "因为")
        ops.reply(self.d, "user", c, "还是不懂")
        self.assertEqual(self.v()["comments"][0]["status"], "open")
        st = lambda: self.v()["comments"][0]["status"]
        ops.simple(self.d, "user", "ask", c, ask=False)              # 「只给自己看」：AI 说过话以后也管用
        self.assertEqual(st(), "note")
        ops.reply(self.d, "user", c, "再记一句")
        self.assertEqual(st(), "note")
        ops.simple(self.d, "user", "ask", c, ask=True)
        self.assertEqual(st(), "open")
        ops.reply(self.d, "claude", c, "好")
        ops.simple(self.d, "user", "ask", c, ask=False)
        ops.reply(self.d, "claude", c, "又说一句")
        ops.reply(self.d, "user", c, "那再问")
        self.assertEqual(st(), "open")


if __name__ == "__main__":
    unittest.main()
