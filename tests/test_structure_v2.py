"""复习稿只读结构。所有落盘行为限隔离副本。"""
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import mdnote
import mdnote_core as core
import mdnote_ops as ops
import mdnote_practice as practice

FIX = Path(__file__).parent / "fixtures" / "round2"


def fixture(name):
    return (FIX / (name + ".md")).read_text(encoding="utf-8")


def parse(text, parts=None):
    from mdnote_structure import parse as read
    return read(text, core.split(text) if parts is None else parts)


def errors(r):
    return [(e["line"], e["code"]) for e in r["diagnostics"] if e["severity"] == "error"]


def take(text, span):
    return text[slice(*span)]


def catalog(text):
    return practice.catalog(dict(parts=core.split(text), events=[], fresh=[]))


class Structure(unittest.TestCase):
    def good(self, text):
        r = parse(text)
        self.assertTrue(r["valid"], r["diagnostics"])
        self.assertEqual(errors(r), [])
        return r

    def test_examples(self):
        for name, counts in [("bare", (1, 1, 0, 0, 0)), ("minimal", (1, 1, 1, 1, 0)),
                             ("complete", (2, 3, 6, 1, 2)), ("repeated", (1, 1, 0, 0, 0))]:
            with self.subTest(name=name):
                r = self.good(fixture(name))
                self.assertEqual(r["schema"], "v2")
                self.assertEqual(tuple(len(r[k]) for k in ("blocks", "points", "questions",
                                                           "methods", "appendices")), counts)
        self.assertEqual(self.good(fixture("legacy"))["schema"], "v1")
        self.assertEqual(self.good(fixture("plain"))["schema"], "plain")

    def test_complete_references_and_ranges(self):
        t = fixture("complete").replace("灯带手册", "灯带🛠手册")
        r = self.good(t)
        self.assertEqual([x["id"] for x in r["blocks"]], ["A1", "B1"])
        self.assertEqual(r["blocks"][0]["point_ids"], ["A1-01", "A1-02"])
        self.assertEqual([q["kind"] for q in r["questions"]], ["single"]*4 + ["synthesis"]*2)
        q = r["by_id"]["Q-e2"]
        self.assertEqual((q["primary_point"], q["related_points"]), ("A1-02", ["B1-01"]))
        self.assertIsNone(q["answer_key"])
        self.assertIsNone(q["attempt_key"])
        self.assertTrue(q["mask_candidate"])
        self.assertEqual(take(t, q["prompt_range"]), t.splitlines()[84])
        self.assertEqual(take(t, q["meta_range"]), "- 主知识点：A1-02\n- 关联：B1-01")
        a = r["by_id"]["Q-e1"]
        self.assertEqual(a["method_refs"], ["A1-m1"])
        self.assertEqual(a["source_meta"], {"id": "demo-7", "version": "1"})
        self.assertEqual(a["answer_key"], "Q-e1/解答")
        self.assertNotIn("主知识点", take(t, a["prompt_range"]))
        self.assertNotIn("解答", take(t, a["prompt_range"]))
        self.assertTrue(take(t, a["meta_range"]).startswith("- 主知识点"))
        self.assertEqual(len(r["ref_by"]["A1-m1"]), 4)
        self.assertEqual(len(r["ref_by"]["APP-a1"]), 1)
        self.assertEqual([x["line"] for x in r["refs"]], sorted(x["line"] for x in r["refs"]))
        for edge in r["refs"]:
            self.assertIn(edge["to_id"], take(t, edge["range"]))
        for p, obj in zip((p for p in core.split(t) if p["level"]), r["objects"]):
            self.assertEqual(take(t, obj["range"]), p["raw"])
            self.assertTrue(take(t, obj["subtree_range"]).startswith(p["raw"]))
            self.assertEqual(r["by_key"][p["key"]], obj)
            self.assertEqual(obj["hash"], p["hash"])
            self.assertEqual(obj["line"], p["line"])
        self.assertEqual(len(r["objects"]), sum(bool(p["level"]) for p in core.split(t)))

    def test_boundaries(self):
        r = self.good(fixture("boundaries"))
        self.assertEqual([x["id"] for x in r["points"]], ["A1-01", "A1-02"])
        self.assertEqual(r["questions"][0]["primary_point"], "A1-02")
        self.assertEqual(r["points"][1]["block_id"], "A2")
        self.assertIn(("MOVED", "info"), [(e["code"], e["severity"]) for e in r["diagnostics"]])
        self.assertEqual(r["refs"], [])

    def test_damaged_and_local_isolation(self):
        r = parse(fixture("damaged"))
        self.assertFalse(r["valid"])
        by_line = dict(errors(r))
        for n, code in [(15, "TABLE_MATH"), (17, "DANGLING"), (23, "CYCLE"), (29, "CYCLE"),
                        (31, "DUPLICATE"), (35, "EMPTY"), (45, "EMPTY"),
                        (53, "TARGET"), (54, "DANGLING")]:
            self.assertEqual(by_line.get(n), code, errors(r))
        self.assertEqual(len(errors(r)), len(set(errors(r))))
        self.assertEqual([s["line"] for s in r["duplicates"]["A1-01"]], [11, 31])
        self.assertNotIn("A1-01", r["by_id"])
        self.assertTrue(r["by_id"]["A1-03"]["valid"])
        self.assertFalse(any(q["mask_candidate"] for q in r["questions"]))

    def test_conflicts(self):
        r = parse(fixture("conflicting"))
        self.assertNotIn("A1-m1", r["by_id"])
        self.assertEqual(len(r["duplicates"]["A1-m1"]), 2)
        self.assertNotIn("A1-m1", r["ref_by"])
        self.assertTrue(any(c == "DUPLICATE" for _, c in errors(r)))
        self.assertGreaterEqual(sum(c == "RELATION" for _, c in errors(r)), 2)
        self.assertFalse(any(q["mask_candidate"] for q in r["questions"]))

    def test_personal_attempts(self):
        t = fixture("complete")
        for key, before, level in [("A1-01e1", "###### 解答", 6), ("Q-e1", "\n#### 解答", 4),
                                   ("Q-e2", "## 附录", 4), ("A1-01e2", "##### A1-m1", 6)]:
            with self.subTest(key=key):
                original = self.good(t)["by_id"][key]
                mine = "\n" + "#" * level + " 我的做法\n\n![笔迹](images/test.png)\n\n"
                revised = t.replace(before, mine + before, 1)
                q = self.good(revised)["by_id"][key]
                self.assertEqual(q["attempt_key"], key + "/我的做法")
                self.assertEqual(q["answer_key"], original["answer_key"])
                self.assertEqual(take(revised, q["prompt_range"]), take(t, original["prompt_range"]))
                self.assertTrue(q["mask_candidate"])

    def test_bad_relations_always_block_mask(self):
        tail = "- 主知识点：A1-02\n- 关联：B1-01"
        for new in ["- ordinary\n" + tail, tail.replace("点：", "点:"), tail[2:],
                    "- 关联：B1-01\n- 主知识点：A1-02", "- 主知识点：", " " + tail,
                    tail + "\n- 方法：", tail + "\n- 方法：[步骤](#A1-m1)",
                    tail + "\n- 关联：B1-01", tail + "\ninterrupted", tail.replace("A1-02", "A1-02,A1-01"),
                    tail.replace("B1-01", "B1-01, B1-01"), tail.replace("A1-02", "A1-02,")]:
            with self.subTest(new=new):
                r = parse(fixture("complete").replace(tail, new))
                self.assertTrue(any(c == "RELATION" for _, c in errors(r)), errors(r))
                self.assertFalse(r["by_id"]["Q-e2"]["mask_candidate"])
                self.assertTrue(r["by_id"]["Q-e1"]["mask_candidate"])
        t = fixture("minimal").replace("Start at", "- 主知识点: A1-01\n\nStart at")
        self.assertFalse(parse(t)["questions"][0]["mask_candidate"])

    def test_no_trusting_code_or_fake_refs(self):
        text = fixture("bare") + """
`- 主知识点: BAD` 和 ``[x](#NONE)``
$[x](#NONE)$ 与 ![图](#NONE) 和 \\[转义](#NONE)
~~~
- 方法：MISSING
#### X9-12 测试
~~~
"""
        self.assertEqual(self.good(text)["refs"], [])
        self.assertEqual(len(self.good(text)["points"]), 1)

    def test_format_fail_closed(self):
        for t in ["---\nformat: cheatsheet-v9\n---\n", "---\nformat: cheatsheet-v2\n--\n# 错误",
                  "---\nformat: cheatsheet-v2\nformat: cheatsheet-v2\n---\n", "--\nformat: cheatsheet-v2\n---",
                  "---\nformat: cheatsheet-v2abc\n---", "---\n format: cheatsheet-v2\n---",
                  "---\nformat: cheatsheet-v1\nformat: cheatsheet-v2\n---",
                  (FIX / "bom-crlf.md").read_bytes().decode("utf-8")]:
            with self.subTest(t=t[:65]):
                r = parse(t)
                self.assertEqual((r["schema"], r["valid"]), ("plain", False))
                self.assertIn("FORMAT", [e["code"] for e in r["diagnostics"]])
        self.assertEqual(self.good("# 测试\n\n```\nformat: cheatsheet-v2\n```")["schema"], "plain")

    def test_snapshot(self):
        t = fixture("minimal")
        ps = core.split(t)
        for k, v in [("start", -1), ("line", 1), ("key", "oops"), ("title", "fake"),
                     ("hash", ""), ("level", 4), ("raw", None)]:
            with self.subTest(k=k):
                bad = copy.deepcopy(ps)
                bad[2][k] = v
                self.assertEqual(errors(parse(t, bad))[0][1], "SNAPSHOT")
        for data in [ps[:-1], list(reversed(ps)), [], [{}]]:
            r = parse(t, data)
            self.assertFalse(r["valid"])
            self.assertEqual(errors(r)[0][1], "SNAPSHOT")

    def test_no_mutation(self):
        text = fixture("complete")
        parts = core.split(text)
        copy_before = copy.deepcopy(parts)
        with patch.object(core.Doc, "read", side_effect=AssertionError):
            a = parse(text, parts)
            self.assertEqual(json.dumps(a), json.dumps(parse(text, parts)))
        self.assertEqual(parts, copy_before)
        a["questions"][0]["title"] = "外部修改"
        self.assertEqual(parts, copy_before)

    def test_cycles_and_normal_links(self):
        def methods(values):
            return fixture("bare") + "".join(
                f"\n##### A1-m{i} 方法\n\n内容。\n\n{v}\n" for i, v in enumerate(values, 1))
        t = methods(["- 方法：A1-m2,A1-m3", "- 方法：A1-m1", "- 方法：A1-m2", "- 方法：A1-m4"])
        r = parse(t)
        self.assertEqual(sum(c == "CYCLE" for _, c in errors(r)), 5)
        self.assertEqual(sum(e["status"] == "cycle" for e in r["refs"]), 5)
        r = self.good(methods(["[乙](#A1-m2)", "[甲](#A1%2Dm1)"]))
        self.assertEqual(len(r["refs"]), 2)

    def test_bad_levels_and_types(self):
        for text, code in [
            (fixture("bare").replace("#### A1", "##### A1"), "LEVEL"),
            (fixture("minimal").replace("- 方法：A1-m1", "- 方法：A1-01"), "TARGET"),
            (fixture("minimal") + "\n```\ntext\n", "FENCE"),
            (fixture("bare") + "\n## 附录\n", "EMPTY"),
            (fixture("bare").replace("A1-01 ", "A1-00 "), "ID"),
            (fixture("bare") + "\n标签：待定\n", "LEGACY_LABEL"),
        ]:
            with self.subTest(code=code):
                self.assertIn(code, [c for _, c in errors(parse(text))])


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, MDNOTE_DATA=str(self.root / "state"), MDNOTE_PORT="49386")
        env.start()
        self.addCleanup(env.stop)
        self.p = self.root / "sample.md"
        self.p.write_bytes((FIX / "complete.md").read_bytes())
        self.d = core.Doc(str(self.p))

    def test_normalized_bom(self):
        self.p.write_bytes((FIX / "bom-crlf.md").read_bytes())
        self.assertEqual(parse(self.d.read()), parse(fixture("minimal")))
        self.assertEqual(self.d._encode(self.d.read(), self.p.read_bytes()), self.p.read_bytes())

    def test_catalog_and_sections(self):
        st = ops.load(self.d)
        prev = copy.deepcopy(st)
        self.assertEqual(list(practice.catalog(st)), ["A1-01", "A1-02", "B1-01"])
        pages = practice.sections(st["parts"])
        self.assertEqual([p["code"] for p in pages], ["A1", "B1"])
        self.assertIn("A1-01e2", pages[0]["keys"])
        self.assertNotIn("Q-e2", pages[1]["keys"])
        self.assertEqual(st, prev)

    def test_no_fallback_to_headings_or_numeric_methods(self):
        self.assertEqual(catalog(fixture("bare").split("#### ")[0]), {})
        self.assertEqual(list(catalog(fixture("damaged"))), ["A1-03"])
        bad = fixture("complete").replace("A1-m1", "M-01").replace("APP-a1", "APP-01")
        self.assertNotIn("M-01", catalog(bad))
        self.assertNotIn("APP-01", catalog(bad))

    def test_view_and_cli_do_not_write(self):
        self.d.log.write_text("", encoding="utf-8")
        def snap():
            return {p.relative_to(self.root): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
                    for p in self.root.rglob("*")}
        before = snap()
        v = ops.view(self.d)
        self.assertFalse(v["sheet"])
        self.assertIsNone(v["counts"])
        self.assertEqual([x["code"] for x in v["pages"]], ["A1", "B1"])
        r = subprocess.run([sys.executable, "-B", str(FIX.parents[2] / "mdnote.py"),
                            "check", "--round-two", str(self.p)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(before, snap())

    def test_no_legacy_controls_even_if_label_leaks(self):
        self.p.write_text(fixture("complete").replace("有向位移\n", "有向位移\n标签：待定\n"), encoding="utf-8")
        v = ops.view(self.d)
        self.assertFalse(v["sheet"])
        self.assertIsNone(v["counts"])

    def test_check_reads_markdown_once(self):
        read = core.Doc.read
        reads = []
        def counted(d):
            reads.append(d.id)
            return read(d)
        with patch.object(core.Doc, "read", counted), redirect_stdout(io.StringIO()):
            result = mdnote.cmd_check(SimpleNamespace(file=str(self.p), round_two=True))
        self.assertEqual(len(reads), 1)
        self.assertEqual(result, 0)

    def test_fresh_not_scored_and_frozen_preserved(self):
        ops.open_document(self.d)
        practice.record(self.d, "start", {})
        practice.record(self.d, "attempt", dict(attempt_id="work", source="trial", mode="closed_book",
                        units=[dict(unit="A1-01", result="wrong")], causes=[dict(unit="A1-01", cause_id="c")]))
        report = ops.view(self.d)["practice"]
        self.assertEqual([p["size"] for p in report["topics"]], [2, 1])
        self.assertEqual([p["score"] for p in report["topics"]], [1, 0])
        practice.record(self.d, "close", dict(included_ids=report["included_ids"]))
        self.p.write_text(self.d.read().replace("## 综合题", "#### B1-02 新卡\n\n内容。\n\n## 综合题"), encoding="utf-8")
        self.assertNotIn("B1-02", practice.catalog(ops.load(self.d)))
        frozen = ops.view(self.d)["practice"]
        self.assertTrue(frozen["closed"])
        self.assertEqual((frozen["score"], frozen["size"]), (1, 3))

    def test_pending_titles_and_unapproved_version_switch(self):
        ops.open_document(self.d)
        practice.record(self.d, "start", {})
        practice.record(self.d, "attempt", dict(attempt_id="p", source="trial", mode="closed_book",
                        units=[dict(unit="A1-01", result="wrong")], causes=[dict(unit="A1-01", cause_id="c")]))
        before = fixture("complete")
        for a, b in [("A1 · 求终点", "A1 · 改名"), ("A1-01 有向位移", "A1-01 新名称")]:
            self.p.write_text(before.replace(a, b), encoding="utf-8")
            v = ops.view(self.d)
            self.assertTrue(v["pending"])
            self.assertEqual(v["practice"]["units"]["A1-01"]["title"], "A1-01 有向位移")
            self.assertEqual([x["score"] for x in v["practice"]["topics"]], [1, 0])
            self.assertFalse(v["practice"]["detached"])
        other = self.root / "other.md"
        other.write_text(fixture("legacy"), encoding="utf-8")
        d = core.Doc(str(other))
        self.assertTrue(ops.open_document(d)["sheet"])
        other.write_text(fixture("legacy").replace("cheatsheet-v1", "cheatsheet-v2"), encoding="utf-8")
        self.assertFalse(ops.view(d)["sheet"])

    def test_confirmed_rename_detaches_unbound_attempt(self):
        ops.open_document(self.d)
        practice.record(self.d, "start", {})
        practice.record(self.d, "attempt", dict(attempt_id="old", source="trial", mode="closed_book",
                        units=[dict(unit="A1-01", result="wrong")], causes=[dict(unit="A1-01", cause_id="c")]))
        self.p.write_text(fixture("complete").replace("A1-01 有向位移", "A1-01 替换"), encoding="utf-8")
        self.d.accept_text(self.d.read())
        report = ops.view(self.d)["practice"]
        self.assertEqual((report["size"], report["score"]), (3, 1))
        self.assertEqual(report["units"]["A1-01"]["score"], 0)
        self.assertEqual(report["detached"][0]["score"], 1)

    def test_log_and_approved_baseline_stay_intact(self):
        ops.open_document(self.d)
        practice.record(self.d, "start", {})
        def stamp():
            return {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in self.root.rglob("*") if f.is_file()}
        before = stamp()
        self.assertTrue(before[self.d.log][0])
        self.assertIn(self.d.acc_path, before)
        self.assertEqual(ops.view(self.d)["practice"]["size"], 3)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mdnote.cmd_check(SimpleNamespace(file=str(self.p), round_two=True)), 0)
        self.assertEqual(stamp(), before)


class ExtraBoundaries(unittest.TestCase):
    def test_adjacent_formula_cells_and_inline_literals(self):
        data = fixture("bare") + "\n| 甲 | 乙 |\n| --- | --- |\n| $x$ | $y$ |\n|$a$|$b$|\n"
        data += "\n| `$|x|$` | $a\\mid b$ |\n"
        self.assertEqual(errors(parse(data)), [])
        r = parse(data + "\n| $a$ | $|b|$ |\n")
        self.assertEqual([c for _, c in errors(r)], ["TABLE_MATH"])

    def test_hidden_link_and_relation_traps(self):
        text = fixture("minimal").replace("Start at", "$$\n[fake](#NONE)\n$$\n\nStart at")
        self.assertEqual(errors(parse(text)), [])
        for token in ("-主知识点: BAD", "关联:", "题源", "Hint. 主知识点：A1-01", "**主知识点**：A1-01"):
            with self.subTest(token=token):
                r = parse(fixture("minimal").replace("Start at", token + "\nStart at"))
                self.assertIn("RELATION", [c for _, c in errors(r)])
                self.assertFalse(r["questions"][0]["mask_candidate"])
        self.assertTrue(parse(fixture("bare") + "\n\\- 方法：字面示例\n")["valid"])

    def test_duplicate_answers_and_wrong_attachment(self):
        base = fixture("minimal")
        for t in (base.replace("###### 解答", "###### 解答\n\nOK\n\n###### 解答"),
                  base.replace("###### 解答", "###### 我的做法\n\n图\n\n###### 我的做法\n\n图\n\n###### 解答"),
                  base.replace("A1-01e1", "A1-02e1"), base.replace("###### 解答", "###### 结果")):
            r = parse(t)
            self.assertFalse(r["valid"])
            self.assertFalse(r["questions"][0]["mask_candidate"])

    def test_order_and_capacity(self):
        for old, new in (("A1-01 ", "A1-1 "), ("A1-01 ", "A1-1000 "), ("A1-01e1 ", "A1-01e01 "),
                         ("A1-m1 ", "A1-m100 "), ("APP-a1 ", "APP-a0 "), ("A1 ·", "A0 ·")):
            with self.subTest(new=new):
                self.assertFalse(parse(fixture("complete").replace(old, new))["valid"])
        self.assertFalse(parse(fixture("complete") + "\n## D · 末尾模块\n")["valid"])
        self.assertFalse(parse(fixture("bare") + "\n####### 过深\n")["valid"])

    def test_independent_cycles_and_long_chain(self):
        def uid(i):
            return "A%d-m%d" % (i // 99 + 1, i % 99 + 1)
        data = [fixture("bare")]
        for i in range(1100):
            j = {0: 0, 5: 3, 1099: 1098}.get(i, i + 1)
            data.append(f"\n##### {uid(i)} 方法\n\n内容。\n\n- 方法：{uid(j)}\n")
        result = parse("".join(data))
        actual = [e["from_id"] for e in result["refs"] if e["status"] == "cycle"]
        self.assertEqual(actual, [uid(i) for i in (0, 3, 4, 5, 1098, 1099)])

    def test_missing_late_delimiter_and_no_version_guessing(self):
        for bad in ["format: cheatsheet-v2\n--", "format: cheatsheet-v2\n--\n\n# 误收标题\n---",
                    "format: cheatsheet-v2\nformat: x\n---", "format: cheatsheet-v2 # 注释\n---"]:
            t = "---\n" + bad + "\n" + fixture("bare").split("---\n\n")[1]
            r = parse(t)
            self.assertEqual(r["schema"], "plain")
            self.assertIn("FORMAT", [c for _, c in errors(r)])
            self.assertEqual(catalog(t), {})
            self.assertEqual(practice.sections(core.split(t)), [])

    def test_ref_target_is_a_unique_typed_id(self):
        for token in ("A1-01", "APP-a1", "Q-e2"):
            result = parse(fixture("complete").replace("- 方法：A1-m1", "- 方法：" + token, 1))
            self.assertIn("TARGET", [c for _, c in errors(result)])
            self.assertFalse(result["questions"][0]["mask_candidate"])
            self.assertTrue(result["questions"][-1]["mask_candidate"])

    def test_format_outside_default_protection_is_visible(self):
        text = fixture("minimal").replace("format:", "other: " + "x"*2100 + "\nformat:")
        self.assertTrue(core.is_sheet(text))
        self.assertTrue(parse(text)["valid"])
        # 长字段已经受保护。再模拟底层漏识别，保留原来的全部拒绝与目录断言。
        with patch.object(core, "is_sheet", return_value=False):
            self.assertFalse(core.is_sheet(text))
            result = parse(text)
            self.assertEqual((result["schema"], result["valid"]), ("v2", False))
            self.assertEqual(errors(result), [(3, "PROTECTION")])
            self.assertEqual(list(catalog(text)), ["A1-01"])
            self.assertEqual([x["code"] for x in practice.sections(core.split(text))], ["A1"])
            issues, _ = ops.check_round_sheet(text)
            self.assertEqual(len(issues), 1)
            self.assertIn("默认保护", issues[0])


class LocalDiagnostics(unittest.TestCase):
    def test_one_diagnostic_per_bad_reference(self):
        base = fixture("complete")
        cycle = fixture("bare") + "".join(
            f"\n##### A1-m{i} 方法\n\n正文。\n\n- 方法：{refs}\n"
            for i, refs in enumerate(["A1-m2, A1-m3", "A1-m1", "A1-m1"], 1))
        for text, code, targets in [
            (base.replace("关联：B1-01", "关联：X9-01, X9-02", 1), "DANGLING", ["X9-01", "X9-02"]),
            (base.replace("[方向表](#APP-a1)", "[甲](#APP-a8)和[乙](#APP-a9)"), "DANGLING", ["APP-a8", "APP-a9"]),
            (base.replace("[方向表](#APP-a1)", "[甲](#APP-a9)和[乙](#APP-a9)"), "DANGLING", ["APP-a9", "APP-a9"]),
            (base.replace("关联：B1-01", "关联：A1-m1, APP-a1", 1), "TARGET", ["A1-m1", "APP-a1"]),
            (cycle, "CYCLE", ["A1-m2", "A1-m3"]),
        ]:
            with self.subTest(targets=targets):
                r = parse(text)
                self.assertEqual(r["diagnostics"], parse(text)["diagnostics"])
                edges = [e for e in r["refs"] if e["to_id"] in targets and e["status"] in
                         ("missing", "wrong_type", "cycle")]
                self.assertEqual([e["to_id"] for e in edges], targets)
                line = edges[0]["line"]
                reports = [d for d in r["diagnostics"] if d["line"] == line and d["code"] == code]
                self.assertEqual(len(reports), 2)
                self.assertEqual([d["range"] for d in reports], [e["range"] for e in edges])
                for d, uid in zip(reports, targets):
                    self.assertIn(uid, d["message"])
                messages, _ = ops.check_round_sheet(text)
                self.assertEqual(sum(f"第 {line} 行" in x for x in messages), 2)

    def test_text_errors_do_not_remove_points_or_block_questions(self):
        for heading, code, row in [
            ("#### A1-01 有向位移", "TABLE_MATH", "| 长度 | $|x|$ |"),
            ("#### A1-01 有向位移", "LEGACY_LABEL", "标签：待定"),
            ("#### A1-01 有向位移", "DANGLING", "[缺表](#APP-a9)"),
            ("### A1 · 求终点", "DANGLING", "[缺表](#APP-a9)"),
            ("### APP-a1 方向表", "TABLE_MATH", "| 长度 | $|x|$ |"),
            ("##### A1-01e1 One move", "DANGLING", "[缺表](#APP-a9)"),
            ("##### A1-01e1 One move", "TARGET", "[子段](#answer%2FA1-01e1)"),
            ("###### 解答", "DANGLING", "[缺表](#APP-a9)"),
        ]:
            with self.subTest(heading=heading, code=code):
                text = fixture("complete").replace(heading+"\n", heading+"\n"+row+"\n", 1)
                text = text.replace("Start at 3", "See [方向表](#APP-a1). Start at 3")
                r = parse(text)
                self.assertFalse(r["valid"])
                self.assertEqual([c for _, c in errors(r)], [code])
                self.assertTrue(ops.check_round_sheet(text)[0])
                self.assertEqual(list(catalog(text)), ["A1-01", "A1-02", "B1-01"])
                self.assertEqual([p["code"] for p in practice.sections(core.split(text))], ["A1", "B1"])
                self.assertTrue(all(o["valid"] for o in r["objects"]))
                self.assertEqual(len(r["ref_by"]["A1-m1"]), 4)
                self.assertEqual(len(r["ref_by"]["APP-a1"]), 2)
                self.assertEqual(sum(q["mask_candidate"] for q in r["questions"]), 6)

    def test_structural_errors_still_block(self):
        self.assertEqual(list(catalog(fixture("damaged"))), ["A1-03"])
        for src, dst, uid, code in [
            ("关联：B1-01", "关联：X9-01", "Q-e1", "DANGLING"),
            ("主知识点：A1-01", "主知识点：A1-m1", "Q-e1", "TARGET"),
            ("方法：A1-m1", "方法：A1-m9", "A1-01e1", "DANGLING"),
        ]:
            r = parse(fixture("complete").replace(src, dst, 1))
            self.assertIn(code, [c for _, c in errors(r)])
            self.assertFalse(r["by_id"][uid]["valid"])
            self.assertFalse(r["by_id"][uid]["mask_candidate"])
            self.assertTrue(r["by_id"]["Q-e2"]["mask_candidate"])

    def test_scores_stay_attached_before_and_after_closing(self):
        text = fixture("complete")
        history = [dict(t="r2_start", id="round", catalog_mode="items"),
                   dict(t="r2_attempt", id="trial", round_id="round",
                        fact=dict(attempt_id="one", source={"id": "demo"}, mode="closed_book",
                                  at="2020-01-01T12:00:00Z", units=[dict(unit="A1-01", title="A1-01 有向位移",
                                  result="wrong", parts=[])], causes=[dict(unit="A1-01", cause_id="c", parts=[])]))]
        close = dict(t="r2_close", id="done", round_id="round", included_ids=["trial"],
                     catalog=catalog(text), titles={})
        for heading, row in [("A1 · 求终点", "[缺表](#APP-a9)"), ("A1-01 有向位移", "| $|x|$ |"),
                             ("A1-01 有向位移", "标签：待定")]:
            for closed in [False, True]:
                with self.subTest(row=row, closed=closed):
                    ps = core.split(text.replace(heading+"\n", heading+"\n"+row+"\n"))
                    report = practice.stats(dict(parts=ps, fresh=[], events=history+([close] if closed else [])))
                    self.assertEqual((report["size"], report["score"], report["closed"]), (3, 1, closed))
                    self.assertEqual((report["detached"], report["archived"]), ([], []))
                    self.assertEqual([(b["code"], b["score"]) for b in report["topics"]], [("A1", 1), ("B1", 0)])

    def test_normal_chinese_is_content(self):
        answer = "方法：直接做减法，$3-2=1$。"
        for original, new in [
            ("$3-2=1$.", answer),
            ("###### 解答", "###### 我的做法\n\n"+answer+"\n\n###### 解答"),
            ("## A · 直线", "## A · 直线\n\n方法：只用一步。"),
            ("### A1 · 求终点", "### A1 · 求终点\n\n（方法：看符号即可）"),
            ("### APP-a1 方向表", "### APP-a1 方向表\n\n**方法**：先看符号。"),
        ]:
            with self.subTest(role=original):
                r = parse(fixture("complete").replace(original, new, 1))
                self.assertEqual(errors(r), [])
                self.assertTrue(all(q["mask_candidate"] for q in r["questions"]))
        for prose in ("（方法：看符号即可）", "**方法**：先看符号。", "方法：直接做减法。"):
            with self.subTest(prose=prose):
                text = fixture("bare").split("#### A1-01")[0] + "#### A1-01 有向位移\n\n" + prose
                self.assertEqual(errors(parse(text)), [])
                self.assertEqual(list(catalog(text)), ["A1-01"])

    def test_escaped_prefix_does_not_hide_unescaped_fields(self):
        text = fixture("complete")
        start = "On a ring labelled 0 through 6"
        self.assertEqual(text.count(start), 1)
        for token in (r"\- 说明。主知识点：A1-02", r"\- 主知识点：A1-01 关联：B1-01",
                      r"\- 方法：示例。题源: demo-7@1", "本题主知识点：A1-02", "本题的主知识点：A1-02"):
            with self.subTest(token=token):
                r = parse(text.replace(start, token+"\n"+start))
                self.assertIn("RELATION", [c for _, c in errors(r)])
                self.assertFalse(r["by_id"]["Q-e2"]["mask_candidate"])
                self.assertTrue(r["by_id"]["Q-e1"]["mask_candidate"])
        for token in (r"\- 主知识点：A1-01", "`主知识点：A1-01`", "```\n- 主知识点：A1-01\n```"):
            with self.subTest(token=token):
                r = parse(text.replace(start, token+"\n"+start))
                self.assertEqual(errors(r), [])
                self.assertTrue(r["by_id"]["Q-e2"]["mask_candidate"])

    def test_misplaced_and_partial_metadata_still_block(self):
        for token in ("- 主知识点：A1-01", "- 主知识点: A1-01", "关联：B1-01", "题源: demo@1",
                      "方法：A1-m1", "- 方法：", "主知识点："):
            for prefix in ("", "###### 我的做法\n\n文字。\n\n"):
                with self.subTest(token=token, attempt=bool(prefix)):
                    src = "###### 解答" if prefix else "##### A1-01e1 One move"
                    text = fixture("minimal").replace(src, prefix+token+"\n\n"+src)
                    r = parse(text)
                    self.assertIn("RELATION", [c for _, c in errors(r)])
                    self.assertFalse(r["questions"][0]["mask_candidate"])
        text = fixture("minimal").replace("$3-2=1$.", "主知识点: A1-01")
        self.assertEqual([c for _, c in errors(parse(text))], ["RELATION"])
        empty = fixture("minimal").replace("$3-2=1$.", "")
        self.assertIn("EMPTY", [c for _, c in errors(parse(empty))])

    def test_quoted_math_only_hides_its_own_links(self):
        for mark in ("> ", "> > ", "  >> "):
            with self.subTest(prefix=mark):
                text = fixture("bare") + "\n" + "\n".join(mark+s for s in ("$$", "[fake](#APP-a9)", "$$"))
                self.assertEqual(errors(parse(text)), [])
                r = parse(text+"\n"+mark+"[real](#APP-a8)\n")
                self.assertEqual([e["to_id"] for e in r["refs"]], ["APP-a8"])

    def test_real_cli_rejects_long_header_and_text_errors(self):
        base = fixture("complete")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/"test.md"
            for src, dest, msg in [
                ("format:", "other: x\n"*200+"format:", "文件头需要唯一完整"),
                ("有向位移\n", "有向位移\n标签：待定\n", "旧标签"),
                ("有向位移\n", "有向位移\n| $|x|$ |\n", "表格里的公式"),
                ("求终点\n", "求终点\n[坏链接](#APP-a9)\n", "APP-a9"),
            ]:
                with self.subTest(msg=msg):
                    text = base.replace(src, dest, 1)
                    path.write_text(text, encoding="utf-8")
                    result = subprocess.run([sys.executable, "-B", str(FIX.parents[2]/"mdnote.py"),
                                             "check", "--round-two", str(path)], text=True, capture_output=True,
                                            env=dict(os.environ, MDNOTE_DATA=str(root/"data"), MDNOTE_PORT="49386"))
                    self.assertEqual(result.returncode, 1, result.stdout+result.stderr)
                    self.assertEqual(result.stdout.count(msg), 1)
                    self.assertEqual(path.read_text(encoding="utf-8"), text)
                    self.assertEqual(list(root.iterdir()), [path])


class IssueNumbers(unittest.TestCase):
    setUp = Integration.setUp

    def test_same_line_and_snapshot(self):
        text = fixture("complete").replace("Start at 3", "🎯 [甲](#APP-a9) [乙](#APP-a9) Start at 3")
        self.p.write_text(text, encoding="utf-8")
        view = ops.view(self.d)["structure"]
        rows = view["diagnostics"]
        self.assertEqual(view["snapshot"], core.sha(text))
        self.assertEqual(view, ops.view(self.d)["structure"])
        self.assertEqual(rows, parse(text)["diagnostics"])
        self.assertEqual([x["issue_id"] for x in rows], ["001", "002"])
        self.assertEqual([x["code"] for x in rows], ["DANGLING"] * 2)
        self.assertEqual(rows[0]["line"], rows[1]["line"])
        self.assertLess(rows[0]["range"][1], rows[1]["range"][0])
        for x in rows:
            self.assertEqual(take(text, x["range"]), "APP-a9")
        self.assertEqual(view["by_key"]["A1-01e1"]["issue_ids"], ["001", "002"])
        self.assertFalse(view["by_key"]["A1-01e2"]["issue_ids"])
        self.assertNotEqual(view["snapshot"], parse(text + "\n")["snapshot"])
        self.assertFalse(self.d.log.exists())

    def test_cli_matches_display(self):
        text = fixture("complete").replace("方法：A1-m1", "方法：A1-m8, A1-m9", 1)
        self.p.write_text(text, encoding="utf-8")
        view = ops.view(self.d)["structure"]
        for strict in (True, False):
            with self.subTest(strict=strict):
                output = io.StringIO()
                with redirect_stdout(output):
                    code = mdnote.cmd_check(SimpleNamespace(file=str(self.p), round_two=strict))
                self.assertEqual(code, 1)
                lines = [x for x in output.getvalue().splitlines() if "问题 " in x]
                self.assertEqual(len(lines), 2)
                for d, line in zip(view["diagnostics"], lines):
                    a, b = d["range"]
                    for part in [view["snapshot"], "问题 " + d["issue_id"], d["code"], f"第 {d['line']} 行",
                                 f"[{a},{b})", *d["affected_ids"]]:
                        self.assertIn(part, line)

    def test_blocked_reasons_and_locality(self):
        text = fixture("complete").replace(
            "#### A1-02 往返", "- 方法：A1-m1\n\n#### A1-02 往返").replace("主知识点：A1-02", "主知识点: A1-02")
        r = parse(text)
        cycle, relation = r["diagnostics"]
        for key in ["A1-01e1", "Q-e1", "B1-01e1"]:
            self.assertEqual(r["by_key"][key]["issue_ids"], [cycle["issue_id"]])
        self.assertEqual(r["by_key"]["Q-e2"]["issue_ids"], [relation["issue_id"]])
        self.assertEqual(take(text, relation["range"]), "- 主知识点: A1-02")
        self.assertFalse(r["by_key"]["A1-01e2"]["issue_ids"])
        # 题目自己的错误不能把有效方法正文里无关的导航问题带到题目上。
        mixed = parse(fixture("complete").replace("先约定", "[甲](#APP-a9) 先约定").replace(
            "- 方法：A1-m1", "- 方法：A1-m1, A1-m9", 1))
        self.assertEqual(mixed["by_key"]["A1-01e1"]["issue_ids"], ["001"])
        self.assertEqual(mixed["by_id"]["A1-m1"]["issue_ids"], ["002"])
        r = parse(fixture("bare"))
        self.assertTrue(r["diagnostics"])
        self.assertTrue(all("issue_id" not in d for d in r["diagnostics"]))

    def test_children_and_duplicate_numbers(self):
        text = fixture("complete").replace("方法：A1-m1", "方法: A1-m1", 1)
        r = parse(text)
        self.assertEqual(r["by_key"]["A1-01e1"]["issue_ids"], ["001"])
        self.assertEqual(r["by_key"]["A1-01e1/解答"]["issue_ids"], ["001"])
        s = parse(fixture("conflicting"))
        first, second = s["duplicates"]["A1-m1"]
        self.assertTrue(s["by_key"][first["key"]]["issue_ids"])
        self.assertEqual(s["by_key"][first["key"]]["issue_ids"], s["by_key"][second["key"]]["issue_ids"])

    def test_snapshot_blocker(self):
        ops.open_document(self.d)
        self.p.write_text(fixture("complete").replace("APP-a1 方向表", "APP-a1 新名字"), encoding="utf-8")
        v = ops.view(self.d)
        s = v["structure"]
        self.assertEqual(s["diagnostics"][0]["issue_id"], "001")
        self.assertEqual(s["diagnostics"][0]["code"], "SNAPSHOT")
        self.assertEqual(s["snapshot"], core.sha("".join(p["raw"] for p in v["parts"])))
        self.assertEqual(parse("x", [])["diagnostics"][0]["issue_id"], "001")


class ReaderView(unittest.TestCase):
    # 仅复用临时文档环境。单独注册专门核对只读视图的用例。
    setUp = Integration.setUp

    def projection(self, d=None):
        view = ops.view(d or self.d)
        self.assertFalse(view["sheet"])
        self.assertIsNone(view["counts"])
        self.assertIsInstance(view.get("structure"), dict)
        return view, view["structure"]

    def test_view_ranges_and_index(self):
        text = fixture("complete").replace("Q-e2 Return", "Q-e2 🛠 Return").replace("start at 2", "start at 2 🎯")
        self.p.write_text(text, encoding="utf-8")
        view, s = self.projection()
        self.assertTrue(s["valid"])
        self.assertEqual(s["schema"], "v2")
        self.assertEqual(s["combined_key"], "灯带手册/综合题")
        self.assertEqual(s["appendix_key"], "灯带手册/附录")
        self.assertEqual(s["by_id"]["APP-a1"], "灯带手册/附录/APP-a1 方向表")
        self.assertEqual(s["by_id"]["A1-m1"], "A1-01/A1-m1 统一正方向")
        a = s["by_key"]["A1-01"]
        self.assertEqual((a["block_id"], a["method_ids"], a["question_ids"]),
                         ("A1", ["A1-m1"], ["A1-01e1", "A1-01e2"]))
        for p in view["parts"]:
            if p["level"]:
                self.assertEqual(take(text, s["by_key"][p["key"]]["range"]), p["raw"])
        q = s["by_key"]["Q-e2"]
        self.assertIsNone(q["answer_key"])
        self.assertTrue(q["mask_candidate"])
        self.assertIn("2 🎯", take(text, q["prompt_range"]))
        self.assertNotIn("主知识点", take(text, q["prompt_range"]))
        self.assertIn("主知识点", take(text, q["meta_range"]))
        first = s["by_key"]["Q-e1"]
        self.assertEqual(first["source_meta"]["version"], "1")
        self.assertEqual(first["answer_key"], "Q-e1/解答")
        self.assertEqual(first["meta_range"], s["by_key"][first["answer_key"]]["meta_range"])
        self.assertIn("Q-e1", [e["from_id"] for e in s["ref_by"]["A1-01"] if e["kind"] == "primary"])
        self.assertTrue(all(e["kind"] in ("related", "primary", "method", "link")
                            for edges in s["ref_by"].values() for e in edges))
        self.assertNotIn("raw", json.dumps(s, ensure_ascii=False))
        self.assertFalse(self.d.log.exists())

    def test_normal_legacy_and_broken_headers(self):
        for name in ("plain", "legacy"):
            self.p.write_text(fixture(name), encoding="utf-8")
            self.assertIsNone(ops.view(self.d).get("structure"))
        self.p.write_text(fixture("complete").replace("cheatsheet-v2", "cheatsheet-v9"), encoding="utf-8")
        _, s = self.projection()
        self.assertFalse(s["valid"])
        self.assertEqual(s["by_key"], {})
        self.assertEqual(s["diagnostics"][0]["code"], "FORMAT")

    def test_old_unnumbered_format_keeps_labeled_layout_only(self):
        simple = "---\nformat: cheatsheet\n---\n\n# 旧稿\n\n## A · 移动\n\n### A-01 方向\n标签：待定\n\n向右。\n"
        for text in [simple, fixture("legacy").replace("cheatsheet-v1", "cheatsheet"),
                     (FIX.parents[1] / "hostile.md").read_text(encoding="utf-8")]:
            with self.subTest(title=text[:60]):
                self.p.write_text(text, encoding="utf-8")
                v = ops.view(self.d)
                self.assertTrue(v["sheet"])
                self.assertIsNone(v["structure"])
                self.assertGreater(v["counts"]["items"]["待定"], 0)
                self.assertEqual(self.p.read_text(encoding="utf-8"), text)
        for text in [simple.replace("cheatsheet", "cheatsheet-v9"),
                     simple.replace("cheatsheet", "cheatsheet\nformat: cheatsheet-v2"),
                     simple.replace("cheatsheet", "cheatsheet-v2"),
                     simple.replace("### A-01", "#### A-01")]:
            self.p.write_text(text, encoding="utf-8")
            _, s = self.projection()
            self.assertFalse(s["valid"])
        self.p.write_text(simple, encoding="utf-8")
        ops.open_document(self.d)
        self.p.write_text(simple.replace("cheatsheet", "cheatsheet-v2"), encoding="utf-8")
        v, s = self.projection()
        self.assertTrue(v["pending"])
        self.assertFalse(s["by_key"])

    def test_duplicated_invalid_and_partial(self):
        for name, duplicate, missing in [("conflicting", "A1-m1", "Q-e2"), ("damaged", "A1-01", "A1-02")]:
            with self.subTest(name=name):
                self.p.write_text(fixture(name), encoding="utf-8")
                _, s = self.projection()
                self.assertIn(duplicate, s["duplicates"])
                self.assertNotIn(duplicate, s["by_id"])
                self.assertNotIn(missing, s["by_id"])
                self.assertTrue(any(x["severity"] == "error" for x in s["diagnostics"]))
        text = fixture("complete").replace("主知识点：A1-02", "主知识点: A1-02")
        self.p.write_text(text, encoding="utf-8")
        _, s = self.projection()
        self.assertFalse(s["by_key"]["Q-e2"]["mask_candidate"])
        self.assertIsNone(s["by_key"]["Q-e2"]["meta_range"])
        self.assertTrue(s["by_key"]["Q-e1"]["mask_candidate"])

    def test_safe_reading_uses_displayed_segments(self):
        base = fixture("complete").replace("###### 解答", "###### 我的做法\n\n草稿。\n\n###### 解答", 1)
        self.p.write_text(base, encoding="utf-8")
        ops.open_document(self.d)
        for changed, key in [("Start at 3", "A1-01e1"), ("草稿。", "A1-01e1/我的做法"),
                             ("$3-2=1$.", "A1-01e1/解答"), ("方法：A1-m1", "A1-01e1/解答")]:
            with self.subTest(changed=changed):
                self.p.write_text(base.replace(changed, "外部草稿。"*40, 1), encoding="utf-8")
                v, s = self.projection()
                self.assertTrue(v["pending"])
                self.assertTrue(next(p for p in v["parts"] if p["key"] == key)["locked"])
                self.assertEqual("".join(p["raw"] for p in v["parts"]), base)
                self.assertNotIn("外部草稿", json.dumps(s, ensure_ascii=False))
                self.assertFalse(s["by_key"]["A1-01e1"]["mask_candidate"])
                self.assertEqual(s["by_key"]["A1-01e1"]["attempt_key"], "A1-01e1/我的做法")
                safe = s["by_key"]["Q-e2"]
                self.assertTrue(safe["mask_candidate"])
                self.assertTrue(take(base, safe["prompt_range"]).startswith("On a ring labelled 0 through 6"))

    def test_mismatch_and_unconfirmed_header_stop_projection(self):
        ops.open_document(self.d)
        self.p.write_text(fixture("complete").replace("APP-a1 方向表", "APP-a1 新名字"), encoding="utf-8")
        v, s = self.projection()
        self.assertTrue(v["pending"])
        self.assertFalse(s["valid"])
        self.assertFalse(s["by_key"])
        self.assertFalse(s["by_id"])
        self.assertFalse(s["ref_by"])
        self.assertTrue(s["diagnostics"])
        other = self.root / "other.md"
        other.write_text(fixture("legacy"), encoding="utf-8")
        d = core.Doc(str(other))
        self.assertTrue(ops.open_document(d)["sheet"])
        other.write_text(fixture("legacy").replace("cheatsheet-v1", "cheatsheet-v2"), encoding="utf-8")
        v, s = self.projection(d)
        self.assertTrue(v["pending"])
        self.assertFalse(s["by_key"])
        self.assertFalse(s["valid"])

    def test_pending_new_method_does_not_create_confirmed_reference(self):
        base = fixture("complete").replace("##### A1-m1 统一正方向", "##### A1-m9 统一正方向")
        self.p.write_text(base, encoding="utf-8")
        ops.open_document(self.d)
        self.p.write_text(base.replace("#### A1-02 往返", "##### A1-m1 全新方法\n\n新增。\n\n#### A1-02 往返"),
                          encoding="utf-8")
        _, s = self.projection()
        self.assertNotIn("A1-m1", s["by_id"])
        self.assertNotIn("A1-m1", s["ref_by"])
        self.assertFalse(s["by_key"]["A1-01e1"]["mask_candidate"])
        self.assertTrue(s["by_key"]["A1-01e2"]["mask_candidate"])
