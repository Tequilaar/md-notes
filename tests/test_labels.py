"""数标签的测试：每个标签有几条、几行（行没写标签就跟着条目），mdnote labels，页面筛出来的和服务数的是不是一回事，
表格不管怎么写、页面上有标签按钮的行都改得了，「过标签」走的那两条路是不是一次只定一条、都能撤销。只用临时文件夹里自编的内容。"""
import json, os, random, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mdnote_core as core, mdnote_ops as ops, mdnote_server as srv
from mdnote_core import LABELS, Doc, NoteError
from tests import oldreader
from tests.actions import approve_all
from tests.core_fixture import SHEET, Base

MUST, TODO, DROP = LABELS
SAMPLES = ("sample.md", "sample5.md", "wide.md", "hostile.md")
sample = lambda f: (ROOT / "tests" / f).read_text(encoding="utf-8")      # noqa: E731
n3 = lambda a, b, c: {MUST: a, TODO: b, DROP: c}                          # noqa: E731

# 表格的各种写法。每一条后面的注释是这一条里带标签的行：第几行、算下来是哪个标签
EDGE = r"""# 边角

## T · 表格

### T-01 代码块里的不算
标签：必抄

```
| 名 | 标签 |
|---|---|
| 甲 | 可删 |
```

### T-02 两头没有竖线
标签：可删

名 | 标签
--- | ---
甲 | 必抄
乙 |

### T-03 写了别的字
标签：待定

| 名 | 标签 |
|:--|:-:|
| 甲 | 重要 |
| 乙 | 必抄 |
| 丙 $P(a\|b)$ | 可删 |

### T-04 两张表，一张没有标签
标签：必抄

| 名 | 值 |
|---|---|
| 甲 | 1 |

| 名 | 标签 |
|---|---|
| 乙 | |
接在表格后面的一行字

再一段，不是表格。

### T-05 没写标签行

| 名 | 标签 |
|---|---|
| 甲 | |
| 乙 | 必抄 |

### T-06 引用里的表格
标签：可删

> | 名 | 标签 |
> |---|---|
> | 甲 | |
> | 乙 | 待定 |

### T-07 后面跟着列表
标签：必抄

| 名 | 标签 |
|---|---|
| 甲 | 待定 |
- 列表不是表格的一行

### T-08 两格都叫标签
标签：待定

| 标签 | 名 | 标签 |
|---|---|---|
| 必抄 | 甲 | 可删 |
| 可删 | 乙 | |

### T-09 格子不够
标签：可删

| 名 | 值 | 标签 |
|---|---|---|
| 甲 |
| 乙 | 1 | 必抄 | 多出来 |

### T-10 表头和分隔行对不上
标签：必抄

| 名 | 标签 |
|---|
| 甲 | 可删 |

### T-11 列表里的表格
标签：待定

- 一条

  | 名 | 标签 |
  |---|---|
  | 甲 | 必抄 |

#### T-11e1 例题里的表格不算

| 名 | 标签 |
|---|---|
| 甲 | 可删 |

### T-12 写错的标签
标签：重要

| 名 | 标签 |
|---|---|
| 甲 | |
"""
EDGE_ROWS = {
    "T-02": [[5, MUST, True], [6, DROP, False]],
    "T-03": [[5, TODO, False], [6, MUST, True], [7, DROP, True]],      # 「重要」不是标签：跟着条目
    "T-04": [[9, MUST, False], [10, MUST, False]],                     # 紧接在表格后面的一行字，页面也排成表格的一行
    "T-05": [[4, TODO, False], [5, MUST, True]],                       # 条目没写标签：算待定
    "T-06": [[5, DROP, False], [6, TODO, True]],
    "T-07": [[5, TODO, True]],
    "T-08": [[5, DROP, True], [6, TODO, False]],                       # 两格都叫「标签」：认后面那一格
    "T-09": [[5, DROP, False], [6, MUST, True]],
    "T-11": [[7, MUST, True]],
    "T-12": [[5, TODO, False]],
}

# 表格挨着别的东西：中间不空行的时候，哪里算表格、到哪一行为止，要和页面排出来的一样
EDGE2 = r"""# 边角二

## U · 表格挨着别的东西

### U-01 表格后面紧跟着注释
标签：必抄

| 名 | 标签 |
|---|---|
| 甲 | 可删 |
<!-- 注释不是表格的一行 -->
| 乙 | 待定 |

### U-02 表格后面紧跟着公式
标签：可删

| 名 | 标签 |
|---|---|
| 甲 | |
$$
a \mid b
$$
| 名 | 标签 |
|---|---|
| 乙 | 必抄 |

### U-03 紧接在列表那句话后面
标签：待定

- 一条
| 名 | 标签 |
|---|---|
| 甲 | 必抄 |

### U-04 列表里的表格，后面的行没缩进
标签：必抄

- 一条

  | 名 | 标签 |
  |---|---|
  | 甲 | 可删 |
| 乙 | 待定 |

| 名 | 标签 |
|---|---|
| 丙 | |

### U-05 引用里的表格，后面的行没写大于号
标签：可删

> | 名 | 标签 |
> |---|---|
> | 甲 | 必抄 |
| 乙 | 待定 |

### U-06 紧接在引用那句话后面
标签：待定

> 先有一句
| 名 | 标签 |
|---|---|
| 甲 | 必抄 |

### U-07 列表里的地址后面
标签：必抄

- 一条

  [甲]: https://example.com
| 名 | 标签 |
|---|---|
| 乙 | 可删 |

### U-08 一句话后面不空行
标签：必抄

先有一句
| 名 | 标签 |
|---|---|
| 甲 | |

### U-09 只有一格
标签：可删

| 标签 |
|---|
必抄
| |

### U-10 列表的下一项里有竖线
标签：待定

- 一条
- 名 | 标签
--- | ---
甲 | 必抄

### U-11 表头前面有个减号
标签：待定

- 名 | 标签
--- | ---
甲 | 必抄

### U-12 引用后面紧跟着公式
标签：必抄

> 提示
$$
a \mid b
$$
| 名 | 标签 |
|---|---|
| 甲 | |

### U-13 HTML 块里的不算
标签：必抄

<div>
| 名 | 标签 |
|---|---|
| 甲 | 可删 |
</div>

| 名 | 标签 |
|---|---|
| 乙 | |

### U-14 只有记号的列表条目
标签：待定

-

    | 名 | 标签 |
    |---|---|
    | 甲 | 必抄 |

### U-15 引用里底下画了线的标题后面
标签：待定

> 小标题
> ===
| 名 | 标签 |
|---|---|
| 甲 | 必抄 |

### U-16 表头没缩进，分隔行缩进了
标签：待定

- 一条
| 名 | 标签 |
  |---|---|
  | 甲 | 可删 |
"""
EDGE2_ROWS = {
    "U-01": [[5, DROP, True]],                                         # 注释把表格截断了，后面那一行只是一句话
    "U-02": [[5, DROP, False], [11, MUST, True]],                      # 公式块把表格截断了，后面是另一张表
    "U-04": [[7, DROP, True], [12, MUST, False]],                      # U-03：没缩进的那几行是列表那句话的续行，不是表格
    "U-05": [[5, MUST, True]],
    "U-07": [[8, DROP, True]],                                         # U-06：没写 > 的那几行是引用那句话的续行
    "U-08": [[6, MUST, False]],
    "U-09": [[5, MUST, True], [6, DROP, False]],
    "U-11": [[5, MUST, True]],                                         # U-10：是同一个列表的下一项，不是表头
    "U-12": [[9, MUST, False]],
    "U-13": [[11, MUST, False]],                                       # U-14：记号后面空一行，这一条就完了，后面缩进四格的是代码
    "U-15": [[7, MUST, True]],                                         # 画了线的是标题，不是一句话：后面没写 > 的不是它的续行
    "U-16": [[6, DROP, True]],                                         # 分隔行缩进够了：表格打断列表那句话，自己成一张表
}

# 页面上有标签按钮的行，表格这样写的也要改得了（1.2 只改得了两头有竖线、「标签」只有一格的）
WAYS = """# 写法

## W · 表格的各种写法

### W-01 两头没有竖线
标签：待定

名 | 标签
--- | ---
甲 | 必抄
乙 |
丙

### W-02 两格都叫标签
标签：待定

| 标签 | 名 | 标签 |
|---|---|---|
| 必抄 | 甲 | 可删 |
| 可删 | 乙 | |

### W-03 格子不够
标签：可删

| 名 | 值 | 标签 |
|---|---|---|
| 甲 |
| 乙 | 1
丙

### W-04 只有一格
标签：必抄

| 标签 |
|---|
可删
| |

### W-05 引用里，标签在第一格
标签：待定

> 标签 | 名
> --- | ---
> 必抄 | 甲
> | | 乙 |

### W-06 列表里
标签：必抄

1. 一条

   名 | 标签
   :-- | :-:
   甲 | 可删
   乙 $P(a\\|b)$ |
"""


def random_items(seed: int, n: int) -> list[str]:
    """随机拼出来的条目：各种写法的表格，放在引用、列表里，前后挨着公式、代码、HTML、地址、没缩进够的行。只为了和页面对一遍。"""
    rnd = random.Random(seed)
    labs = ["", "", "", MUST, TODO, DROP, "重要", f" {MUST} ", f"**{MUST}**", f"{MUST}。"]
    txt = ["甲", "乙 丙", "$a\\|b$", "`x|y`", "a\\|b", "", "1", "x < y", "*斜*", "- 减", "> 大", "1. 一", "# 井", "$$", "<b>粗</b>"]
    heads = [["名称", "标签"], ["名称", "公式", "标签"], ["名称", "标签", "备注"], ["名称", "值"], ["标签", "名称", "标签"], ["标签"], ["名称", " 标签 "], ["名称", "**标签**"], ["名称", "标签："]]
    other = ["一段话。", "带竖线的一句 a | b。", "- 列表", "- 列表 | 带竖线", "-", "* 星", "+ 加", "1. 第一", "2. 第二", "3) 第三", "> 引用", ">", "> > 两层", "```", "~~~", "```py", "````", "---", "***", "- - -", "--", "===",
             "=", "    缩进的代码", "<div>", "</div>", "<!-- 注 -->", "<!--", "-->", "<span>行内</span>", "<br>", "<pre>", "</pre>", "<?x", "?>", "$$", "$$ a $$", "$$ a", "b $$ 尾", "# 标题不会在这里", "[a]: b",
             "a | b", "| 单独一行 |", "|---|---|", "名 | 标签", "\\| 转义", "\t制表", "字  ", "<table>", "<details>", "</details>",
             "\u3000", "\u00a0", "\u3000\u3000字", "```\u3000", "- \u3000", "[a]: b\u3000"]
    pre = ["", "", "", "", " ", "  ", "   ", "    ", "> ", ">", "> > ", "  > ", "- ", "1. ", "  - ", ">  ", "\t", "> - ", "- > ", "      ", "     "]

    def table():
        head = rnd.choice(heads)
        k, edge = len(head), rnd.random() < .7
        fmt = lambda cells, e: ("| " + " | ".join(cells) + " |") if e else " | ".join(cells)      # noqa: E731
        bar = "|" if edge or k == 1 else ""
        out = [fmt(head, edge or k == 1), bar + "|".join(rnd.choice(["---", ":--", "--:", ":-:", "-"]) for _ in range(k if rnd.random() < .95 else k + rnd.choice([-1, 1]))) + bar]
        for _ in range(rnd.randint(0, 4)):
            m = k if rnd.random() < .8 else max(1, k + rnd.choice([-1, -1, 1]))
            cells = [rnd.choice(txt) for _ in range(m)]
            for j, h in enumerate(head):
                if h.strip(" *：") == "标签" and j < m:
                    cells[j] = rnd.choice(labs)
            out.append(fmt(cells, edge if rnd.random() < .85 else not edge))
        return out

    def body():
        out = []
        for _ in range(rnd.randint(1, 6)):
            if rnd.random() < .5:
                t, p = table(), rnd.choice(pre)
                if p.strip() in ("-", "1.", "> -", "- >"):
                    cont = " " * len(p) if ">" not in p else ">   " if p.startswith(">") else "  > "
                    t = [p + t[0]] + [cont + x for x in t[1:]] if rnd.random() < .4 else [p + "一项"] + ([""] if rnd.random() < .6 and ">" not in p else []) + [cont + x for x in t]
                else:
                    t = [p + x for x in t]
                if rnd.random() < .15 and len(t) > 2:              # 把某一行前面的东西换掉：没缩进够、少了 >
                    j = rnd.randrange(len(t))
                    t[j] = rnd.choice(pre) + t[j].lstrip(" >-")
                out += t
            else:
                out.append(rnd.choice(pre) + rnd.choice(other))
            if rnd.random() < .45:
                out.append(rnd.choice(["", "", "", ">", "  ", "\t", "\u3000", "\u00a0", " \u3000 ", "> \u3000"]))
        return out

    out = []
    for i in range(n):
        lab = rnd.choice([f"标签：{MUST}", f"标签：{TODO}", f"标签：{DROP}", "", "标签：重要", "标签："])
        out.append("\n".join([f"### {chr(65 + i // 99)}-{i % 99 + 1:02d} 条目"] + ([lab] if lab else []) + ([""] if rnd.random() < .7 else []) + body()) + "\n")
    return out


# 用页面那一份 render.js 排版，报出每条里带标签的行（第几行、哪个标签），再让 keep 说每个标签留下几条、几行
PAGE = r"""
const path = require('path'), S = process.argv[1];
const R = require(path.join(S, 'render.js')).make(require(path.join(S, 'markdown-it/markdown-it.umd.min.js')), require(path.join(S, 'katex/katex.min.js')));
const parts = JSON.parse(require('fs').readFileSync(0, 'utf8')), rows = {}, out = { rows, by: {} };
for (const p of parts) if (R.isItem(p)) {
  const body = R.part(p.raw, { level: p.level, label: R.own(p) }).body, rs = [];
  for (const m of body.matchAll(/<tr([^>]*)>/g)) { const lab = / data-lab="([^"]*)"/.exec(m[1]), l = / data-l="(\d+)/.exec(m[1]); if (lab) rs.push([l ? +l[1] : -1, lab[1]]); }
  if (rs.length) rows[p.key] = rs;
}
for (const l of R.LABELS) {
  const k = R.keep(parts, l, p => (rows[p.key] || []).map(r => r[1]));
  out.by[l] = { items: parts.filter(p => R.isItem(p) && R.own(p) === l).length, rows: Object.values(rows).flat().filter(r => k.row(r[1])).length, shown: k.items.size };
}
console.log(JSON.stringify(out));
"""


def counts(text: str) -> dict:
    return ops.label_counts(core.split(text))


class Counts(unittest.TestCase):
    def test_samples(self):
        c = counts(sample("sample.md"))
        self.assertEqual((c["items"], c["rows"], c["rows_own"], c["shown"]), (n3(2, 1, 1), n3(2, 0, 1), n3(0, 0, 1), n3(2, 1, 2)))
        self.assertEqual([(g["code"], g["depth"], g["items"]) for g in c["groups"]], [("L", 0, n3(1, 1, 1)), ("P", 0, n3(1, 0, 0))])
        self.assertEqual(c["row_labels"], {"L-01": [[7, MUST, False], [8, MUST, False], [9, DROP, True]]})      # 两行没写：跟着条目的必抄
        c = counts(sample("sample5.md"))
        self.assertEqual((c["items"], c["rows"], c["rows_own"], c["shown"]), (n3(1, 4, 0), n3(1, 0, 1), n3(0, 0, 1), n3(1, 4, 1)))
        self.assertEqual([(g["code"], g["depth"], g["items"]) for g in c["groups"]],      # D4 下面只有题目，没有条目：不列；知识点、易错这些分类不是题型
                         [("A", 0, n3(0, 1, 0)), ("A1", 1, n3(0, 1, 0)), ("D", 0, n3(1, 1, 0)), ("D5", 1, n3(1, 1, 0)), ("E", 0, n3(0, 2, 0)), ("E1", 1, n3(0, 2, 0))])
        c = counts(sample("wide.md"))
        self.assertEqual((c["items"], c["rows"], c["rows_own"], c["shown"]), (n3(2, 1, 1), n3(1, 2, 1), n3(0, 2, 0), n3(2, 3, 1)))
        c = counts(sample("hostile.md"))
        self.assertEqual((c["items"], c["rows"], c["rows_own"], c["shown"]), (n3(3, 2, 1), n3(1, 0, 1), n3(1, 0, 1), n3(3, 2, 2)))
        self.assertEqual([(g["code"], g["items"]) for g in c["groups"]], [("L", n3(1, 1, 0)), ("M", n3(1, 1, 1)), ("N", n3(1, 0, 0))])

    def test_every_item_counted_once(self):
        for f in SAMPLES:
            parts = core.split(sample(f))
            c = ops.label_counts(parts)
            items = [p for p in parts if core.is_item(p)]
            self.assertEqual(sum(c["items"].values()), len(items), f)
            self.assertEqual(sum(sum(g["items"].values()) for g in c["groups"] if g["depth"] == 0), len(items), f)      # 模块加起来就是全部
            for l in LABELS:
                self.assertLessEqual(c["rows_own"][l], c["rows"][l], f)
                self.assertGreaterEqual(c["shown"][l], 0, f)

    def test_tables_the_hard_way(self):
        c = counts(EDGE)
        self.assertEqual(c["row_labels"], EDGE_ROWS)
        self.assertEqual((c["items"], c["rows"], c["rows_own"], c["shown"]), (n3(4, 5, 3), n3(7, 6, 5), n3(5, 2, 2), n3(8, 6, 5)))
        self.assertEqual([(g["code"], g["items"]) for g in c["groups"]], [("T", n3(4, 5, 3))])

    def test_tables_next_to_other_blocks(self):
        c = counts(EDGE2)
        self.assertEqual(c["row_labels"], EDGE2_ROWS)
        self.assertEqual((c["items"], c["rows"], c["rows_own"]), (n3(6, 7, 3), n3(9, 0, 6), n3(5, 0, 4)))

    def test_plain_notes_have_no_groups_inside_items(self):
        c = counts("# 名字\n\n## L · 甲\n\n### L-01 一\n标签：必抄\n\n#### 说明\n\n字\n\n#### L-01e1 例\n\n##### 解答\n\n字\n\n## 空的模块\n\n字\n")
        self.assertEqual([(g["title"], g["depth"], g["items"]) for g in c["groups"]], [("L · 甲", 0, n3(1, 0, 0))])
        c = counts("## L · 甲\n\n### L-01 一\n标签：可删\n\n## P · 乙\n\n### P-01 二\n")      # 没有全文的名字：最大的标题就是模块
        self.assertEqual([(g["code"], g["items"]) for g in c["groups"]], [("L", n3(0, 0, 1)), ("P", n3(0, 1, 0))])


class Rule(Base):
    """数的时候跟着标签的规矩走：改了条目，没写标签的行跟着变；一次改一条，每一次都能撤销。"""

    def c(self):
        return self.v()["counts"]

    def test_rows_follow_their_item(self):
        self.assertEqual((self.c()["items"], self.c()["rows"], self.c()["rows_own"]), (n3(1, 1, 1), n3(2, 0, 1), n3(0, 0, 1)))
        ops.set_label(self.d, "L-01", TODO)
        self.assertEqual((self.c()["items"], self.c()["rows"], self.c()["rows_own"], self.c()["shown"]), (n3(0, 2, 1), n3(0, 2, 1), n3(0, 0, 1), n3(0, 2, 2)))
        row = self.c()["row_labels"]["L-01"][0][0]
        ops.set_label(self.d, "L-01", MUST, row=row)
        self.assertEqual((self.c()["rows"], self.c()["rows_own"], self.c()["shown"]), (n3(1, 1, 1), n3(1, 0, 1), n3(1, 2, 2)))
        ops.set_label(self.d, "L-01", "", row=row)                    # 跟着条目走
        self.assertEqual((self.c()["rows"], self.c()["rows_own"]), (n3(0, 2, 1), n3(0, 0, 1)))

    def test_view_carries_the_counts(self):
        v = self.v()
        self.assertEqual(v["counts"], ops.label_counts(ops.load(self.d)["parts"]))
        json.dumps(v["counts"])                                        # 送得出去
        p = self.dir / "plain.md"
        p.write_text("# 笔记\n\n## 一\n\n字\n", encoding="utf-8")
        self.assertIsNone(ops.view(Doc(p))["counts"])                  # 普通的 MD 没有标签可数
        self.assertEqual(self.text(), SHEET)                          # 数一数不动文件

    def test_each_decision_is_one_step_that_can_be_undone(self):
        ops.set_label(self.d, "L-02", MUST)
        v = self.v()
        self.assertEqual((v["counts"]["items"], v["undo"]), (n3(2, 0, 1), "改标签"))
        ops.set_label(self.d, "L-03", TODO)
        self.assertEqual(self.c()["items"], n3(2, 1, 0))
        ops.undo(self.d, self.v()["undo_id"])                         # 只撤销最后那一次
        self.assertEqual(self.c()["items"], n3(2, 0, 1))
        ops.undo(self.d, self.v()["undo_id"])
        self.assertEqual((self.c()["items"], self.text()), (n3(1, 1, 1), SHEET))

    def test_a_proposal_stays_a_proposal(self):
        a = ops.suggest_label(self.d, "claude", "L-02", MUST, "考试常考")["id"]
        b = ops.suggest_label(self.d, "claude", "L-03", MUST, "也常考")["id"]
        self.assertEqual((self.c()["items"], self.text()), (n3(1, 1, 1), SHEET))      # 提了建议，数不变，文件不变
        ops.decide(self.d, a, True)
        v = self.v()
        self.assertEqual((v["counts"]["items"], [s["id"] for s in v["suggestions"]]), (n3(2, 0, 1), [b]))      # 接受一条，另一条还等着
        ops.undo(self.d, v["undo_id"])
        self.assertEqual((self.c()["items"], sorted(s["id"] for s in self.v()["suggestions"]), self.text()), (n3(1, 1, 1), sorted([a, b]), SHEET))
        ops.decide(self.d, b, False, "")
        self.assertEqual((self.c()["items"], [s["id"] for s in self.v()["suggestions"]], self.text()), (n3(1, 1, 1), [a], SHEET))

    def test_no_way_to_accept_several_at_once(self):
        a = ops.suggest_label(self.d, "claude", "L-02", MUST, "一")["id"]
        b = ops.suggest_label(self.d, "claude", "L-03", MUST, "二")["id"]
        decide = srv.ACTIONS["/api/decide"]
        for to in ([a, b], "all", "*", "", None, {"id": a}):
            with self.assertRaises((NoteError, KeyError, TypeError), msg=repr(to)):
                decide(self.d, {"to": to, "ok": True})
        with self.assertRaises((NoteError, KeyError, TypeError)):
            decide(self.d, {"ok": True})
        self.assertEqual((sorted(s["id"] for s in self.v()["suggestions"]), self.text()), (sorted([a, b]), SHEET))
        # 认可外部版本只处理磁盘上已有的文字，不能拿它替用户批准建议。
        self.assertEqual([k for k in srv.ACTIONS if re.search(r"accept|decide|label", k)],
                         ["/api/accept-current", "/api/decide", "/api/label"])
        with self.assertRaises(NoteError):
            srv.ACTIONS["/api/accept-current"](self.d, {"to": [a, b], "ok": True})
        self.assertEqual((sorted(s["id"] for s in self.v()["suggestions"]), self.text()), (sorted([a, b]), SHEET))
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for word in ("全部接受", "都接受", "接受全部", "一键"):
            self.assertNotIn(word, app)
        from tests.test_contract import subcommands
        names = set(subcommands())
        self.assertIn("labels", names)
        self.assertFalse(names & {"accept", "decide", "approve", "apply"}, names)      # 命令行只能提建议，不能替用户接受
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "labels", "--help"], capture_output=True, text=True)
        self.assertEqual(set(re.findall(r"(?<![\w-])--[a-z-]+", r.stdout)), {"--help", "--json"})

    @unittest.skipUnless(oldreader.old_code(), "没有 git 或者没有 v1.2 这个标签")
    def test_old_version_still_reads_after_a_review(self):
        """过标签不写新种类的记录：改标签、接受、退回以后，1.2 版照样读得了。"""
        a = ops.suggest_label(self.d, "claude", "L-02", MUST, "一")["id"]
        b = ops.suggest_label(self.d, "claude", "L-03", TODO, "二")["id"]
        ops.decide(self.d, a, True)
        ops.decide(self.d, b, False, "")
        ops.set_label(self.d, "L-03", MUST)
        self.v()
        data = os.environ["MDNOTE_DATA"]
        for cmd in (("check", str(self.p)), ("show", str(self.p), "L-02"), ("todo", str(self.p))):
            rc, out = oldreader.run(oldreader.old_code(), data, *cmd)
            self.assertEqual(rc, 0, out)
        self.assertIn("标签：必抄", oldreader.run(oldreader.old_code(), data, "show", str(self.p), "L-03")[1])


class Rows(Base):
    """页面上有标签按钮的行，表格不管怎么写都改得了；改完页面和服务数的还是一样。"""

    def sheet(self, text):
        self.p = self.dir / "另一张.md"
        self.p.write_text(text, encoding="utf-8")
        self.d = Doc(self.p)
        ops.UNDO.clear()
        return self.v()

    def rows(self, key):
        return self.v()["counts"]["row_labels"].get(key, [])

    def test_every_row_the_page_offers_can_be_set(self):
        own = {p["key"]: p["label"] for p in self.sheet(WAYS)["parts"] if p["id"]}
        before = {k: self.rows(k) for k in own}
        self.assertEqual({k: len(v) for k, v in before.items()}, {"W-01": 3, "W-02": 2, "W-03": 3, "W-04": 2, "W-05": 2, "W-06": 2})
        page = Page("page")
        for key, rows in before.items():
            for n, _, _ in rows:
                for value in (MUST, DROP, TODO, ""):
                    ops.set_label(self.d, key, value, row=n)
                    want = [[k, (value or own[key]) if k == n else l, bool(value) if k == n else m] for k, l, m in self.rows(key)]
                    self.assertEqual(self.rows(key), want, f"{key} 第 {n} 行 {value!r}")
                    self.assertEqual([r[0] for r in self.rows(key)], [r[0] for r in rows], f"{key} 第 {n} 行 {value!r}：表格的行数变了")
                    self.assertEqual(self.rows(key)[[r[0] for r in rows].index(n)][1:], [value or own[key], bool(value)], f"{key} 第 {n} 行 {value!r}")
                    if shutil.which("node"):
                        page.same(f"{key} 第 {n} 行 {value!r}", self.text())      # 页面排出来的也是这样
                steps = 0
                while (u := self.v()["undo_id"]):                     # 每一次都是能撤销的一步：这一行的几步撤销完，回到原样
                    ops.undo(self.d, u)
                    steps += 1
                self.assertEqual((self.text(), steps > 2), (WAYS, True), f"{key} 第 {n} 行")

    def test_what_gets_written(self):
        self.sheet(WAYS)
        line = lambda key, n: self.part(key)["raw"].split("\n")[n]      # noqa: E731
        ops.set_label(self.d, "W-01", DROP, row=6)                    # 最后一格后面没有竖线：不添
        self.assertEqual(line("W-01", 6), "乙 | 可删")
        ops.set_label(self.d, "W-01", MUST, row=7)                    # 这一行只有一格：补上「标签」那一格
        self.assertEqual(line("W-01", 7), "丙 | 必抄")
        ops.set_label(self.d, "W-02", MUST, row=6)                    # 两格都叫「标签」：改页面认的后面那一格，前面那一格不动
        self.assertEqual(line("W-02", 6), "| 可删 | 乙 | 必抄 |")
        ops.set_label(self.d, "W-03", TODO, row=5)                    # 格子不够：补到「标签」那一格
        self.assertEqual(line("W-03", 5), "| 甲 | | 待定 |")
        ops.set_label(self.d, "W-03", "", row=6)                      # 本来就没有这一格，又是清空：不动
        self.assertEqual(line("W-03", 6), "| 乙 | 1")
        ops.set_label(self.d, "W-04", "", row=5)                      # 只有一格、没写竖线：清空以后留一个空格子，不然成了空行，表格就断了
        self.assertEqual(line("W-04", 5), "|  |")
        ops.set_label(self.d, "W-05", "", row=5)                      # 清空第一格：前面补一条竖线，不然「甲」会挪到「标签」那一格去
        self.assertEqual(line("W-05", 5), "> |  | 甲")
        ops.set_label(self.d, "W-06", DROP, row=8)                    # 公式里的 \\| 不是分隔
        self.assertEqual(line("W-06", 8), "   乙 $P(a\\|b)$ | 可删")

    def test_ordinary_tables_are_written_as_before(self):
        """两头有竖线的表格：改出来的字和 1.2 一个字不差。下面那两行就是 1.2 的写法。"""
        n = 0
        for text in [sample(f) for f in SAMPLES] + [SHEET, EDGE]:
            for p in core.split(text):
                lines = p["raw"].split("\n")
                for k, line in enumerate(lines):
                    col = ops.label_column(p["raw"], k)
                    bars = [m.start() for m in re.finditer(r"(?<!\\)\|", line)]
                    cells = [(a + 1, b) for a, b in zip(bars, bars[1:])]
                    if col < 0 or col >= len(cells) or not line.lstrip(" >").startswith("|") or not line.rstrip().endswith("|"):
                        continue
                    self.assertEqual(ops.row_cells(line), cells, line)
                    for value in (*LABELS, ""):
                        a, b = cells[col]
                        self.assertEqual(ops.row_with_label(line, col, value), line[:a] + f" {value} " + line[b:], line)
                        n += 1
        self.assertGreater(n, 80)

    def test_rows_that_are_not_rows(self):
        self.sheet(EDGE2)
        for key, n in (("U-01", 7), ("U-03", 6), ("U-05", 6), ("U-06", 6), ("U-10", 6), ("U-13", 6), ("U-14", 7)):
            with self.assertRaises(NoteError, msg=f"{key} {n}") as e:
                ops.set_label(self.d, key, MUST, row=n)
            self.assertIn("这一行没有「标签」这一格", str(e.exception))
        self.assertEqual(self.text(), EDGE2)

    def test_proposals_for_rows_written_any_way(self):
        self.sheet(WAYS)
        s = ops.suggest_label(self.d, "claude", "W-01", MUST, "常考", row="乙")
        self.assertEqual((s["old"], s["new"]), ("乙 |", "乙 | 必抄"))
        s = ops.suggest_label(self.d, "claude", "W-02", DROP, "不考", row="乙")
        self.assertEqual((s["old"], s["new"]), ("| 可删 | 乙 | |", "| 可删 | 乙 | 可删 |"))
        self.assertEqual(self.text(), WAYS)                           # 只是建议
        ops.decide(self.d, s["id"], True)
        self.assertEqual(self.rows("W-02"), [[5, DROP, True], [6, DROP, True]])

    def test_new_content_cannot_bring_its_own_row_labels(self):
        """AI 新加的内容里，表格行的标签一律空着：两头没有竖线的、两格都叫「标签」的、只有一格的，都一样。"""
        self.sheet(SHEET)
        for body in ("名 | 标签\n--- | ---\n甲 | 必抄", "| 标签 | 名 | 标签 |\n|---|---|---|\n| | 甲 | 可删 |", "| 标签 |\n|---|\n必抄", "> 名 | 标签\n> --- | ---\n> 甲 | 可删",
                     "一句话\n名 | 标签\n--- | ---\n甲 | 必抄"):
            with self.assertRaises(NoteError, msg=body) as e:
                ops.add(self.d, "claude", "item", "L", "新的一条", body)
            self.assertIn("先不要写标签", str(e.exception))
        self.assertEqual(self.text(), SHEET)
        ops.add(self.d, "claude", "item", "L", "新的一条", "名 | 标签\n--- | ---\n甲 |\n乙 | 待定\n\n```\n| 名 | 标签 |\n|---|---|\n| 丙 | 必抄 |\n```")      # 空着、待定、代码块里的：可以

    def test_new_content_cannot_bring_numbered_items(self):
        """夹在内容里的带编号的小标题会变成真的条目：标签和编号就都不是用户和工具定的了。写没写标签都不收；不带编号的小标题照常。"""
        self.sheet(SHEET)
        for body in ("字\n\n###### L-07 夹带\n标签：必抄\n\n别的", "字\n\n###### L-07 夹带\n\n别的"):
            for kind, unit in (("item", "L"), ("example", "L-02")):
                with self.assertRaises(NoteError, msg=body) as e:
                    ops.add(self.d, "claude", kind, unit, "新的一条", body)
                self.assertIn("L-07", str(e.exception))
        with self.assertRaises(NoteError):
            ops.add(self.d, "claude", "item", "L", "新的一条", "---\na: b\n---\n\n#### L-07 夹带\n标签：必抄")      # 开头像文件信息，也藏不住
        ops.add(self.d, "claude", "item", "L", "新的一条", "字\n\n#### 小标题\n\n别的")
        approve_all(self.d)
        self.assertEqual([(p["id"], p["label"]) for p in self.v()["parts"] if core.is_item(p)], [("L-01", MUST), ("L-02", TODO), ("L-03", DROP), ("L-04", TODO)])

    def test_bare_bar_in_a_formula_stops_the_label(self):
        """公式里没转义的 | 把格子切断了：「标签」那一格其实是别的东西，提建议和直接改都不动它。"""
        text = ("# 小抄\n\n## L · 逻辑\n\n### L-01 一\n标签：待定\n\n| 名称 | 公式 | 标签 |\n|---|---|---|\n| 条件概率 | $P(a|b)$ | |\n| $P(c|d)$ | | |\n| 丙 | 1 | 重要 |\n| 丁 $P(a\\|b)$ | 2 | |\n\n"
                "### L-02 二\n标签：待定\n\n名称 | 公式 | 标签\n---|---|---\n$P(c|d)$ | | \n")
        self.sheet(text)
        for key, n, row, say in (("L-01", 5, "条件概率", "\\mid"), ("L-01", 6, "$P(c|d)$", "\\mid"), ("L-01", 7, "丙", "重要"), ("L-02", 5, "$P(c|d)$", "\\mid")):
            for f in (lambda: ops.suggest_label(self.d, "claude", key, MUST, "常考", row=row), lambda: ops.set_label(self.d, key, MUST, row=n)):
                with self.assertRaises(NoteError, msg=row) as e:
                    f()
                self.assertIn(say, str(e.exception))
        self.assertEqual(self.text(), text)
        self.assertEqual(self.d.events()[0], [])
        s = ops.suggest_label(self.d, "claude", "L-01", MUST, "常考", row="丁")      # 写成 \\| 的不受影响
        ops.decide(self.d, s["id"], True)
        self.assertIn("| 丁 $P(a\\|b)$ | 2 | 必抄 |", self.text())


class Command(Base):
    def run_cli(self, *a):
        return subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "labels", *a], capture_output=True, text=True, env={**os.environ, "MDNOTE_BY": ""})

    def test_labels(self):
        r = self.run_cli(str(self.p))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "条目一共 3 条：必抄 1，待定 1，可删 1",
            "表格里能单独带标签的行一共 3 行：必抄 2，待定 0，可删 1。其中自己写了标签的 1 行，别的跟着条目",
            "按标签看时显示的条数：必抄 1，待定 1，可删 2。条目里有一行是这个标签，整条就显示",
            "",
            "每个模块和题型里的条目：",
            "L · Logic：必抄 1，待定 1，可删 1",
        ])
        j = json.loads(self.run_cli("--json", str(self.p)).stdout)
        self.assertEqual({k: j[k] for k in j if k != "total"}, ops.label_counts(ops.load(self.d)["parts"]))
        self.assertEqual((j["total"], self.text()), (3, SHEET))

    def test_labels_on_a_deep_sheet(self):
        p = self.dir / "五级.md"
        p.write_text(sample("sample5.md"), encoding="utf-8")
        out = self.run_cli(str(p)).stdout
        self.assertIn("D · 逻辑：必抄 1，待定 1，可删 0\n  D5 · 英文句子写成 FOL：必抄 1，待定 1，可删 0\n", out)      # 题型缩进在模块下面
        self.assertNotIn("D4", out)

    def test_labels_on_plain_notes(self):
        p = self.dir / "plain.md"
        p.write_text("# 笔记\n\n## 一\n\n字\n", encoding="utf-8")
        r = self.run_cli(str(p))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("没有标签可数", r.stderr)


@unittest.skipUnless(shutil.which("node"), "没有 node")
class Page(unittest.TestCase):
    """页面按标签看时留下几条、几行（static/render.js 的 keep，加上排版时给每一行定的标签），和服务数的一样。
    留下什么的规矩只写在 render.js 里；服务只报数。两边哪天不一样了，这里先知道。真页面上再对一遍，在 tests/e2e.mjs 的第 15 组。"""

    def page(self, text: str) -> tuple[dict, dict]:
        parts = core.split(text)
        view = [{k: p.get(k) for k in ("key", "id", "level", "title", "raw")} | {"label": core.label_of(p["raw"])[0]} for p in parts]
        r = subprocess.run(["node", "-e", PAGE, str(ROOT / "static")], input=json.dumps(view), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return ops.label_counts(parts), json.loads(r.stdout)

    def same(self, name: str, text: str):
        c, page = self.page(text)
        self.assertEqual({k: [[n, l] for n, l, _ in v] for k, v in c["row_labels"].items()}, page["rows"], name)      # 哪几行、各是哪个标签
        for l in LABELS:
            self.assertEqual({"items": c["items"][l], "rows": c["rows"][l], "shown": c["shown"][l]}, page["by"][l], f"{name} {l}")

    def test_samples(self):
        for f in SAMPLES:
            self.same(f, sample(f))

    def test_hard_tables(self):
        self.same("EDGE", EDGE)
        self.same("EDGE2", EDGE2)
        self.same("WAYS", WAYS)
        self.same("SHEET", SHEET)

    def test_lines_with_only_a_wide_space(self):
        """只有全角空格（或不换行空格）的一行：排版时是一行字，不是空行，列表和引用不在这里断开。"""
        for w in ("\u3000", "\u00a0"):
            a = f"## A · x\n\n### A-01 一\n标签：待定\n\n1. | 名称 | 标签 |\n   |---|---|\n{w}\n   | 甲 | 乙 |\n | 名称 | 标签 |\n |---|---|\n | 丙 | |\n"
            b = f"## A · x\n\n### A-01 一\n标签：待定\n\n- 一条\n{w}\n| 名 | 标签 |\n|---|---|\n| 甲 | |\n"
            c = f"## A · x\n\n### A-01 一\n标签：待定\n\n| 名 | 标签 |\n|---|---|\n| 甲 | |\n{w}\n| 乙 | |\n"
            for name, t, n in (("a", a, 1), ("b", b, 0), ("c", c, 1)):
                self.same(name, t)
                self.assertEqual(len(counts(t)["row_labels"].get("A-01", [])), n, name)

    def test_random_tables(self):
        """随机拼出来的 1500 条：哪几行算表格的行、各是哪个标签，服务和页面一条一条对。种子是定死的，每次跑的都是同一批。"""
        parts = [next(p for p in core.split(raw) if core.is_item(p)) for raw in random_items(20261, 1500)]      # 一条一条切：有的条目里代码块没有收尾
        self.assertEqual(len({p["key"] for p in parts}), 1500)
        view = [{k: p.get(k) for k in ("key", "id", "level", "title", "raw")} | {"label": core.label_of(p["raw"])[0]} for p in parts]
        r = subprocess.run(["node", "-e", PAGE, str(ROOT / "static")], input=json.dumps(view), capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        page, n = json.loads(r.stdout)["rows"], 0
        for p in parts:
            lab = core.label_of(p["raw"])[0]
            mine = [[k, l] for k, l, _ in ops.label_rows(p["raw"], lab if lab in LABELS else TODO)]
            self.assertEqual(mine, page.get(p["key"], []), p["raw"])
            n += len(mine)
        self.assertGreater(n, 1500)                                    # 真的对了不少行，不是两边都空着

    def test_after_changes(self):
        with tempfile.TemporaryDirectory() as t:
            os.environ["MDNOTE_DATA"] = t + "/data"
            p = Path(t, "s.md")
            p.write_text(sample("sample.md"), encoding="utf-8")
            d = Doc(p)
            ops.UNDO.clear()
            ops.begin(d)
            for unit, value, row in (("L-01", TODO, None), ("L-01", MUST, 7), ("L-02", DROP, None), ("L-01", "", 9), ("P-01", TODO, None)):
                ops.set_label(d, unit, value, row=row)
                self.same(f"{unit} {value} {row}", p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
