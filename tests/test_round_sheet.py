"""只检查二轮初始化模板，不给已有笔记加限制。"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "tests/fixtures/m7/legacy-v1.md"


class RoundSheet(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = DEMO.read_text(encoding="utf-8")
        self.path = self.root / "sample.md"

    def run_cli(self, text, strict=True):
        self.path.write_text(text, encoding="utf-8")
        before = self.path.read_bytes()
        args = [sys.executable, "-B", str(ROOT/"mdnote.py"), "check", str(self.path)]
        if strict:
            args.append("--round-two")
        r = subprocess.run(args, env=dict(os.environ, MDNOTE_DATA=str(self.root/"state"),
                           MDNOTE_PORT="49384"), text=True, capture_output=True)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([x for x in self.root.rglob("*") if x.is_file()], [self.path])
        return r.returncode, r.stdout + r.stderr

    def test_example_and_fenced_headings(self):
        code, result = self.run_cli(self.source + "\n```text\n##### A1-01 示例\n```\n")
        self.assertEqual(code, 0, result)
        self.assertIn("2 块", result)
        self.assertIn("3 个知识点", result)
        self.assertIn("2 道题", result)

    def test_wrong_role_keeps_existing_format_compatible(self):
        old = self.source.replace("###### 解答方法", "#### 解答方法\n\n##### A1-03 选出候选点\n标签：待定")
        self.assertEqual(self.run_cli(old, False)[0], 0)
        code, output = self.run_cli(old)
        self.assertEqual(code, 1, output)
        self.assertIn("A1-03", output)
        self.assertIn("解答方法", output)

    def test_template_issues(self):
        for old, new, msg in [
            ("cheatsheet-v1", "other", "cheatsheet-v1"),
            ("A1-02 区间", "A2-02 区间", "A2-02"),
            ("A1-02 区间", "A1-01 区间", "重复"),
            ("A1-02 区间", "A1-02 解答方法", "解答方法"),
            ("###### 解答\n", "###### 结果\n", "缺少解答"),
            ("##### A1-01", "###### A1-01", "五级"),
            ("标签：待定", "", "标签"),
            ("### A2 ·", "### A1 ·", "重复"),
            ("##### A2-e1", "##### A2-02", "题目"),
        ]:
            with self.subTest(old=old):
                code, output = self.run_cli(self.source.replace(old, new))
                self.assertEqual(code, 1, output)
                self.assertIn(msg, output)

    def test_missing_examples_are_visible_gaps(self):
        code, output = self.run_cli(self.source.split("#### 题目")[0])
        self.assertEqual(code, 0, output)
        self.assertIn("A1", output)
        self.assertIn("未配题", output)

    def test_issue_list_is_identical_in_both_checks(self):
        source = (ROOT / "tests/fixtures/round2/complete.md").read_text(encoding="utf-8")
        text = source.replace("Start at 3", "🧭 [甲](#APP-a9) [乙](#APP-a9) Start at 3")
        rows = []
        for flag in (True, False):
            code, msg = self.run_cli(text, flag)
            self.assertEqual(code, 1)
            lines = [line for line in msg.splitlines() if "DANGLING" in line]
            self.assertEqual(len(lines), 2)
            self.assertIn("问题 001", lines[0])
            self.assertIn("问题 002", lines[1])
            rows.append(lines)
        self.assertEqual(*rows)
        for body in (self.source, "# 普通稿\n", self.source.replace("cheatsheet-v1", "cheatsheet")):
            self.assertEqual(self.run_cli(body, False), (0, "没有发现格式问题\n"))

    def test_dispatch_by_exact_header(self):
        fixtures = ROOT / "tests" / "fixtures" / "round2"
        for name in ("bare", "minimal", "legacy", "complete", "boundaries", "bom-crlf", "repeated"):
            with self.subTest(name=name):
                code, msg = self.run_cli((fixtures / (name + ".md")).read_text(encoding="utf-8"))
                self.assertEqual(code, 0, msg)
                if name == "complete":
                    for fragment in ("2 块", "3 个知识点", "4 道单点题", "2 道综合题", "1 个方法", "2 个附录"):
                        self.assertIn(fragment, msg)
                if name == "bare":
                    self.assertIn("未配题", msg)

    def test_bad_header_and_once_per_error(self):
        for bad in ["format: cheatsheet-v9", "format: cheatsheet-v2\nformat: cheatsheet-v1"]:
            code, msg = self.run_cli(self.source.replace("format: cheatsheet-v1", bad))
            self.assertEqual(code, 1)
            self.assertIn("文件头", msg)
        text = (ROOT / "tests/fixtures/round2/damaged.md").read_text(encoding="utf-8")
        code, msg = self.run_cli(text + "\n```\nunclosed\n")
        self.assertEqual(code, 1)
        self.assertEqual(msg.count("第 31 行"), 1, msg)
        self.assertEqual(msg.count("第 15 行"), 1, msg)
        self.assertEqual(msg.count("第 56 行"), 1, msg)
        self.assertIn("第 23 行", msg)
        self.assertIn("第 29 行", msg)
