"""MD 批注 · 表格、行标签与数量。"""
from __future__ import annotations

import functools
import re
import mdnote_core as core
from mdnote_core import (LABELS, NoteError, label_of)


def _bars(raw: str, old: str = "") -> str:
    """表格行里，公式中的 | 会把表格切断，换成等价的 \\mid。代码块和原来就有的行不动。"""
    out, keep, fence = [], set(old.split("\n")) if old else set(), None
    for line in raw.split("\n"):
        f = core.FENCE.match(line)
        if fence:
            if f and f[1][0] == fence[0] and len(f[1]) >= len(fence) and not f[2].strip():
                fence = None
        elif f and not (f[1][0] == "`" and "`" in f[2]):
            fence = f[1]
        elif line not in keep and re.match(r"\s*(?:>\s*)*\|", line):
            line = re.sub(r"(?<!\\)\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\d)", lambda m: "$" + re.sub(r"(?<!\\)\|", r"\\mid ", m[1]) + "$", line)
        out.append(line)
    return "\n".join(out)


def apply_old_new(raw: str, old: str, new: str) -> str:
    h = core.find_all(raw, old)
    if len(h) != 1:
        raise NoteError("原文已变，请让它重新提" if not h else "这句话在这一段里出现了不止一次，请让它写得更具体", 409, code="gone")
    s, e = h[0], h[0] + len(old)
    line = raw[raw.rfind("\n", 0, s) + 1:].split("\n")[0]
    whole = (s == 0 or raw[s - 1] == "\n") and (e == len(raw) or raw[e] == "\n" or old.endswith("\n"))
    if whole and not new and e < len(raw) and raw[e] == "\n" and not old.endswith("\n"):
        e += 1                                                 # 删整行时把换行一起删，免得把表格切成两半
    if "\n" in new and "\n" not in old:
        if re.match(r"\s*(?:>\s*)*\|", line) and not whole:
            raise NoteError("表格的一格里不能换行，所以没有写入", 422)
        q = re.match(r"\s*(?:>\s*)+", line)
        if q and not whole:                                    # 引用里的新行也要留在引用里
            a, *more = new.split("\n")
            new = "\n".join([a] + [x if x.lstrip().startswith(">") else (q[0] + x).rstrip() for x in more])
    return _bars(raw[:s] + new + raw[e:], raw)


def label_line(raw: str, value: str) -> str:
    _, n = label_of(raw)
    lines = raw.split("\n")
    if n > 0:
        lines[n] = f"标签：{value}"
    else:
        lines[1:1] = [f"标签：{value}", ""] if len(lines) > 1 and lines[1].strip() else [f"标签：{value}"]
    return "\n".join(lines)


# ---- 表格里的「标签」那一格 ----
# 哪几行是能单独带标签的表格行、这一行里哪一格是标签：只在这里认一次，数标签、改标签、提标签建议都用这一份。
# 认法照着页面排版用的 markdown-it（加上 static/render.js 里的 $$ 公式块）一行一行来：引用和列表算一层一层的容器，
# 表格可以打断一段话，到空行、标题、列表、引用、横线、代码块、公式块、HTML 块为止；代码块、公式块、HTML 块里面的不算。
# 空行指什么都没有、或者只有空格和制表符的行；只有全角空格的行是一行字（表格里的行例外，见 _table_at）。
# 两边哪天不一样了，tests/test_labels.py 的 Page 先知道（各个样例、特意写的边角、还有随机拼出来的一批）。
_PIPE = re.compile(r"(?<!\\)\|")
_ROW_PREFIX = re.compile(r"\s*(?:>\s*)*")                    # 行首的缩进和引用符号：不算在格子里
_FENCE_AT = re.compile(r"(`{3,}|~{3,})(.*)$")
_HR = re.compile(r"([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_BULLET = re.compile(r"([-+*])(?= |$)")
_ORDERED = re.compile(r"(\d{1,9}[.)])(?= |$)")
_ATX = re.compile(r"#{1,6}(?:[ \t]|$)")
_REF = re.compile(r"""\[(?:\\.|[^\[\]\\])*[^\s\[\]\\](?:\\.|[^\[\]\\])*\]:[ \t]*(?:<[^<>]*>|[^ \t<][^ \t]*)(?:[ \t]+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^()\\])*\)))?[ \t]*$""")      # 写在一行里的「[名字]: 地址」
_HTML_NAMES = ("address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|"
               "footer|form|frame|frameset|h1|h2|h3|h4|h5|h6|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|"
               "p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul")
_HTML = [                                                    # HTML 块的六种开头，和各自到哪里为止（None：到空行为止）。这六种能打断一段话和表格
    (re.compile(r"<(?:script|pre|style|textarea)(?=\s|>|$)", re.I), re.compile(r"</(?:script|pre|style|textarea)>", re.I)),
    (re.compile(r"<!--"), re.compile(r"-->")),
    (re.compile(r"<\?"), re.compile(r"\?>")),
    (re.compile(r"<![A-Za-z]"), re.compile(r">")),
    (re.compile(r"<!\[CDATA\["), re.compile(r"\]\]>")),
    (re.compile(r"</?(?:%s)(?=\s|/?>|$)" % _HTML_NAMES, re.I), None),
]
_HTML_TAG = re.compile(r"(?:<[A-Za-z][A-Za-z0-9\-]*(?:\s+[a-zA-Z_:][a-zA-Z0-9:._-]*(?:\s*=\s*(?:[^\"'=<>`\x00-\x20]+|'[^']*'|\"[^\"]*\"))?)*\s*/?>"
                       r"|</[A-Za-z][A-Za-z0-9\-]*\s*>)\s*$")      # 第七种：一行只有一个标签。只在另起一块时算，打断不了别的


def _ind(s: str) -> int:
    return len(s) - len(s.lstrip(" "))


def _strip(x: str, stack: list, strict: bool) -> tuple[int, str]:
    """去掉这一行前面属于各层容器的部分：（对上了几层，剩下的字）。stack 里 None 是一层引用，(几格, 记号) 是一层列表条目（内容缩进几格）。
    空行算在列表条目里；strict 时不算（公式块、表格里的行要真的缩进够）。引用接着往下写的行，> 前面空几格都行。"""
    pos = 0
    for k, c in enumerate(stack):
        j = pos
        if c is None:
            while x[j:j + 1] == " ":
                j += 1
            if x[j:j + 1] != ">":
                return k, x[pos:]
            pos = j + 2 if x[j + 1:j + 2] == " " else j + 1
        else:
            while j < len(x) and j - pos < c[0] and x[j] == " ":
                j += 1
            if j - pos < c[0] and (strict or x[pos:].strip(" ")):
                return k, x[pos:]
            pos = j
    return len(stack), x[pos:]


def _split(s: str, a: int = 0) -> list[tuple[int, int]]:
    """表格一行里各格的起止位置，从第 a 个字起。和 markdown-it 一样拆：按没有转义的 | 切，两头的竖线可有可无。"""
    end = len(s.rstrip())
    while a < end and s[a].isspace():
        a += 1
    cuts = [m.start() for m in _PIPE.finditer(s, a, end)]
    spans = list(zip([a] + [c + 1 for c in cuts], cuts + [end]))
    if spans and spans[0][0] == spans[0][1]:
        del spans[0]
    if spans and spans[-1][0] == spans[-1][1]:
        del spans[-1]
    return spans


def _fence_end(L: list[str], i: int, stack: list, mark: str) -> int:
    j = i + 1
    while j < len(L):
        m, r = _strip(L[j], stack, False)
        if m < len(stack):
            return j
        s = r.lstrip(" ")
        run = len(s) - len(s.lstrip(mark[0]))
        if _ind(r) < 4 and run >= len(mark) and not s[run:].strip(" "):
            return j + 1
        j += 1
    return j


def _math_end(L: list[str], i: int, stack: list, t: str) -> int:
    """$$ 公式块到哪一行为止（不含）；这里不成公式块就是 0。照 static/render.js 的 math_block。"""
    first = t[2:]
    if first.rstrip().endswith("$$") and len(first.strip()) > 2:
        return 0 if "$$" in first.rstrip()[:-2] else i + 1
    if "$$" in first:
        return 0
    for j in range(i + 1, len(L)):
        m, r = _strip(L[j], stack, True)
        if m < len(stack):
            return 0
        if "$$" in re.sub(r"\\.", "  ", r.lstrip(" ")):
            return j + 1
    return 0


def _html_end(L: list[str], i: int, stack: list, t: str, z) -> int:
    if z is not None and z.search(t):
        return i + 1
    j = i + 1
    while j < len(L):
        m, r = _strip(L[j], stack, z is None)
        if m < len(stack) or (z is None and not r.strip(" ")):
            return j
        if z is not None and z.search(r):
            return j + 1
        j += 1
    return j


def _start(L: list[str], i: int, stack: list, rest: str, mode: str, deep: bool = True):
    """rest（第 i 行去掉容器以后）是不是另起一块。mode：block 另起一块时；para 紧接在一段话后面；lazy 没缩进够、本来可以算上一段话的续行；row 表格里的下一行。
    deep=False：缩进四格以上也照样看（没缩进够的行，在里面那一层看来怎么都不算缩进）。
    返回 None（不是，就是一行字）、("skip", 到哪一行为止)、("one",)、("quote",)、("list", 记号)。"""
    ind = _ind(rest)
    if ind >= 4 and deep:
        return None
    t = rest[ind:]
    if t.startswith("$$"):
        e = _math_end(L, i, stack, t)
        if e:
            return ("skip", e)
    f = _FENCE_AT.match(t)
    if f and not (f[1][0] == "`" and "`" in f[2]):
        return ("skip", _fence_end(L, i, stack, f[1]))
    if t.startswith(">"):
        return ("quote",)
    if _HR.match(t):
        return ("one",)
    lm = _BULLET.match(t) or _ORDERED.match(t)
    if lm and not (mode == "para" and ((lm[1][0].isdigit() and int(lm[1][:-1]) != 1) or not t[lm.end():].strip(" "))):
        return ("list", lm[1])                               # 紧接在一段话后面：编号不从 1 开始的、记号后面没有字的，不另起列表
    if t.startswith("<"):
        for a, z in _HTML:
            if a.match(t):
                return ("skip", _html_end(L, i, stack, t, z))
        if mode == "block" and _HTML_TAG.match(t):
            return ("skip", _html_end(L, i, stack, t, None))
    if _ATX.match(t):
        return ("one",)
    return None


def _table_at(L: list[str], i: int, stack: list, rest: str):
    """第 i 行是不是一张表格的表头：是，返回（「标签」是第几格，没有就 -1；下面各行的行号；表格到哪一行为止）。"""
    if "|" not in rest or i + 1 >= len(L):
        return None
    m, d = _strip(L[i + 1], stack, True)
    d = d.lstrip(" ") if m == len(stack) and _ind(d) < 4 else ""
    if len(d) < 2 or d[0] not in "|-:" or d[1] not in "|-: " or (d[0] == "-" and d[1] == " ") or d.strip("|-: "):
        return None
    cols, n = d.split("|"), 0
    for k, c in enumerate(cols):
        c = c.strip()
        if not c and k in (0, len(cols) - 1):
            continue
        if not re.fullmatch(r":?-+:?", c):
            return None
        n += 1
    head = [rest[a:b].strip() for a, b in _split(rest)]
    if not head or len(head) != n:
        return None
    col = max((k for k, c in enumerate(head) if c == "标签"), default=-1)      # 有两格都叫「标签」：页面认后面那一格
    rows, j = [], i + 2
    while j < len(L):
        m, r = _strip(L[j], stack, True)
        if m < len(stack) or not r.strip() or _ind(r) >= 4 or _start(L, j, stack, r, "row"):
            break
        rows.append(j)
        j += 1
    return col, rows, j


def _breaks(L: list[str], i: int, stack: list, m: int, rest: str) -> bool:
    """第 i 行只对上了前 m 层（没缩进够，或者没写 >），上面是一段话：这一行打断它（True），还是算它的续行。
    有引用的话由引用说了算，从外往里一层一层问，每一层都在它自己外面那一层的位置上看；表格打断不了引用里的话。
    只少了 > 的那一层照实际缩进看（四格以上是续行），别的层看来这一行怎么都不算缩进。"""
    quotes = [k for k in range(m, len(stack)) if stack[k] is None]
    if not quotes:
        return bool(_start(L, i, stack, rest, "lazy", False) or _table_at(L, i, stack, rest))
    return any(_start(L, i, stack[:k], rest, "lazy", k == m) for k in quotes)


_SHUT = 1 << 30          # 只有记号的列表条目，下一行又是空的：这一条到此为止，后面缩进的行不归它（留在 stack 里只为了记着列表还开着）


@functools.lru_cache(maxsize=4096)
def _label_tables(raw: str) -> tuple:
    """一段里带「标签」那一格的表格：((标签是第几格, (表头下面各行在段内是第几行, …)), …)。"""
    L = [x.expandtabs(4) for x in raw.replace("\r", " ").split("\n")]
    lab = label_of(raw)[1]
    if lab > 0 and not "".join(L[1:lab]).strip(" "):          # 它和标题之间有只写着全角空格的行时，页面不把它画成按钮
        L[lab] = ""                                           # 「标签：待定」那一行页面画成标题旁的按钮，排版时它是空行
    out, stack, para, i, bare = [], [], False, 0, 0
    while i < len(L):
        m, rest = _strip(L[i], stack, False)
        if not rest.strip(" "):
            del stack[m:]
            if bare and len(stack) == bare:
                stack[-1] = (_SHUT, stack[-1][1])
            para, i, bare = False, i + 1, 0
            continue
        item, bare = None, 0
        if m < len(stack):
            if para and not _breaks(L, i, stack, m, rest):
                i += 1                                        # 没缩进够、没写 > 的一行字：算上一段话的续行，表格不从这里开始
                continue                                      # （列表里例外：下一行缩进够、又正好是分隔行，表格就打断这段话）
            item = stack[m] and stack[m][1]                   # 退出来的那一层是列表：这一行要是同一种记号，就是同一个列表的下一项
            del stack[m:]
            para = False
        nxt = 0
        while _ind(rest) < 4:                                 # 一行可以连开几层：「> - | 名 | 标签 |」
            if para and re.fullmatch(r" *(?:=+|-+) *", rest):
                para = False                                  # 一段话下面画了 === 或者 ---：这段话是标题，到此为止
                break
            st = _start(L, i, stack, rest, "para" if para else "block")
            more, item = bool(item and st and st[0] == "list" and st[1][-1] == item), None
            tb = None if more else _table_at(L, i, stack, rest)      # 表格比别的都先认，只有同一个列表的下一项排在它前面
            if tb:
                if tb[0] >= 0 and tb[1]:
                    out.append((tb[0], tuple(tb[1])))
                para, nxt = False, tb[2]
                break
            if st is None:
                para = para or not _REF.match(rest.lstrip(" "))      # 一行字：一段话，或者上一段话的续行。「[名字]: 地址」单独一行不算一段话
                break
            para = False
            if st[0] == "skip":
                nxt = st[1]
            if st[0] in ("skip", "one"):
                break
            t = rest.lstrip(" ")
            if st[0] == "quote":
                stack.append(None)
                rest = t[2:] if t[1:2] == " " else t[1:]
            else:
                after = t[len(st[1]):]
                gap = _ind(after) if after.strip(" ") and _ind(after) <= 4 else 1
                stack.append((_ind(rest) + len(st[1]) + gap, st[1][-1]))
                rest = after[gap:] if after.strip(" ") else ""
            if not rest.strip(" "):
                bare = len(stack) if st[0] == "list" else 0
                break
        i = nxt or i + 1
    return tuple(out)


def row_cells(line: str) -> list[tuple[int, int]]:
    """表格一行里每一格的起止位置，拆法和页面一样：两头的竖线可有可无，公式里写成 \\| 的不算分隔，行首的引用符号不算在格子里。"""
    return _split(line, _ROW_PREFIX.match(line).end())


def label_column(raw: str, n: int) -> int:
    """段内第 n 行是不是能单独带标签的表格行：是，返回「标签」是这张表的第几格；不是就 -1。"""
    return next((col for col, rows in _label_tables(raw) if n in rows), -1)


def row_with_label(line: str, col: int, value: str) -> str:
    """把这一行的「标签」那一格换成 value。这一行的格子比表头少（页面上照样画着标签按钮）：把缺的格子补上。"""
    cells = row_cells(line)
    k = _ROW_PREFIX.match(line).end()
    if col < 0 or not line[k:].strip():
        raise NoteError("这一行没有「标签」这一格")
    if col >= len(cells):
        if not value:
            return line
        body = line.rstrip()
        ends = bool(_PIPE.search(body, len(body) - 1))        # 最后是一条竖线：后面接着写的就是下一格
        return body + ("" if ends else " |") + " |" * (col - len(cells)) + f" {value}" + (" |" if body[k:].startswith("|") else "") + line[len(body):]
    a, b = cells[col]
    before, after = line[a - 1:a] == "|", line[b:b + 1] == "|"      # 这一格前后有没有竖线；第一格前面、最后一格后面可以没有
    if value:
        return line[:a] + (" " if before else "") + value + (" " if after else "") + line[b:]
    new = line[:a] + ("  " if before and after else "|  " if after else "") + line[b:]      # 清空第一格：前面补一条竖线，不然后面的格子会往前挪一格
    return new if new[k:].strip() else line[:k] + "|  |"      # 只有一格、又没写竖线的行：留一个空格子，不然成了空行，表格到这里就断了


def label_cell_ok(line: str, col: int) -> None:
    """改这一行的标签之前：那一格空着、或者写的是标签，才能改。公式里没转义的 | 会把格子切断，「标签」那一格其实是公式的一截。"""
    body = "|" + line[_ROW_PREFIX.match(line).end():]          # _bars 只看以 | 开头的行
    if _bars(body) != body:
        raise NoteError("这一行表格里的公式含有 |，会把表格切断，请先写成 \\mid，再改标签", 422)
    cell = "".join(line[a:b] for a, b in row_cells(line)[col:col + 1]).strip() if col >= 0 else ""
    if cell and cell not in LABELS:
        raise NoteError(f"这一行「标签」那一格里写着「{cell}」，不是标签，所以没有改。请先把那一格空出来", 422)


# ---- 数标签。哪一条、哪一行算哪个标签，只在这里定；页面上按钮和目录里的数、mdnote labels 都用这一份 ----
def label_rows(raw: str, own: str) -> list[tuple[int, str, bool]]:
    """条目里能单独带标签的表格行：（段内第几行，算下来是哪个标签，这一行自己写没写标签）。own 是条目的标签。
    表头里有一格正好是「标签」的表格才算；这一格空着，或者写的不是三个标签之一，这一行就跟着条目。
    哪几行是表格行、哪一格是标签，用上面 _label_tables 认的那一份，跟改标签时用的是同一份。"""
    lines, out = raw.split("\n"), []
    for col, rows in _label_tables(raw):
        for n in rows:
            c = row_cells(lines[n])
            v = lines[n][c[col][0]:c[col][1]].strip() if col < len(c) else ""
            out.append((n, v if v in LABELS else own, v in LABELS))
    return out


def label_counts(parts: list[dict]) -> dict:
    """每个标签有几条、几行。数的时候完全按标签的规矩来：条目没写标签或者写错了算待定，表格行没写就跟着条目。
    items：条目自己的标签，三个数加起来就是条目的总数。
    rows：能单独带标签的表格行，算下来各是哪个标签；rows_own：其中自己写了标签的。
    shown：按这个标签看时页面显示几条。条目里有能单独带标签的行时，有一行是这个标签整条就显示，所以它可以比 items 多。
            留下什么的规矩只写在 static/render.js 的 keep 里，这里只是把它会留下的条数报出来；两边相等由测试钉住。
    groups：每个模块和题型里的条目，按文件里的顺序；depth 0 是模块，1 是它下面的题型。
    row_labels：{条目: [[段内第几行, 标签, 自己写没写], …]}，只列有这种行的条目。"""
    zero = lambda: {l: 0 for l in LABELS}                     # noqa: E731
    out = {"items": zero(), "rows": zero(), "rows_own": zero(), "shown": zero(), "groups": [], "row_labels": {}}
    levels = [p["level"] for p in parts if p["level"]]
    name = len(levels) > 1 and levels[0] == min(levels) and levels.count(levels[0]) == 1      # 开头只有一个最大的标题：那是全文的名字，不是模块
    stack: list[tuple[int, dict | None, bool]] = []            # 上面各级标题：（级别，是模块或题型的话它那一份数，它下面的标题还能不能是题型）
    for p in parts:
        lv = p["level"]
        if lv:
            while stack and stack[-1][0] >= lv:
                stack.pop()
        if core.is_item(p):
            lab = label_of(p["raw"])[0]
            own = lab if lab in LABELS else LABELS[1]
            rows = label_rows(p["raw"], own)
            out["items"][own] += 1
            for _, g, _ in stack:
                if g:
                    g["items"][own] += 1
            for _, l, wrote in rows:
                out["rows"][l] += 1
                out["rows_own"][l] += wrote
            for l in {l for _, l, _ in rows} or {own}:
                out["shown"][l] += 1
            if rows:
                out["row_labels"][p["key"]] = [[n, l, w] for n, l, w in rows]
        if lv:
            first, g = name and not stack and lv == levels[0], None
            if not first and not p["id"] and not (lv > 2 and p["title"] in KINDS) and all(x[2] for x in stack):      # 条目里面的小标题、知识点这类分类，都不是题型
                g = {"key": p["key"], "code": core.code_of(p), "title": p["title"], "depth": sum(1 for x in stack if x[1]), "items": zero()}
                out["groups"].append(g)
            stack.append((lv, g, bool(first or g)))
    out["groups"] = [g for g in out["groups"] if sum(g["items"].values())]      # 里面一条都没有的不列
    return out


KINDS = ("知识点", "解答方法", "题目", "易错")            # 题型下面的分类，按这个顺序排
TO = tuple(k for k in KINDS if k != "题目")               # add 能放的；题目用 example 加
