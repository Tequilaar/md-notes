"""MD 批注 · 查阅记录、表格行归属和快捷标签。"""
from __future__ import annotations

import collections
import datetime as dt
import re
import unicodedata
from mdnote_core import (NoteError, index)
from mdnote_tables import (
    label_column, row_cells)


# ---------------------------------------------------------------- 「查过」和批注上的快捷标签
# 记的都是这份小抄的事：哪一条被翻出来查过几次、哪几天，哪里找不到、看不懂、缺一步。不记人学得怎么样，不打分。
# 三种记录（look、lookoff、tag）都只是往批注文件里追加一行；1.2 版不认识它们，读到就跳过，别的照常。

TAGS = ("找不到", "看不懂", "缺一步")                      # 批注上的快捷标签，只有这三个
TAG_TIPS = ("想查的东西，在这里没找到", "找到了，可是写的没看懂", "中间少了一步，接不上")      # 页面上鼠标停在标签上时说的话
TWICE = 2.0                                                # 同一处在这么多秒之内又点了一次「查过」，只算一次


def tags_of(x) -> list[str]:
    """记录里写着的快捷标签：只留认识的，按固定的顺序。"""
    return [t for t in TAGS if isinstance(x, list) and t in x]


def known_tags(x) -> list[str]:
    if x is not None and (not isinstance(x, list) or any(t not in TAGS for t in x)):
        raise NoteError("快捷标签只有：" + "、".join(TAGS))
    return tags_of(x)


def _local(at) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(at).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def day(at) -> str:
    """记录上写的是世界时；「哪一天」按这台电脑的时区算。"""
    t = _local(at)
    return t.strftime("%Y-%m-%d") if t else str(at)[:10]


def look_title(p: dict) -> str:
    """条目标题里编号后面的字。记「查过」时一起记下：以后编号还是这个、标题却不是这个了，就知道已经不是那一条。"""
    return unicodedata.normalize("NFC", p["title"][len(p["id"] or ""):].strip(" \t·:："))


def row_key(name: str) -> str:
    """一行的名字用几格拼成时，格子之间一律写成「 | 」。别的程序把表格重新对齐、只动了空格，名字不变。"""
    return " | ".join(x.strip() for x in re.split(r"(?<!\\)\|", name))


def look_rows(raw: str) -> list[tuple[int, str, str, tuple]]:
    """一段里能单独带标签的那些行：(行号, 第一格, 标签之外的那几格用「 | 」连起来, 第一格和标签之外的各格)。"""
    out = []
    for n, line in enumerate(raw.split("\n")):
        if "|" not in line:
            continue
        col, cells = label_column(raw, n), row_cells(line)
        side = (cells[:col] or cells[col + 1:]) if col >= 0 else []      # 格子比表头少的行，页面上照样有标签按钮：整行都算标签之外的格子
        if side:
            rest = tuple(line[a:b].strip() for k, (a, b) in enumerate(cells) if k != col and (a, b) != side[0])
            out.append((n, line[side[0][0]:side[0][1]].strip(), " | ".join(line[a:b].strip() for a, b in side), rest))
    return out


def row_line(raw: str, name: str, rows: list | None = None) -> int:
    """名字说的是哪一行（段内行号）：正好有一行的第一格、或者标签之外的那几格，和它一模一样。对不上或不止一行就是 -1，不去猜。"""
    name = row_key(name)
    hit = [r[0] for r in (look_rows(raw) if rows is None else rows) if name in r[1:3]]
    return hit[0] if len(hit) == 1 else -1


def row_name(raw: str, line: int, rows: list | None = None) -> str:
    """给一行起个名字：第一格的字；第一格分不清是哪一行时，用标签之外的那几格。"""
    rows = look_rows(raw) if rows is None else rows
    me = next((r for r in rows if r[0] == line), None)
    if me is None and label_column(raw, line) >= 0:
        raise NoteError("这一行除了标签没有别的字，分不清是哪一行，所以没有记", 409)
    if me is None:
        raise NoteError("这一行不能单独记：它不在带「标签」一列的表格里", 409)
    for name in me[1:3]:
        if name and row_line(raw, name, rows) == line:
            return name
    raise NoteError("这一行和别的行写得一样，分不清是哪一行，所以没有记")


def row_after(name: str, old: str, new: str) -> str | None:
    """在工具里改过这一段以后，原来叫 name 的那一行现在叫什么。old、new 是这一段改动前后的原文。
    还叫 name：返回 name（这个名字现在哪一行都对不上时也是：以后名字回来了还认）。只是换了名字：返回新名字。
    None：这个名字现在是另一行的了，或者分不清是不是原来那一行——这些记录不能再按名字算到谁头上。
    认一行靠的是位置和别的格子里一模一样的字，不按「差不多」去猜；拿不准就宁可说对不上。
    「认得出的格子」指：原来这一列里只有这一行写着的字，现在原样还在。每一行都写着一样的字（比如出处都是同一本讲义）的格子，说明不了是哪一行。
    - 名字原来就对不上（那一行早先删了），现在又有一行叫这个：是新写的一行，照样认；是别的行改名来的，或者分不清，就不认（None）。
    - 名字还在：就是它。除非那一行换了位置、别的格子也变了，里面倒有原来另一行的认得出的格子（或者别的格子和另一行整个一样），
      而那另一行的名字现在不指着它原来的内容了——那是名字被另一行接走了。
    - 名字不在了，或者几行都叫这个、分不清了：先找一字没动的那一行，正好一行就是它；不止一行就不猜。
    - 还找不到（或者名字被接走了）：只在行数没变时，看原来的位置。位置上是一个以前没有的名字：别的格子一字没动、或者有一格认得出的格子还在
      （名字是几格拼成的那种行，第一格没动也算），是它改了名字。位置上的名字以前就有：要别的格子全都没动，而且不是原来叫那个名字的一行
      整行搬过来的，才算。只有名字和标签两列的表格没有别的格子可对，改了名字就接不上。"""
    name, a, b = row_key(name), look_rows(old), look_rows(new)
    at = lambda raw, rows, n: next((i for i, r in enumerate(rows) if r[0] == row_line(raw, n, rows)), -1)
    k, q = at(old, a, name), at(new, b, name)
    if k < 0 and q < 0:
        return name

    def named(raw, rows, r):
        try:
            return row_name(raw, r[0], rows)
        except NoteError:
            return None
    once = collections.Counter((i, c) for m in a for i, c in enumerate(m[3]) if c)
    kept = lambda m, y: any(c and c == d and once[i, c] == 1 for i, (c, d) in enumerate(zip(m[3], y[3])))      # 原来只有 m 这一行写着的字，y 里原样还在
    whole = lambda m, y: any(m[3]) and m[3] == y[3]
    same = len(a) == len(b)
    left = lambda m: (n := named(old, a, m)) is None or (i := at(new, b, n)) < 0 or b[i][3] != m[3]      # 那一行原来的名字，现在不指着同样的内容了
    if k < 0:
        twins, y = [m for m in a if name in m[1:3]], b[q]
        if twins:                                              # 原来几行都叫这个，现在只剩一行：几行本来一模一样、剩下的也没变，才认
            return name if all((m[1], m[3]) == (y[1], y[3]) for m in twins) else None
        bare = same and not (any(a[q][3]) and any(y[3])) and left(a[q])      # 位置上原来是另一行，又没有别的格子可对：分不清是改名还是新写的
        return None if bare or any((whole(m, y) or kept(m, y)) and left(m) for m in a) else name
    r = a[k]
    if q >= 0:
        if (same and q == k) or b[q][3] == r[3] or kept(r, b[q]) or not any(m is not r and (whole(m, b[q]) or kept(m, b[q])) and left(m) for m in a):
            return name
    else:
        twins = [y for y in b if (y[1], y[3]) == (r[1], r[3])]
        if twins:
            return len(twins) == 1 and named(new, b, twins[0]) or name
    if same:
        now = named(new, b, b[k])
        w = at(old, a, now) if now else -1
        moved = w < 0 and any(m is not r and (m[1], m[3]) == (b[k][1], b[k][3]) for m in a)      # 位置上现在是原来的另一行整行搬过来的（它原来的名字不止一行用）：不是它
        if now and now != name and not moved and (whole(r, b[k]) or kept(r, b[k]) or name != r[1] and bool(r[1]) and r[1] == b[k][1] if w < 0 else whole(r, b[k]) and r[3] != a[w][3]):
            return now
    return None if q >= 0 else name


def lookups(ev: list[dict]) -> list[dict]:
    """还算数的「查过」记录，按时间排。取消过的不算，但那一行记录还在文件里。
    title：记的时候条目的标题（没有这一项的是早先的记录，只按编号认）。lost：在工具里改表格时，分不清现在叫这个名字的是不是原来那一行，对不上了。"""
    looks = {}
    text = lambda x: x if isinstance(x, str) else None
    for e in ev:
        t, to = e["t"], text(e.get("to"))
        if t == "look" and isinstance(e.get("unit"), str):
            looks[e["id"]] = {"id": e["id"], "at": str(e.get("at", "")), "unit": e["unit"], "row": text(e.get("row")) or None, "title": text(e.get("title")), "lost": False}
        elif t == "lookoff" and to in looks:
            looks[to]["off"] = True
        elif t == "anchor" and to in looks and isinstance(e.get("unit"), str):      # 条目或那一行换了名字、标题在工具里改了；撤销时再写一条放回去
            looks[to].update(unit=e["unit"], lost=bool(e.get("lost")))
            if "row" in e:
                looks[to]["row"] = text(e["row"]) or None
            if text(e.get("title")) is not None:
                looks[to]["title"] = e["title"]
    return [l for l in looks.values() if not l.get("off")]


WHY = {"gone": "这一段现在不在文件里了", "title": "编号还在，标题换了", "row": "表格的这一行现在没有了", "mixed": "改表格的时候，分不清是不是原来那一行，对不上了"}


def look_groups(looks: list[dict], parts: list[dict]) -> list[dict]:
    """按条目、按行合起来。here：现在还找得到原处。找不到的照样留着（here 是 False，why 说为什么），一条不丢，也不算到别人头上：
    gone 编号没有了；title 编号还在、标题不是记的时候那个了；row 表格的那一行没有了；mixed 在工具里改过表格，分不清是不是原来那一行。
    title：找得到的是现在的标题，找不到的是记的时候的标题（早先的记录没有记，是 None）。"""
    by, rows = {}, {}
    for l in looks:
        i, line, name, why = index(parts, l["unit"]), None, l["row"] and row_key(l["row"]), None
        if i < 0:
            why = "gone"
        elif l["title"] is not None and l["title"] != look_title(parts[i]):
            why = "title"
        elif name and l["lost"]:
            why = "mixed"
        elif name:
            raw = parts[i]["raw"]
            if l["unit"] not in rows:
                rows[l["unit"]] = look_rows(raw)
            line = row_line(raw, name, rows[l["unit"]])
            if line < 0:
                why = "row"
            else:                                              # 记的时候的名字还认得出是哪一行：报现在的名字，同一行的合在一起
                try:
                    name = row_name(raw, line, rows[l["unit"]])
                except NoteError:
                    pass
        here = why is None
        title = look_title(parts[i]) if i >= 0 and why != "title" else l["title"]
        g = by.setdefault((l["unit"], line, True) if here else (l["unit"], name, False, why, title),
                          {"unit": l["unit"], "row": name, "line": line if here else None, "here": here, "why": why, "title": title, "n": 0, "days": {}})
        if why == "title":
            g["now"] = look_title(parts[i])
        g["n"] += 1
        g["days"][day(l["at"])] = g["days"].get(day(l["at"]), 0) + 1
    return [{**g, "days": [list(x) for x in sorted(g["days"].items())]} for g in by.values()]


def looks_view(st: dict) -> dict:
    """给页面的：looks 是现在找得到原处的，按条目、按行；looks_lost 是编号还在、却对不上的次数（标题换过，或者表格的那一行不在了），按编号。"""
    gs, lost = look_groups(st["looks"], st["parts"]), {}
    for g in gs:
        if not g["here"] and g["why"] != "gone":
            lost[g["unit"]] = lost.get(g["unit"], 0) + g["n"]
    return {"looks": [{k: g[k] for k in ("unit", "row", "line", "here", "n", "days")} for g in gs if g["here"]], "looks_lost": lost}


def look_table(st: dict, since: str | None = None) -> dict:
    """mdnote lookups 和 mdnote show 用的表：每个条目、每一行查过几次、分在几天、最近是哪天，它上面的批注点过哪些快捷标签。
    items 是现在找得到原处的，按正文的顺序；lost 是原处已经不在的，每一项多一个 why 说为什么。"""
    parts, table = st["parts"], {}

    def cell(unit, row, line, why=None, title=None, now=None):
        if why is None:
            title = look_title(parts[index(parts, unit)])
        return table.setdefault((unit, line, True) if why is None else (unit, row, False, why, title), {
            "unit": unit, "title": title, "row": row, "line": line, "here": why is None, "count": 0, "days": 0, "last": None, "tags": {t: 0 for t in TAGS},
            **({} if why is None else {"why": WHY[why] + (f"，现在是「{now}」" if why == "title" else "")})})
    for g in look_groups([l for l in st["looks"] if not since or day(l["at"]) >= since], parts):
        cell(g["unit"], g["row"], g["line"], g["why"], g["title"], g.get("now")).update(count=g["n"], days=len(g["days"]), last=g["days"][-1][0])
    for c in st["comments"]:                                   # 每条批注只算在一处：选中的字在表格的某一行里就算那一行，不然算整个条目
        if c.get("deleted_root") or not c["tags"] or (since and day(c["at"]) < since):
            continue
        unit, row, line = c["pos"].get("unit"), None, None
        if unit is not None and "s" in c["pos"]:
            raw = parts[index(parts, unit)]["raw"]
            line = raw[:c["pos"]["s"]].count("\n")
            try:
                row = row_name(raw, line)
            except NoteError:
                line = None
        if unit is None:                                       # 批注原来在的那一段不在了：和那一段留下的「查过」记在同一行
            x = next((x for x in table.values() if not x["here"] and x["unit"] == c["unit"] and x["row"] is None and x["why"].startswith(WHY["gone"])), None) or cell(c["unit"], None, None, "gone")
        else:
            x = cell(unit, row, line)
        for t in c["tags"]:
            x["tags"][t] += 1
    order = lambda x: (index(parts, x["unit"]), -1 if x["line"] is None else x["line"])
    strip = lambda x: {k: v for k, v in x.items() if k not in ("here", "line")}
    return {"items": [strip(x) for x in sorted((x for x in table.values() if x["here"]), key=order)],
            "lost": [strip(x) for x in sorted((x for x in table.values() if not x["here"]), key=lambda x: (x["unit"], x["row"] or ""))]}
