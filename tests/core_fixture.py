"""底层用例共享的自编文档和临时工作目录。"""
import os
import tempfile
import unittest
from pathlib import Path

import mdnote_core as core
import mdnote_ops as ops
from mdnote_core import Doc, NoteError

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
        ops.begin(self.d)
        self.v()

    def tearDown(self):
        self.t.cleanup()

    def v(self, d=None):
        return ops.open_document(d or self.d)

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
