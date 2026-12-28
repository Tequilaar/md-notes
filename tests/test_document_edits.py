"""编辑与审批。核对并发改动、撤销和位置恢复。"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote_core as core
import mdnote_ops as ops
from mdnote_core import Doc, NoteError, split
from tests.actions import approve_all
from tests.core_fixture import Base, SHEET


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
        ops.open_document(d)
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
        approve_all(self.d)
        v = self.v()
        self.assertEqual(self.text().count("## P · Probability\n\n### P-01 贝叶斯\n标签：待定\n"), 1)
        self.assertEqual((v["parts"][-1]["id"], v["pending"], v["refused"]), ("P-02", [], []))

    def test_quote_not_doubled(self):
        s = ops.suggest(self.d, "codex", "L-02e1/解答", "先翻量词，再拆蕴含。", "先翻量词。\n> 再拆蕴含。\n最后检查。", "x")["id"]
        ops.decide(self.d, s, True)
        self.assertIn("> 先翻量词。\n> 再拆蕴含。\n> 最后检查。\n", self.text())

    def test_solution_line_with_spaces(self):
        ops.add(self.d, "codex", "example", "L-02", "例", "题目\n --- 解答 ---  \n答案")
        approve_all(self.d)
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
        approve_all(self.d)
        v = self.v()
        self.assertEqual((v["undo"], v["undo_id"]), ("加条目", v["undo_id"]))       # AI 加了东西，照样能撤销
        ops.undo(self.d, a)
        self.assertEqual(self.part("L-01")["raw"], one)
        self.assertNotIn("L-03 ", self.text())
        self.assertIn("AI 加的", self.text())
        self.raises("已经撤销过", ops.undo, self.d, a)
        ops.undo(self.d, b)
        self.assertIn("### L-03 ", self.text())
        self.assertIn("AI 加的", self.text())
        self.assertEqual(self.v()["pending"], [])
        ops.undo(self.d)
        self.assertNotIn("AI 加的", self.text())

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
        self.assertEqual(self.d.accepted(), acc)
        ops.accept_external(self.d, dict(keys=["L-09"], stamp=self.v()["stamp"]))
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
        ops.open_document(d)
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
        ops.delete(d, "L-02"); undo = ops.view(d)["undo_id"]
        ops.add(d, "claude", "item", "S", "搜索条目", "内容", module="S · Search"); approve_all(d)
        ops.undo(d, undo)
        self.assertEqual(self.up(d, "L-02"), ["L · Logic", "T"])
        self.assertEqual(self.up(d, "S-01"), ["S · Search", "T"])
        d = self.mk(self.TWO)
        last = "D11-01"
        ops.delete(d, last); undo = ops.view(d)["undo_id"]
        ops.add(d, "claude", "item", "D12", "新的", "内容", module="D12 · 新题型", to="知识点"); approve_all(d)
        ops.undo(d, undo)
        self.assertEqual(self.up(d, last)[:2], ["知识点", "D11 · 型11"])
        self.assertEqual(self.up(d, "D12-01")[:2], ["知识点", "D12 · 新题型"])

    def test_empty_category(self):                             # 两个题型末尾都是空的「知识点」
        d = self.mk(self.F + "# T\n\n## D · 逻辑\n\n### D3 · 甲\n\n#### 知识点\n\n### D4 · 乙\n\n说明\n\n#### 知识点\n" + self.TAIL)
        ops.delete(d, "T/D · 逻辑/D4 · 乙"); undo = ops.view(d)["undo_id"]
        ops.add(d, "claude", "item", "D3", "AI 放进 D3", "内容", to="知识点"); approve_all(d)
        ops.undo(d, undo)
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
        ops.add(d, "claude", "item", "L", "AI 的", "AI 内容")
        approve_all(d)
        ops.add(d, "user", "item", "L", "我的", "我的内容"); ops.view(d)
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
        ops.open_document(d)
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
        ops.add(d, "claude", "item", "L", "新的", "内容"); approve_all(d)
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
            ops.delete(d, k); undo = ops.view(d)["undo_id"]
            n = r.randrange(3)
            if n == 0: ops.add(d, "claude", "item", r.choice(["D5", "D8", "D11"]), "AI", "内容", to=r.choice(["知识点", "易错"]))
            elif n == 1: ops.add(d, "claude", "item", "D12", "AI", "内容", module="D12 · 新", to="知识点")
            approve_all(d)
            if undo is None:
                continue
            ops.undo(d, undo)
            self.assertEqual(self.up(d, k), own)
            if n == 2: self.assertEqual(d.read(), before)


if __name__ == "__main__":
    unittest.main()
