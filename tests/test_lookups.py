"""「查过」的记录和批注上的快捷标签。只用临时文件夹里自编的内容。"""
import contextlib, io, json, os, sys, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote, mdnote_core as core, mdnote_ops as ops
from mdnote_core import Doc
from tests.core_fixture import SHEET, Base

ROWS = ("---\nformat: cheatsheet-v1\n---\n\n# T\n\n## L · 逻辑\n\n### L-01 三列\n标签：必抄\n\n| 名称 | 公式 | 标签 |\n|---|---|---|\n| 甲 | $a$ | |\n| 乙 | $b$ | |\n| 丙 | $c$ | |\n\n"
        "### L-02 两列\n\n| 名称 | 标签 |\n|---|---|\n| 子 | |\n| 丑 | 必抄 |\n")
TWINS = "---\nformat: cheatsheet-v1\n---\n\n# T\n\n## L · 逻辑\n\n### L-02 甲\n标签：必抄\n\n一\n\n### L-02 乙\n\n二\n\n### L-03 丙\n\n三\n"


class Looks(Base):
    def at(self, when):
        """让接下来写下的记录都带这个时间（世界时）。"""
        return mock.patch.object(core, "now", lambda: when)

    def lines(self, d=None):
        return [json.loads(l) for l in (d or self.d).log.read_text(encoding="utf-8").splitlines() if l.strip()] if (d or self.d).log.exists() else []

    def looks(self, d=None):
        return {(g["unit"], g["row"]): g["n"] for g in self.v(d)["looks"]}

    def row(self, unit, word):
        p = self.part(unit)
        return next(n for n, l in enumerate(p["raw"].split("\n")) if word in l), p["hash"]

    def table(self, since=None, d=None):
        return ops.look_table(ops.load(d or self.d), since)

    def stamp(self, p=None):
        """正文文件有没有被写过：换没换文件（原子写入会换）、大小、改动时间。"""
        x = os.stat(p or self.p)
        return x.st_ino, x.st_size, x.st_mtime_ns

    def clock(self, tz):
        """这一个测试里把电脑的时区换成 tz，完了换回去。"""
        was = os.environ.get("TZ")

        def back():
            os.environ.pop("TZ", None) if was is None else os.environ.__setitem__("TZ", was)
            time.tzset()
        self.addCleanup(back)
        os.environ["TZ"] = tz
        time.tzset()

    def cli(self, *a):
        out, err, keep = io.StringIO(), io.StringIO(), ops.KEEP
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = mdnote.main(list(a))
        finally:
            ops.KEEP = keep                                        # 命令行会把它关掉（只看不记）；真用的时候一条命令一个进程，这里要自己放回去
        return rc, out.getvalue() + err.getvalue()

    # ---- 记一次、取消一次

    def test_record_only_appends_one_line(self):
        before, md = self.d.log.read_bytes() if self.d.log.exists() else b"", self.text()
        with self.at("2026-03-01T10:00:00.000Z"):
            e = ops.look(self.d, "user", "L-02")
        self.assertEqual((e["t"], e["unit"], e["by"], e["id"][:2], e["title"]), ("look", "L-02", "user", "l-", "把 ¬ 往里推"))
        self.assertNotIn("row", e)
        self.assertEqual(self.text(), md, "记「查过」不能动正文")
        after = self.d.log.read_bytes()
        self.assertTrue(after.startswith(before) and after[len(before):].count(b"\n") == 1, "只往批注文件里追加一行")
        with self.at("2026-03-01T10:00:05.000Z"):
            ops.look(self.d, "user", "L-02")
        with self.at("2026-03-02T10:00:00.000Z"):
            ops.look(self.d, "user", "L-02")
        g = next(g for g in self.v()["looks"] if g["unit"] == "L-02")
        self.assertEqual((g["n"], g["row"], g["line"], [n for _, n in g["days"]]), (3, None, None, [2, 1]))
        self.assertEqual(len(ops.UNDO.get(self.d.id) or []), 0, "不是改正文，不进撤销的那一串")

    def test_markdown_file_is_never_written(self):
        """字一样也不行：正文文件连碰都不碰（不重写、不换文件、改动时间不变），认可的那一版也一样。"""
        line, base = self.row("L-01", "否定 ∀")
        c = ops.comment(self.d, "user", "L-02", "卡住了")["id"]
        md, acc = self.stamp(), self.stamp(self.d.acc_path)
        with self.at("2026-03-01T10:00:00.000Z"):
            a = ops.look(self.d, "user", "L-02")
            ops.look(self.d, "user", "L-01", line, base)
        ops.unlook(self.d, "user", a["id"])
        ops.tag(self.d, "user", c, "缺一步")
        ops.tag(self.d, "user", c, "缺一步", False)
        ops.comment(self.d, "user", "L-03", "", tags=["找不到"])
        self.v()
        self.cli("lookups", str(self.p))
        self.assertEqual(self.stamp(), md, "正文文件被碰过了")
        self.assertEqual(self.stamp(self.d.acc_path), acc, "认可的那一版被碰过了")

    def test_two_clicks_within_two_seconds_count_once(self):
        with self.at("2026-03-01T10:00:00.000Z"):
            a = ops.look(self.d, "user", "L-02")
        with self.at("2026-03-01T10:00:01.900Z"):
            b = ops.look(self.d, "user", "L-02")
            c = ops.look(self.d, "user", "L-03")                    # 别的条目照算
            line, base = self.row("L-01", "否定 ∀")
            ops.look(self.d, "user", "L-01", line, base)
            ops.look(self.d, "user", "L-01", line, base)
            ops.look(self.d, "user", "L-01")                        # 条目和它的一行是两处
        self.assertEqual(a["id"], b["id"])
        self.assertNotEqual(a["id"], c["id"])
        self.assertEqual(self.looks(), {("L-02", None): 1, ("L-03", None): 1, ("L-01", "否定 ∀"): 1, ("L-01", None): 1})
        with self.at("2026-03-01T10:00:02.000Z"):
            ops.look(self.d, "user", "L-02")
        self.assertEqual(self.looks()[("L-02", None)], 2)
        self.assertEqual(sum(e["t"] == "look" for e in self.lines()), 5)

    def test_cancel_adds_a_line_and_deletes_nothing(self):
        with self.at("2026-03-01T10:00:00.000Z"):
            a = ops.look(self.d, "user", "L-02")
        with self.at("2026-03-01T10:00:10.000Z"):
            b = ops.look(self.d, "user", "L-02")
        before = self.d.log.read_bytes()
        off = ops.unlook(self.d, "user", b["id"])
        self.assertEqual((off["t"], off["to"]), ("lookoff", b["id"]))
        self.assertTrue(self.d.log.read_bytes().startswith(before), "取消是追加一条，原来那条还在")
        self.assertEqual(self.looks(), {("L-02", None): 1})
        self.assertEqual(ops.unlook(self.d, "user", b["id"])["id"], off["id"], "再取消一次不会多写一行")
        self.assertEqual(sum(e["t"] == "lookoff" for e in self.lines()), 1)
        self.raises("没有这一次", ops.unlook, self.d, "user", "l-nope")
        self.raises("没有这一次", ops.unlook, self.d, "user", off["id"])
        ops.unlook(self.d, "user", a["id"])
        self.assertEqual(self.looks(), {})
        with self.at("2026-03-01T10:00:10.500Z"):                   # 刚取消的那次不挡着再记一次
            ops.look(self.d, "user", "L-02")
        self.assertEqual(self.looks(), {("L-02", None): 1})
        self.assertEqual([e["t"] for e in self.lines()].count("look"), 3)

    def test_only_items_and_rows_with_a_label_column(self):
        self.raises("只记在带编号的条目", ops.look, self.d, "user", "L-02e1")
        self.raises("只记在带编号的条目", ops.look, self.d, "user", "Test Cheat Sheet/L · Logic")
        self.raises("不在文件里", ops.look, self.d, "user", "L-99")
        line, base = self.row("L-02", "先翻量词")
        self.raises("带「标签」一列的表格", ops.look, self.d, "user", "L-02", line, base)
        head, base = self.row("L-01", "| 名称 |")
        self.raises("带「标签」一列的表格", ops.look, self.d, "user", "L-01", head, base)
        line, base = self.row("L-01", "否定 ∀")
        self.raises("刚刚变过", ops.look, self.d, "user", "L-01", line, "旧的")
        self.raises("刚刚变过", ops.look, self.d, "user", "L-01", line)
        self.raises("行号不对", ops.look, self.d, "user", "L-01", "7", base)
        self.assertEqual(self.lines(), [])

    def test_plain_markdown_has_no_lookups(self):
        p = self.dir / "普通.md"
        p.write_text("# 笔记\n\n## 一节\n\n| 名称 | 标签 |\n|---|---|\n| 甲 | |\n", encoding="utf-8")
        d = Doc(p)
        self.assertEqual(self.v(d)["looks"], [])
        self.raises("只记在带编号的条目", ops.look, d, "user", "笔记/一节")
        self.assertFalse(d.log.exists())
        c = ops.comment(d, "user", "笔记/一节", "", tags=["找不到"])           # 快捷标签是批注上的，普通文件也能用
        self.assertEqual(self.v(d)["comments"][0]["tags"], ["找不到"])
        self.assertEqual(self.table(d=d)["items"][0]["tags"]["找不到"], 1)
        self.assertEqual(c["text"], "")

    # ---- 表格的一行

    def test_row_is_stored_by_name_not_by_line(self):
        line, base = self.row("L-01", "否定 ∃")
        e = ops.look(self.d, "user", "L-01", line, base)
        self.assertEqual(e["row"], "否定 ∃")
        g = self.v()["looks"][0]
        self.assertEqual((g["unit"], g["row"], g["line"], g["n"]), ("L-01", "否定 ∃", line, 1))
        p = self.part("L-01")                                         # 上面多了一行、这一行改了标签：还是它
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("| 否定 ∀ |", "| 双重否定 | $\\neg\\neg A$ | |\n| 否定 ∀ |").rstrip("\n"))
        line2, base2 = self.row("L-01", "否定 ∃")
        self.assertEqual(line2, line + 1)
        ops.set_label(self.d, "L-01", "必抄", line2, base2)
        g = self.v()["looks"][0]
        self.assertEqual((g["row"], g["line"], g["n"]), ("否定 ∃", line2, 1))
        self.assertEqual(sum(e["t"] == "anchor" for e in self.lines()), 0, "名字没变，不用再记")

    def test_row_renamed_in_the_tool_follows_and_undo_brings_it_back(self):
        line, base = self.row("L-01", "否定 ∀")
        e = ops.look(self.d, "user", "L-01", line, base)
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("| 否定 ∀ |", "| 全称的否定 |").rstrip("\n"))
        self.assertEqual(self.looks(), {("L-01", "全称的否定"): 1})
        moved = [x for x in self.lines() if x["t"] == "anchor" and x["to"] == e["id"]]
        self.assertEqual([(x["unit"], x["row"], x["by"]) for x in moved], [("L-01", "全称的否定", "tool")])
        ops.undo(self.d)
        self.assertEqual(self.looks(), {("L-01", "否定 ∀"): 1})
        self.assertEqual(self.table()["lost"], [])

    def test_row_renamed_outside_is_reported_not_guessed(self):
        line, base = self.row("L-01", "否定 ∀")
        ops.look(self.d, "user", "L-01", line, base)
        ops.set_mode(self.d, False)
        self.p.write_text(self.text().replace("| 否定 ∀ |", "| 否定 ∀（常用） |").replace("| 否定 ⇒ |", "| 见否定 ∀ |"), encoding="utf-8")
        self.assertEqual(self.looks(), {}, "别的行里含着原来那几个字，也不能算到它头上")
        self.assertEqual([(x["unit"], x["row"], x["count"]) for x in self.table()["lost"]], [("L-01", "否定 ∀", 1)])
        self.p.write_text(SHEET, encoding="utf-8")                    # 名字改回来，记录又对上了
        self.assertEqual(self.looks(), {("L-01", "否定 ∀"): 1})

    def test_one_row_under_two_names_is_counted_together(self):
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("| 否定 ∃ |", "| 否定 ∀ |").rstrip("\n"))      # 两行的第一格一样：名字用整行
        line, base = self.row("L-01", "\\forall")
        with self.at("2026-03-01T10:00:00.000Z"):
            long = ops.look(self.d, "user", "L-01", line, base)["row"]
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("| 否定 ∀ | $\\neg\\exists", "| 否定 ∃ | $\\neg\\exists").rstrip("\n"))      # 另一行改回去，第一格又分得清了
        line, base = self.row("L-01", "\\forall")
        with self.at("2026-03-01T10:00:10.000Z"):
            short = ops.look(self.d, "user", "L-01", line, base)["row"]
        self.assertEqual((short, long), ("否定 ∀", "否定 ∀ | $\\neg\\forall x\\,P(x)$"))
        self.assertEqual(self.looks(), {("L-01", "否定 ∀"): 2}, "同一行的合在一起，报现在的名字")

    def test_row_replaced_in_the_tool_is_not_a_rename(self):
        line, base = self.row("L-01", "否定 ∀")
        ops.look(self.d, "user", "L-01", line, base)
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("| 否定 ∀ | $\\neg\\forall x\\,P(x)$ |", "| 德摩根 | $\\neg(A\\land B)$ |").rstrip("\n"))
        self.assertEqual(self.looks(), {}, "整行都换了：是另一行，不跟过去")
        self.assertEqual([(x["row"], x["count"]) for x in self.table()["lost"]], [("否定 ∀", 1)])
        ops.undo(self.d)
        self.assertEqual(self.looks(), {("L-01", "否定 ∀"): 1})

    def test_row_gone_is_kept_and_reported(self):
        line, base = self.row("L-01", "否定 ⇒")
        ops.look(self.d, "user", "L-01", line, base)
        ops.look(self.d, "user", "L-01")
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], "\n".join(l for l in p["raw"].split("\n") if "否定 ⇒" not in l).rstrip("\n"))
        self.assertEqual(self.looks(), {("L-01", None): 1})
        t = self.table()
        self.assertEqual([(x["unit"], x["row"], x["count"]) for x in t["lost"]], [("L-01", "否定 ⇒", 1)])
        self.assertEqual([(x["unit"], x["row"]) for x in t["items"]], [("L-01", None)])
        self.assertEqual(sum(e["t"] == "look" for e in self.lines()), 2)
        ops.undo(self.d)
        self.assertEqual(self.looks(), {("L-01", None): 1, ("L-01", "否定 ⇒"): 1})

    def test_rows_that_look_alike(self):
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("| 否定 ∃ |", "| 否定 ∀ |").rstrip("\n") + "\n| 一样 | $x$ | |\n| 一样 | $x$ | 可删 |")
        line, base = self.row("L-01", "\\forall")
        e = ops.look(self.d, "user", "L-01", line, base)
        self.assertEqual(e["row"], "否定 ∀ | $\\neg\\forall x\\,P(x)$", "第一格分不清时，用标签之外的那几格")
        self.assertEqual(self.v()["looks"][0]["line"], line)
        twin = [n for n, l in enumerate(self.part("L-01")["raw"].split("\n")) if "一样" in l]
        self.raises("分不清是哪一行", ops.look, self.d, "user", "L-01", twin[0], base)
        self.assertEqual(ops.row_line(self.part("L-01")["raw"], "一样"), -1)
        self.assertEqual(ops.row_line(self.part("L-01")["raw"], "否定 ⇒"), twin[0] - 1)
        self.assertEqual(ops.row_line(self.part("L-01")["raw"], "exists"), -1, "只认一模一样的名字，不按含着几个字去猜")

    def rows(self, text=ROWS):
        p = self.dir / "行.md"
        p.write_text(text, encoding="utf-8")
        d = Doc(p)
        self.v(d)
        return d

    def edit(self, d, unit, f):
        p = self.part(unit, self.v(d))
        ops.save(d, unit, p["hash"], f(p["raw"]).rstrip("\n"))

    def look_row(self, d, unit, word, n=1):
        p = self.part(unit, self.v(d))
        line = next(i for i, l in enumerate(p["raw"].split("\n")) if word in l)
        for k in range(n):
            with self.at(f"2026-03-01T10:00:{10 * k:02d}.000Z"):
                e = ops.look(d, "user", unit, line, p["hash"])
        return e

    def lost(self, d):
        return [(x["unit"], x["row"], x["count"], x["why"]) for x in self.table(d=d)["lost"]]

    def test_two_column_row_replaced_is_not_followed(self):
        """只有名字和标签两列：没有别的格子可对，换了名字就是换了一行，不跟过去。"""
        d = self.rows()
        self.look_row(d, "L-02", "| 子 |")
        self.edit(d, "L-02", lambda r: r.replace("| 子 |", "| 卯 |"))
        self.assertEqual(self.looks(d), {})
        self.assertEqual(self.lost(d), [("L-02", "子", 1, "表格的这一行现在没有了")])
        self.assertEqual([e for e in self.lines(d) if e["t"] == "anchor"], [], "没有跟过去，也就不用记")
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-02", "子"): 1})

    def test_names_passed_along_in_one_edit(self):
        """同一次编辑里：甲改叫乙，原来的乙改叫戊。每一行的次数跟着那一行走，不跟着名字跑到另一行去。"""
        d = self.rows()
        self.look_row(d, "L-01", "| 甲 |")
        self.look_row(d, "L-01", "| 乙 |", 2)
        self.edit(d, "L-01", lambda r: r.replace("| 乙 | $b$", "| 戊 | $b$").replace("| 甲 | $a$", "| 乙 | $a$"))
        self.assertEqual(self.looks(d), {("L-01", "乙"): 1, ("L-01", "戊"): 2}, "公式是 $a$ 的那一行查过 1 次，$b$ 的那一行 2 次")
        self.assertEqual(self.lost(d), [])
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})

    def test_name_taken_over_is_not_counted_for_the_other_row(self):
        """同一次编辑里删了乙那一行、又把甲改叫乙：原来乙的次数不能算到现在叫乙的那一行（它是原来的甲）头上。"""
        d = self.rows()
        self.look_row(d, "L-01", "| 甲 |")
        self.look_row(d, "L-01", "| 乙 |", 2)
        self.edit(d, "L-01", lambda r: r.replace("| 乙 | $b$ | |\n", "").replace("| 甲 | $a$", "| 乙 | $a$"))
        self.assertEqual(self.looks(d), {})
        self.assertEqual(self.lost(d), [("L-01", "乙", 2, "改表格的时候，分不清是不是原来那一行，对不上了"), ("L-01", "甲", 1, "表格的这一行现在没有了")])
        self.assertEqual(self.v(d)["looks_lost"], {"L-01": 3})
        self.edit(d, "L-01", lambda r: r.replace("$c$", "$c'$"))                     # 之后再改别处，对不上的还是对不上
        self.assertEqual(self.looks(d), {})
        ops.undo(d)
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})
        self.assertEqual(self.lost(d), [])

    def put_rows(self, d, *rows):
        self.edit(d, "L-01", lambda r: "\n".join(r.split("\n")[:5] + [f"| {a} | {b} | |" for a, b in rows]))

    def test_undo_brings_back_every_lookup(self):
        """名字没变的「查过」不用另记，撤销时也不能再按名字算一遍：正文一个字不差地回来了，次数也要回到原样。"""
        d = self.rows()
        for before, after in (([("甲", 1)], [("甲", 2), ("乙", 1)]), ([("甲", 1), ("乙", 2)], [("甲", 3), ("丙", 1), ("乙", 2)])):
            self.put_rows(d, *before)
            self.look_row(d, "L-01", "| 甲 |")
            was, text = ops.looks_view(ops.load(d)), d.read()
            self.put_rows(d, *after)
            self.assertEqual(set(self.looks(d)), {("L-01", "甲")})
            ops.undo(d)
            self.assertEqual((d.read(), ops.looks_view(ops.load(d))), (text, was))
            self.assertEqual(self.lost(d), [])

    def test_untouched_row_keeps_its_lookups_when_its_name_is_shared(self):
        """删了甲、又在下面加了另一行也叫乙：原来的乙一字没动，次数还是它的，不能按位置算到新的那一行上。"""
        d = self.rows()
        self.put_rows(d, ("甲", 1), ("乙", 2))
        self.look_row(d, "L-01", "| 乙 |")
        self.put_rows(d, ("乙", 2), ("乙", 3))
        self.assertEqual(self.looks(d), {("L-01", "乙 | 2"): 1})
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-01", "乙"): 1})
        self.put_rows(d, ("乙", 4), ("乙", 5))                        # 两行都叫乙，哪一行都不是原来的样子：列出来，不猜
        self.assertEqual(self.looks(d), {})
        self.assertEqual([x[:3] for x in self.lost(d)], [("L-01", "乙", 1)])
        self.put_rows(d, ("丙", 4), ("乙", 5))                        # 后来只剩一行叫乙：还是不知道是不是它
        self.assertEqual(self.looks(d), {})
        self.assertEqual([x[:3] for x in self.lost(d)], [("L-01", "乙", 1)])

    def test_another_old_row_moved_into_its_place(self):
        """两行都叫甲，查的是前一行。改完以后它的位置上是原来的后一行整行搬上来的：不是它，列出来，不算到那一行头上。"""
        d = self.rows()
        self.put_rows(d, ("甲", 3), ("甲", 4))
        self.look_row(d, "L-01", "| 甲 | 3")
        self.assertEqual(self.looks(d), {("L-01", "甲 | 3"): 1})
        self.put_rows(d, ("甲", 4), ("丁", 5))
        self.assertEqual(self.looks(d), {})
        self.assertEqual([x[:3] for x in self.lost(d)], [("L-01", "甲 | 3", 1)])

    def test_name_of_a_deleted_row_given_to_another_row(self):
        """甲那一行删了，后来乙改叫甲：甲的次数不能算到原来的乙头上。删了又原样写回来的，还是它。"""
        d = self.rows()
        self.put_rows(d, ("甲", 1), ("乙", 2))
        self.look_row(d, "L-01", "| 甲 |")
        self.put_rows(d, ("乙", 2))
        self.assertEqual(self.looks(d), {})
        self.put_rows(d, ("甲", 1), ("乙", 2))
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1}, "原样写回来的")
        self.put_rows(d, ("乙", 2))
        self.put_rows(d, ("甲", 2))
        self.assertEqual(self.looks(d), {})
        self.assertEqual([x[:3] for x in self.lost(d)], [("L-01", "甲", 1)])
        ops.undo(d)
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1}, "撤销到删掉以前：又是它的")
        self.look_row(d, "L-02", "| 子 |")                            # 只有名字和标签两列：没有别的格子可对，也不猜
        self.edit(d, "L-02", lambda r: r.replace("| 子 | |\n", ""))
        self.edit(d, "L-02", lambda r: r.replace("| 丑 |", "| 子 |"))
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1})

    def test_name_typed_back(self):
        """名字改了、又改回来，没有别的格子可对：用撤销、或者在工具外面改回来，就又对上；在页面里手动改回来，分不清是不是原来那一行，说明里也这样说。"""
        d = self.rows()
        self.look_row(d, "L-02", "| 子 |")
        rename = lambda a, b: self.edit(d, "L-02", lambda r: r.replace(f"| {a} |", f"| {b} |"))
        there = {("L-02", "子"): 1}
        rename("子", "子子")
        self.assertEqual(self.lost(d), [("L-02", "子", 1, "表格的这一行现在没有了")])
        ops.undo(d)
        self.assertEqual((self.looks(d), self.lost(d)), (there, []), "撤销")
        rename("子", "子子")
        d.path.write_text(d.read().replace("| 子子 |", "| 子 |"), encoding="utf-8")
        ops.pending(d, "L-02", True)                                  # 「先同意再改」开着：外面的改动点了保留才算数
        self.assertEqual((self.looks(d), self.lost(d)), (there, []), "在工具外面改回来")
        rename("子", "子子")
        rename("子子", "子")
        self.assertEqual((self.looks(d), self.lost(d)), ({}, [("L-02", "子", 1, "改表格的时候，分不清是不是原来那一行，对不上了")]), "在页面里手动改回来")
        ops.undo(d)
        ops.undo(d)
        self.assertEqual((self.looks(d), self.lost(d)), (there, []))

    def test_table_with_only_a_label_column(self):
        d = self.rows(ROWS + "\n### L-03 只有标签\n\n| 标签 |\n|---|\n| |\n| 必抄 |\n")
        p = self.part("L-03", self.v(d))
        for n in (4, 5):
            self.raises("除了标签没有别的字", ops.look, d, "user", "L-03", n, p["hash"])
        self.raises("不在带「标签」一列的表格里", ops.look, d, "user", "L-03", 2, p["hash"])

    def test_rows_reordered_or_edited_keep_their_lookups(self):
        d = self.rows()
        self.look_row(d, "L-01", "| 甲 |")
        self.look_row(d, "L-01", "| 乙 |", 2)
        self.edit(d, "L-01", lambda r: r.replace("| 甲 | $a$ | |\n| 乙 | $b$ | |", "| 乙 | $b$ | |\n| 甲 | $a$ | |"))      # 两行对调
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})
        self.edit(d, "L-01", lambda r: r.replace("| 乙 | $b$", "| 乙 | $b^2$"))                                               # 名字没变，公式改了
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})
        self.edit(d, "L-01", lambda r: r.replace("| 乙 |", "| 新的一行 | $n$ | |\n| 乙 |").replace("| 甲 | $a$", "| 甲 | $a+1$"))      # 上面多了一行，同时改了甲的公式
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})
        self.edit(d, "L-01", lambda r: r.replace("| 甲 | $a+1$", "| 甲 | $c$"))                                               # 甲的公式改得和丙一样，丙还在：不算名字被接走
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})
        self.assertEqual(self.lost(d), [])
        self.assertEqual([e for e in self.lines(d) if e["t"] == "anchor"], [], "名字都没变，一条也不用记")

    def test_a_cell_every_row_shares_does_not_pass_lookups_along(self):
        """每一行的出处都写着同一本讲义：这一格说明不了是哪一行，不能凭它把一行的次数算到另一行头上。"""
        same = ROWS.replace("| 名称 | 公式 | 标签 |\n|---|---|---|", "| 名称 | 公式 | 出处 | 标签 |\n|---|---|---|---|").replace("$ | |", "$ | 讲义 | |")
        d = self.rows(same)
        self.look_row(d, "L-01", "| 甲 |")
        self.look_row(d, "L-01", "| 乙 |", 2)
        self.edit(d, "L-01", lambda r: r.replace("| 乙 | $b$", "| 新的一行 | $n$ | 讲义 | |\n| 乙 | $b^2$").replace("| 甲 | $a$", "| 甲 | $a+1$"))      # 上面多了一行，同时改了两行的公式
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2}, "名字都还在，没有哪一行的名字被接走")
        self.assertEqual(self.lost(d), [])
        ops.undo(d)
        self.edit(d, "L-01", lambda r: r.replace("| 甲 | $a$ | 讲义 | |\n", "").replace("| 乙 | $b$", "| 乙 | $b^2$").replace("| 丙 | $c$ | 讲义 | |", "| 丙 | $c$ | 讲义 | |\n| 丁 | $d$ | 讲义 | |"))
        self.assertEqual(self.looks(d), {("L-01", "乙"): 2}, "甲删了、乙挪到它的位置上还改了公式、最后添了一行：行数没变，甲的次数也不能算给乙")
        self.assertEqual(self.lost(d), [("L-01", "甲", 1, "表格的这一行现在没有了")])
        ops.undo(d)
        self.edit(d, "L-01", lambda r: r.replace("| 乙 | $b$ | 讲义 | |\n", "").replace("| 甲 | $a$", "| 乙 | $a$"))      # 删了乙，甲改叫乙：别的格子整个是原来甲的
        self.assertEqual(self.looks(d), {})
        self.assertEqual(self.lost(d), [("L-01", "乙", 2, "改表格的时候，分不清是不是原来那一行，对不上了"), ("L-01", "甲", 1, "表格的这一行现在没有了")])
        ops.undo(d)
        self.edit(d, "L-01", lambda r: r.replace("| 甲 | $a$ | 讲义", "| 丁 | $d$ | 讲义"))      # 原来的位置上名字和公式都换了，只剩大家都有的那一格：是换了一行
        self.assertEqual(self.looks(d), {("L-01", "乙"): 2})
        self.assertEqual(self.lost(d), [("L-01", "甲", 1, "表格的这一行现在没有了")])
        ops.undo(d)
        self.edit(d, "L-01", lambda r: r.replace("| 甲 | $a$ | 讲义", "| 丁 | $a$ | 课本"))      # 名字和出处换了，只有它才有的公式一字没动：是它改了名字
        self.assertEqual(self.looks(d), {("L-01", "丁"): 1, ("L-01", "乙"): 2})
        self.assertEqual(self.lost(d), [])

    def test_name_taken_over_while_another_cell_changed(self):
        """删了乙那一行，把甲改叫乙，顺手还改了它的出处：公式还是只有原来的甲才有的那个，所以认得出名字是被接走的。"""
        d = self.rows(ROWS.replace("| 名称 | 公式 | 标签 |\n|---|---|---|", "| 名称 | 公式 | 出处 | 标签 |\n|---|---|---|---|").replace("$a$ | |", "$a$ | 一 | |").replace("$b$ | |", "$b$ | 二 | |").replace("$c$ | |", "$c$ | 三 | |"))
        self.look_row(d, "L-01", "| 甲 |")
        self.look_row(d, "L-01", "| 乙 |", 2)
        self.edit(d, "L-01", lambda r: r.replace("| 乙 | $b$ | 二 | |\n", "").replace("| 甲 | $a$ | 一", "| 乙 | $a$ | 一改"))
        self.assertEqual(self.looks(d), {})
        self.assertEqual(self.lost(d), [("L-01", "乙", 2, "改表格的时候，分不清是不是原来那一行，对不上了"), ("L-01", "甲", 1, "表格的这一行现在没有了")])
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-01", "甲"): 1, ("L-01", "乙"): 2})

    def test_swapped_names_follow_the_rows(self):
        """只把两行的名字对调、公式不动：次数跟着公式那一行。"""
        d = self.rows()
        self.look_row(d, "L-01", "| 甲 |")
        self.edit(d, "L-01", lambda r: r.replace("| 甲 | $a$", "| 乙 | $a$").replace("| 乙 | $b$", "| 甲 | $b$"))
        self.assertEqual(self.looks(d), {("L-01", "乙"): 1})

    def test_repadded_table_keeps_long_row_names(self):
        """第一格分不清的行，名字是几格拼起来的。别的程序把表格重新对齐、只动了空格，记录还对得上。"""
        d = self.rows(ROWS.replace("| 乙 | $b$ | |", "| 甲 | $b$ | |"))
        ops.set_mode(d, False)
        e = self.look_row(d, "L-01", "$b$")
        self.assertEqual(e["row"], "甲 | $b$")
        self.assertEqual(self.looks(d), {("L-01", "甲 | $b$"): 1})
        d.path.write_text(d.path.read_text(encoding="utf-8").replace("| 甲 | $b$ | |", "| 甲     | $b$     |      |").replace("| 甲 | $a$ | |", "|甲|$a$| |"), encoding="utf-8")
        self.assertEqual(self.looks(d), {("L-01", "甲 | $b$"): 1})
        self.assertEqual(self.lost(d), [])
        d.append({"id": "l-old", "at": "2026-03-02T10:00:00.000Z", "by": "user", "t": "look", "unit": "L-01", "row": "甲   |  $b$"})      # 早先按原文的空格记下的名字
        self.assertEqual(self.looks(d), {("L-01", "甲 | $b$"): 2})
        self.edit(d, "L-01", lambda r: r.replace("$c$", "$c'$"))                     # 在工具里改了别处：这一行没变，不用再记什么
        self.assertEqual(self.looks(d), {("L-01", "甲 | $b$"): 2})
        self.assertEqual([e for e in self.lines(d) if e["t"] == "anchor"], [])
        self.edit(d, "L-01", lambda r: r.replace("$b$", "$b^2$"))                    # 在工具里改了名字里的那一格：位置和第一格都没动，还是这一行
        self.assertEqual(self.looks(d), {("L-01", "甲 | $b^2$"): 2})
        self.assertEqual(self.lost(d), [])
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-01", "甲 | $b$"): 2})

    def test_label_row_takes_the_name_lookups_prints(self):
        """mdnote lookups 里写的那一行的名字，可以直接用在 mdnote label --row 里：一模一样的只有一行，就是它。"""
        d = self.rows(ROWS.replace("| 乙 | $b$ | |", "| 甲 | $b$ | |").replace("| 丙 | $c$ | |", "| 丙丁 | $c$ | |\n| 丙 | $d$ | |").replace("| 甲 | $a$ | |", "| 甲   |  $a$ | |"))
        self.assertEqual(self.look_row(d, "L-01", "$a$")["row"], "甲 | $a$")
        e = ops.suggest_label(d, "claude", "L-01", "必抄", "查过", "甲 | $a$")          # 原文里格子之间的空格不一样，也认
        self.assertEqual(e["old"], "| 甲   |  $a$ | |")
        e = ops.suggest_label(d, "claude", "L-01", "可删", "没查过", "丙")              # 「丙」也是「丙丁」里的字，但名字正好是「丙」的只有一行
        self.assertEqual(e["old"], "| 丙 | $d$ | |")
        self.raises("对应到 2 行", ops.suggest_label, d, "claude", "L-01", "可删", "x", "甲")
        self.raises("对应到 0 行", ops.suggest_label, d, "claude", "L-01", "可删", "x", "没有这一行")

    # ---- 跟着条目走；条目不在了

    def test_item_title_renamed_keeps_its_lookups(self):
        a = ops.look(self.d, "user", "L-02")
        line, base = self.row("L-01", "否定 ∀")
        ops.look(self.d, "user", "L-01", line, base)
        p = self.part("L-02")
        ops.save(self.d, "L-02", p["hash"], p["raw"].replace("把 ¬ 往里推", "否定往里推").rstrip("\n"))
        self.assertEqual(self.looks(), {("L-02", None): 1, ("L-01", "否定 ∀"): 1})
        self.assertEqual(self.table()["lost"], [])
        self.assertEqual([(e["to"], e["unit"], e["title"]) for e in self.lines() if e["t"] == "anchor"], [(a["id"], "L-02", "否定往里推")], "在工具里改的标题：记下新标题，这一条还是它")
        with self.at("2026-03-09T10:00:00.000Z"):
            self.assertEqual(ops.look(self.d, "user", "L-02")["title"], "否定往里推")
        ops.undo(self.d)                                              # 撤销改标题：改之前记的、改之后记的，都还算在这一条上
        self.assertEqual(self.looks(), {("L-02", None): 2, ("L-01", "否定 ∀"): 1})
        self.assertEqual(self.table()["lost"], [])
        p = self.part("L-01")                                         # 条目的标题在工具里改了，它的表格里那一行的记录也跟着
        ops.save(self.d, "L-01", p["hash"], p["raw"].replace("L-01 公式表", "L-01 否定的公式").rstrip("\n"))
        self.assertEqual(self.looks(), {("L-02", None): 2, ("L-01", "否定 ∀"): 1})

    def test_title_changed_outside_is_reported_not_counted(self):
        """编号还在、标题在工具外面换了：工具分不清是改了几个字还是换了一条，所以不算在它头上，单独列出来；标题改回来又对上。"""
        ops.look(self.d, "user", "L-03")
        line, base = self.row("L-01", "否定 ∀")
        ops.look(self.d, "user", "L-01", line, base)
        ops.set_mode(self.d, False)
        self.p.write_text(SHEET.replace("### L-03 另一条", "### L-03 别的一条").replace("### L-01 公式表", "### L-01 换了的表"), encoding="utf-8")
        v = self.v()
        self.assertEqual((v["looks"], v["looks_lost"]), ([], {"L-03": 1, "L-01": 1}))
        self.assertEqual([(x["unit"], x["title"], x["row"], x["count"], x["why"]) for x in self.table()["lost"]],
                         [("L-01", "公式表", "否定 ∀", 1, "编号还在，标题换了，现在是「换了的表」"), ("L-03", "另一条", None, 1, "编号还在，标题换了，现在是「别的一条」")])
        rc, out = self.cli("lookups", str(self.p))
        self.assertIn("L-03 另一条（编号还在，标题换了，现在是「别的一条」）  查过 1 次", out)
        self.assertIn("L-01 公式表「否定 ∀」这一行（编号还在，标题换了，现在是「换了的表」）  查过 1 次", out)
        self.assertNotIn("L-03 别的一条", out)
        self.p.write_text(SHEET.replace("### L-03 另一条", "###   L-03   另一条  "), encoding="utf-8")      # 只是空格不一样，不算换了标题
        self.assertEqual(self.looks(), {("L-03", None): 1, ("L-01", "否定 ∀"): 1})
        self.assertEqual(self.v()["looks_lost"], {})

    def numbers_reused(self, strict):
        """工具外面：L-03 改成 L-04，前面插进一条新的 L-02，原来的 L-02 改成 L-03。编号都还在，下面已经不是原来那一条。"""
        ops.set_mode(self.d, strict)
        for t in ("2026-03-01T10:00:00.000Z", "2026-03-02T10:00:00.000Z"):
            with self.at(t):
                ops.look(self.d, "user", "L-02")
        with self.at("2026-03-03T10:00:00.000Z"):
            ops.look(self.d, "user", "L-03")
        self.p.write_text(SHEET.replace("### L-03 另一条", "### L-04 另一条").replace("### L-02 把 ¬ 往里推", "### L-02 新插进来的一条\n标签：待定\n\n新的内容。\n\n### L-03 把 ¬ 往里推"), encoding="utf-8")
        for x in self.v()["pending"]:                                 # 开着「先同意再改」时，用户把这些改动都留下
            ops.pending(self.d, x["key"], True)
        v = self.v()
        self.assertEqual([p["title"] for p in v["parts"] if p["key"] in ("L-02", "L-03", "L-04")], ["L-02 新插进来的一条", "L-03 把 ¬ 往里推", "L-04 另一条"])
        self.assertEqual(v["pending"], [])
        self.assertEqual(v["looks"], [], "原来两条的次数，不能算到现在用着这两个编号的条目头上")
        self.assertEqual(v["looks_lost"], {"L-02": 2, "L-03": 1})
        self.assertEqual([(x["unit"], x["title"], x["count"], x["days"], x["why"]) for x in self.table()["lost"]],
                         [("L-02", "把 ¬ 往里推", 2, 2, "编号还在，标题换了，现在是「新插进来的一条」"), ("L-03", "另一条", 1, 1, "编号还在，标题换了，现在是「把 ¬ 往里推」")])
        self.assertEqual(self.table()["items"], [])
        rc, out = self.cli("lookups", str(self.p))
        self.assertIn("原处已经不在的", out)
        self.assertNotIn("L-02 新插进来的一条", out)
        rc, out = self.cli("show", str(self.p), "L-02")
        self.assertIn("以前记在这一段、原处已经不在的", out)
        self.assertIn("L-02 把 ¬ 往里推（编号还在，标题换了，现在是「新插进来的一条」）  查过 2 次", out)
        self.assertEqual(sum(e["t"] == "look" for e in self.lines()), 3, "记录一条不丢")
        with self.at("2026-03-09T10:00:00.000Z"):                     # 在新的 L-02 上再记：只算它自己的
            ops.look(self.d, "user", "L-02")
        self.assertEqual(self.looks(), {("L-02", None): 1})

    def test_number_reused_outside_is_not_counted_for_another_item(self):
        self.numbers_reused(False)

    def test_number_reused_outside_with_approval_on(self):
        self.numbers_reused(True)

    def test_records_without_a_title_go_by_number(self):
        """没有记标题的记录（写这个功能时试用过的那几天留下的）：照旧只按编号认。"""
        self.d.append({"id": "l-old", "at": "2026-03-01T10:00:00.000Z", "by": "user", "t": "look", "unit": "L-03"})
        self.assertEqual(self.looks(), {("L-03", None): 1})
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("另一条", "又一条").rstrip("\n"))
        self.assertEqual(self.looks(), {("L-03", None): 1})
        self.assertEqual([e for e in self.lines() if e["t"] == "anchor"], [])

    def test_show_lists_what_left_this_section(self):
        line, base = self.row("L-01", "否定 ⇒")
        ops.look(self.d, "user", "L-01", line, base)
        ops.look(self.d, "user", "L-03")
        p = self.part("L-01")
        ops.save(self.d, "L-01", p["hash"], "\n".join(l for l in p["raw"].split("\n") if "否定 ⇒" not in l).rstrip("\n"))
        rc, out = self.cli("show", str(self.p), "L-01")
        self.assertIn("---- 查过的记录", out)
        self.assertIn("以前记在这一段、原处已经不在的", out)
        self.assertIn("L-01 公式表「否定 ⇒」这一行（表格的这一行现在没有了）  查过 1 次", out)
        self.assertNotIn("以前记在这一段", self.cli("show", str(self.p), "L-03")[1])
        self.assertEqual(self.v()["looks_lost"], {"L-01": 1})

    def test_follows_when_the_key_is_renumbered(self):
        p = self.dir / "重号.md"
        p.write_text(TWINS, encoding="utf-8")
        d = Doc(p)
        self.v(d)
        with self.at("2026-03-01T10:00:00.000Z"):
            a, b = ops.look(d, "user", "L-02"), ops.look(d, "user", "L-02~2")
        self.assertEqual(self.looks(d), {("L-02", None): 1, ("L-02~2", None): 1})
        ops.delete(d, "L-02")                                         # 删了第一条，第二条的名字从 L-02~2 变成 L-02
        self.assertEqual(self.looks(d), {("L-02", None): 1})
        t = self.table(d=d)
        self.assertEqual([(x["unit"], x["count"]) for x in t["lost"]], [("L-02  （已删除）", 1)], "删掉的那条的记录不能算到接了它名字的那条头上")
        to = {e["to"]: e["unit"] for e in self.lines(d) if e["t"] == "anchor"}
        self.assertEqual((to[a["id"]], to[b["id"]]), ("L-02  （已删除）", "L-02"))
        ops.undo(d)
        self.assertEqual(self.looks(d), {("L-02", None): 1, ("L-02~2", None): 1})
        self.assertEqual(self.table(d=d)["lost"], [])

    def test_item_gone_is_kept_reported_and_comes_back(self):
        with self.at("2026-03-01T10:00:00.000Z"):
            ops.look(self.d, "user", "L-03")
        with self.at("2026-03-03T10:00:00.000Z"):
            ops.look(self.d, "user", "L-03")
        ops.delete(self.d, "L-03")
        self.assertEqual(self.v()["looks"], [])
        t = self.table()
        self.assertEqual(t["items"], [])
        self.assertEqual([(x["unit"], x["title"], x["row"], x["count"], x["days"], x["last"], x["why"]) for x in t["lost"]],
                         [("L-03", "另一条", None, 2, 2, ops.day("2026-03-03T10:00:00.000Z"), "这一段现在不在文件里了")])
        rc, out = self.cli("lookups", str(self.p))
        self.assertEqual(rc, 0)
        self.assertIn("原处已经不在的", out)
        self.assertIn("L-03 另一条（这一段现在不在文件里了）  查过 2 次", out)
        self.assertEqual(sum(e["t"] == "look" for e in self.lines()), 2, "记录一条不丢")
        ops.undo(self.d)
        self.assertEqual(self.looks(), {("L-03", None): 2})
        self.assertNotIn("原处已经不在的", self.cli("lookups", str(self.p))[1])

    def test_renumbered_outside_is_reported_not_guessed(self):
        ops.look(self.d, "user", "L-03")
        ops.set_mode(self.d, False)
        self.p.write_text(self.text().replace("### L-03 另一条", "### L-07 另一条"), encoding="utf-8")
        self.assertEqual(self.v()["looks"], [])
        self.assertEqual([(x["unit"], x["count"]) for x in self.table()["lost"]], [("L-03", 1)])

    def test_odd_lines_in_the_file_do_no_harm(self):
        self.d.append({"id": "l-1", "at": "2026-03-01T10:00:00.000Z", "by": "user", "t": "look"},                      # 没写是哪一条
                      {"id": "l-2", "at": "x", "by": "user", "t": "look", "unit": "L-02", "row": 5},                    # 时间和行名都不像样
                      {"id": "l-3", "at": "2026-03-01T10:00:00.000Z", "by": "user", "t": "lookoff", "to": "c-nope"},
                      {"id": "t-1", "at": "2026-03-01T10:00:00.000Z", "by": "user", "t": "tag", "to": "c-nope", "tag": "找不到", "on": True})
        v = self.v()
        self.assertEqual([(g["unit"], g["row"], g["n"]) for g in v["looks"]], [("L-02", None, 1)])
        self.assertEqual(v["problems"], [])
        self.assertEqual(ops.look(self.d, "user", "L-02")["t"], "look")

    # ---- 快捷标签

    def test_a_comment_may_be_tags_alone(self):
        self.raises("批注是空的", ops.comment, self.d, "user", "L-02", "  ")
        self.raises("批注是空的", ops.comment, self.d, "user", "L-02", "", tags=[])
        self.raises("快捷标签只有", ops.comment, self.d, "user", "L-02", "x", tags=["掌握"])
        self.raises("快捷标签只有", ops.comment, self.d, "user", "L-02", "x", tags="找不到")
        e = ops.comment(self.d, "user", "L-02", "", tags=["缺一步", "找不到", "找不到"])
        self.assertEqual((e["text"], e["tags"]), ("", ["找不到", "缺一步"]))
        c = self.v()["comments"][0]
        self.assertEqual((c["tags"], c["status"], c["text"]), (["找不到", "缺一步"], "note", ""))
        plain = ops.comment(self.d, "user", "L-02", "只有字")
        self.assertNotIn("tags", plain)
        self.assertEqual(self.v()["comments"][1]["tags"], [])
        s = self.part("L-02")["raw"].find("每个量词")
        self.raises("不带文字", ops.comment, self.d, "user", "L-02", "", s, s + 4, self.part("L-02")["hash"], mark=True, tags=["找不到"])
        self.assertEqual([t["name"] for t in self.v()["tags"]], ["找不到", "看不懂", "缺一步"])
        self.assertTrue(all(t["tip"] for t in self.v()["tags"]))

    def test_tags_added_and_removed_later(self):
        c = ops.comment(self.d, "user", "L-02", "这里卡住了")["id"]
        tags = lambda i=0: self.v()["comments"][i]["tags"]
        self.assertEqual(ops.tag(self.d, "user", c, "缺一步")["t"], "tag")
        ops.tag(self.d, "user", c, "找不到", True)
        self.assertEqual(tags(), ["找不到", "缺一步"])
        n = len(self.lines())
        self.assertIsNone(ops.tag(self.d, "user", c, "找不到", True), "已经有了，不再写一行")
        self.assertIsNone(ops.tag(self.d, "user", c, "看不懂", False))
        self.assertEqual(len(self.lines()), n)
        ops.tag(self.d, "user", c, "找不到", False)
        self.assertEqual(tags(), ["缺一步"])
        ops.tag(self.d, "user", c, "缺一步", False)                   # 有字的批注可以一个标签都不留
        self.assertEqual(tags(), [])
        self.raises("快捷标签只有", ops.tag, self.d, "user", c, "学会了")
        self.raises("没有", ops.tag, self.d, "user", "c-nope", "找不到")
        only = ops.comment(self.d, "user", "L-03", "", tags=["看不懂"])["id"]
        self.raises("去掉就空了", ops.tag, self.d, "user", only, "看不懂", False)
        ops.tag(self.d, "user", only, "找不到")
        ops.tag(self.d, "user", only, "看不懂", False)
        self.assertEqual(tags(1), ["找不到"])
        s = self.part("L-02")["raw"].find("每个量词")
        m = ops.comment(self.d, "user", "L-02", "", s, s + 4, self.part("L-02")["hash"], mark=True)["id"]
        self.raises("不是批注", ops.tag, self.d, "user", m, "找不到")

    def test_same_comment_sent_twice_keeps_text_and_adds_tags(self):
        cid = "c-20260301-100000-abcdef"
        ops.comment(self.d, "user", "L-02", "原来的字", cid=cid, tags=["找不到"])
        ops.comment(self.d, "user", "L-02", "", cid=cid, tags=["找不到", "缺一步"])      # 另一个窗口里只点了标签
        c = self.v()["comments"]
        self.assertEqual((len(c), c[0]["text"], c[0]["tags"]), (1, "原来的字", ["找不到", "缺一步"]))

    # ---- 命令行里的那张表

    def table_case(self):
        with self.at("2026-03-01T10:00:00.000Z"):
            ops.look(self.d, "user", "L-02")
            line, base = self.row("L-01", "否定 ∃")
            ops.look(self.d, "user", "L-01", line, base)
            raw = self.part("L-01")["raw"]
            s = raw.find("\\exists")
            ops.comment(self.d, "user", "L-01", "", s, s + 7, base, tags=["看不懂"])          # 选中的字在「否定 ∃」那一行里
            ops.comment(self.d, "user", "L-01", "整条", tags=["找不到"])
            ops.comment(self.d, "user", "L-02e1", "例题这里", tags=["缺一步"])
        with self.at("2026-03-01T15:00:00.000Z"):
            ops.look(self.d, "user", "L-02")
        with self.at("2026-03-05T10:00:00.000Z"):
            ops.look(self.d, "user", "L-02")
            gone = ops.comment(self.d, "user", "L-02", "x", tags=["缺一步"])["id"]
            ops.comment(self.d, "user", "L-02", "y", tags=["缺一步", "看不懂"])
        ops.simple(self.d, "user", "del", gone)                       # 删掉的批注不算
        zero = {t: 0 for t in ops.TAGS}
        d1, d5 = ops.day("2026-03-01T10:00:00.000Z"), ops.day("2026-03-05T10:00:00.000Z")
        n = len({ops.day(t) for t in ("2026-03-01T10:00:00.000Z", "2026-03-01T15:00:00.000Z", "2026-03-05T10:00:00.000Z")})      # 「几天」按这台电脑的时区算：有的时区里前两次不在同一天
        self.assertEqual(self.table()["items"], [
            {"unit": "L-01", "title": "公式表", "row": None, "count": 0, "days": 0, "last": None, "tags": {**zero, "找不到": 1}},
            {"unit": "L-01", "title": "公式表", "row": "否定 ∃", "count": 1, "days": 1, "last": d1, "tags": {**zero, "看不懂": 1}},
            {"unit": "L-02", "title": "把 ¬ 往里推", "row": None, "count": 3, "days": n, "last": d5, "tags": {**zero, "看不懂": 1, "缺一步": 1}},
            {"unit": "L-02e1", "title": "不是所有学生都交了作业", "row": None, "count": 0, "days": 0, "last": None, "tags": {**zero, "缺一步": 1}}])
        self.assertEqual(self.table(d5)["items"], [{"unit": "L-02", "title": "把 ¬ 往里推", "row": None, "count": 1, "days": 1, "last": d5, "tags": {**zero, "看不懂": 1, "缺一步": 1}}])
        rc, out = self.cli("lookups", str(self.p))
        self.assertEqual(rc, 0)
        self.assertIn(f"L-02 把 ¬ 往里推  查过 3 次，分在 {n} 天，最近一次 {d5}  批注上的快捷标签：看不懂 1、缺一步 1", out)
        self.assertIn(f"L-01 公式表「否定 ∃」这一行  查过 1 次，分在 1 天，最近一次 {d1}  批注上的快捷标签：看不懂 1", out)
        self.assertIn("L-02e1 不是所有学生都交了作业  没有查过的记录  批注上的快捷标签：缺一步 1", out)
        self.assertNotIn("L-03", out)
        for word in ("掌握", "学会", "熟练", "得分", "分数", "连续"):
            self.assertNotIn(word, out, "只说这份小抄被查过几次，不说人")
        rc, out = self.cli("lookups", str(self.p), "--since", d5, "--json")
        j = json.loads(out)
        self.assertEqual((rc, j["since"], j["tags"], [x["unit"] for x in j["items"]], j["lost"]), (0, d5, list(ops.TAGS), ["L-02"], []))
        self.assertEqual(sorted(j), ["file", "items", "lost", "since", "tags"], "给AI的说明里写的就是这几项")
        self.assertEqual(sorted(j["items"][0]), ["count", "days", "last", "row", "tags", "title", "unit"])
        self.assertEqual((j["items"][0]["count"], j["items"][0]["days"], j["items"][0]["last"], j["items"][0]["title"]), (1, 1, d5, "把 ¬ 往里推"))
        return n

    def test_table_counts_days_and_tags(self):
        self.table_case()
        rc, out = self.cli("lookups", str(self.p), "--since", "上周")
        self.assertEqual(rc, 1)
        self.assertIn("--since 后面写日期", out)
        rc, out = self.cli("lookups", str(self.p), "--since", "2099-01-01")
        self.assertIn("还没有查过的记录", out)

    def test_table_east_of_the_date_line(self):
        self.clock("EAST-13")                                         # 比世界时早 13 个小时：世界时 10 点和 15 点在当地是两天
        self.assertEqual(self.table_case(), 3)

    def test_table_far_west(self):
        self.clock("WEST11")                                          # 比世界时晚 11 个小时：世界时 10 点在当地还是前一天
        self.assertEqual(self.table_case(), 3)

    def test_table_on_world_time(self):
        self.clock("UTC")
        self.assertEqual(self.table_case(), 2)

    def test_show_and_todo_say_the_same(self):
        with self.at("2026-03-01T10:00:00.000Z"):
            ops.look(self.d, "user", "L-02")
            ops.look(self.d, "user", "L-03")
            ops.comment(self.d, "user", "L-02", "", tags=["找不到", "缺一步"])
            ops.comment(self.d, "user", "L-02e1", "这一步怎么来的", ask=True, tags=["缺一步"])
        rc, out = self.cli("show", str(self.p), "L-02")
        self.assertEqual(rc, 0)
        self.assertIn("---- 查过的记录", out)
        self.assertIn("L-02 把 ¬ 往里推  查过 1 次，分在 1 天", out)
        self.assertIn("批注上的快捷标签：找不到 1、缺一步 1", out)
        self.assertIn("L-02e1 不是所有学生都交了作业  没有查过的记录  批注上的快捷标签：缺一步 1", out)
        self.assertIn("用户点的快捷标签：找不到、缺一步", out)
        self.assertNotIn("L-03 另一条  查过", out, "只说这一段的")
        self.assertNotIn("用户：\n│ \n", out, "只点了标签的批注不打印一句空话")
        self.assertNotIn("查过的记录", self.cli("show", str(self.p), "L-01")[1])
        rc, out = self.cli("todo", str(self.p))
        self.assertIn("用户点的快捷标签：缺一步", out)
        self.assertIn("：[找不到][缺一步]", out)

    def test_view_days_follow_the_local_clock(self):
        self.assertRegex(ops.day("2026-03-01T10:00:00.000Z"), r"^2026-03-01$|^2026-02-28$|^2026-03-02$")
        self.assertEqual(ops.day("不是时间"), "不是时间")
        import time
        with mock.patch.dict(os.environ, {"TZ": "Pacific/Kiritimati"}):      # 比世界时早 14 小时：世界时中午记的，当地已经是第二天
            time.tzset()
            self.addCleanup(time.tzset)
            self.assertEqual(ops.day("2026-03-01T12:00:00.000Z"), "2026-03-02")
        time.tzset()

if __name__ == "__main__":
    unittest.main()
