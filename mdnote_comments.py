"""MD 批注 · 批注、查阅和修改建议的命令。"""
from __future__ import annotations

import difflib
import re
import unicodedata
import mdnote_core as core
from mdnote_core import (Doc, FRONT, LABELS, NoteError, WLOCK, clean_text, index, label_of, make_anchor, split, subtree)
from mdnote_tables import (
    apply_old_new, label_cell_ok, label_column, row_with_label)
from mdnote_lookups import (
    TAGS, TWICE, _local, known_tags, look_title, row_line, row_name)
from mdnote_threads import (
    tree_hash)
from mdnote_storage import (
    _linked)
from mdnote_document import (
    load)


def resolve(parts: list[dict], name: str) -> str:
    """命令行里写的段名 → 段的 key。认「文件开头」、唯一的标题，大小写不同也行。"""
    if index(parts, name) >= 0:
        return name
    if name.strip("（）() ") in ("文件开头", "开头"):
        i = index(parts, "")
        if i >= 0 and (parts[i]["raw"].strip() or index(parts, FRONT) < 0):
            return ""
        if index(parts, FRONT) >= 0:
            return FRONT
    for f in (lambda s: s, str.casefold):
        hit = [p["key"] for p in parts if p["key"] and f(name) in (f(p["key"]), f(p["title"]), f(p["title"][len(p["id"] or ""):].strip(" ·:：")))]
        if len(hit) == 1:
            return hit[0]
    hit = [p["key"] for p in parts if core.code_of(p) and core.code_of(p).casefold() == name.casefold()]      # 题型代号：D5
    if len(hit) == 1:
        return hit[0]
    all_, low = [p["key"] or "文件开头" for p in parts if p["level"] or p["raw"].strip()], name.casefold()
    near = [p["key"] for p in parts if low.strip() and p["key"] and (low in p["key"].casefold() or low in p["title"].casefold())] + difflib.get_close_matches(name, all_, 10, .4)
    show = list(dict.fromkeys(near))[:10] or all_[:10]
    raise NoteError(f"没有叫「{name}」的段，或者不止一段叫这个。" + ("相近的有：" if near else "现有：") + "、".join(show) + (f" 等 {len(all_)} 段（mdnote show 看全部）" if len(all_) > len(show) else ""), 409, code="gone")


def _need(parts: list[dict], key: str) -> int:
    i = index(parts, key)
    if i < 0:
        raise NoteError("这一段已经不在文件里了", 409, code="gone")
    return i


def _unlocked(st: dict, key: str) -> dict:
    if st["danger"]:
        raise NoteError("文件少了很多内容，先决定要不要恢复", 409, code="danger")
    _linked(st)
    p = st["parts"][_need(st["parts"], key)]
    if p.get("locked"):
        raise NoteError("这一段在工具外被改过，先决定那处改动", 409, code="locked")
    return p


def _tree(st: dict, key: str) -> None:
    """要动一整段连同下面的小标题之前：下面也不能有等决定的，而且页面上看到的要和文件里的是同一批。"""
    i, ps = _need(st["parts"], key), split(st["text"])
    j = index(ps, key)
    a = st["parts"][i:subtree(st["parts"], i)]
    if any(p.get("locked") for p in a) or j < 0 or [p["key"] for p in a] != [p["key"] for p in ps[j:subtree(ps, j)]]:
        raise NoteError("这一段或者紧挨着它的内容在工具外被改过，先决定那处改动", 409, code="locked")


# ---------------------------------------------------------------- 批注和建议

def comment(d: Doc, by: str, unit: str, text: str, start: int | None = None, end: int | None = None,
            base: str | None = None, view_: str | None = None, cid: str | None = None, ask: bool = False, mark: bool = False,
            tags: list | None = None) -> dict:
    with WLOCK:
        st = load(d)
        p = st["parts"][_need(st["parts"], unit)]
        a = None
        if start is not None:
            if base and base != p["hash"]:
                raise NoteError("正文刚刚变过，请重新选一下。你写的字还在", 409, code="conflict")
            a = make_anchor(p["raw"], start, end, view_)
        text = clean_text(text)
        tags = known_tags(tags)
        if mark and (a is None or text or tags):
            raise NoteError("标记要选中几个字，不带文字")
        if not mark and not text.strip() and not tags:         # 只点了快捷标签、一个字没写，也算一条批注
            raise NoteError("批注是空的")
        if cid:
            if not re.fullmatch(r"c-[\w-]{6,40}", cid):
                raise NoteError("批注编号不对")
            old = next((e for e in st["events"] if e["id"] == cid), None)
            if old:                                             # 同一条重发：不重复添加；在另一个窗口里又添了字，就当成修改
                have = next((c for c in st["comments"] if c["id"] == cid), None)
                if have and text.strip() and have["text"] != text:
                    d.event("edit", by, to=cid, text=text)
                for t in tags if have else []:
                    if t not in have["tags"]:
                        d.event("tag", by, to=cid, tag=t, on=True)
                if have and ask and not have["ask"]:
                    d.event("ask", by, to=cid, ask=True)
                return old
        return d.event("comment", by, id=cid, unit=unit, anchor=a, text=text, **({"ask": True} if ask else {}), **({"mark": True} if mark else {}),
                       **({"tags": tags} if tags else {}))


def reanchor(d: Doc, cid: str, unit: str, start: int, end: int, base: str, view_: str | None) -> None:
    with WLOCK:
        st = load(d)
        p = st["parts"][_need(st["parts"], unit)]
        if p["hash"] != base:
            raise NoteError("正文刚刚变过，请重新选一下", 409, code="conflict")
        _known(st, cid)
        d.event("anchor", "user", to=cid, unit=unit, anchor=make_anchor(p["raw"], start, end, view_))


def _known(st: dict, i: str) -> dict:
    for c in st["comments"] + st["suggestions"]:
        for m in [c] + c["replies"]:
            if m["id"] == i:
                return m
    raise NoteError(f"没有 {i} 这一条")


def reply(d: Doc, by: str, to: str, text: str) -> dict:
    st = load(d)
    _known(st, to)
    to = next(c["id"] for c in st["comments"] + st["suggestions"] if to in [c["id"]] + [r["id"] for r in c["replies"]])      # 写了某条回复的编号：接在同一串后面
    text = clean_text(text)
    if any(c["id"] == to and c["mark"] for c in st["comments"]):
        raise NoteError("这是用户标的重点，不是批注，不能回复")
    if not text.strip():
        raise NoteError("回复是空的")
    return d.event("reply", by, to=to, text=text)


def simple(d: Doc, by: str, t: str, to: str, **kw) -> dict:
    """edit / short / del / state / ask：只追加一行。"""
    m = _known(load(d), to)
    if t in ("edit", "del") and m["by"] != by:
        raise NoteError("只能改自己写的")
    if "text" in kw:
        kw["text"] = clean_text(kw["text"])
        if not kw["text"].strip():
            raise NoteError("内容是空的")
    if t == "state" and kw.get("state") not in ("open", "resolved"):
        raise NoteError("状态只有 open 和 resolved")
    return d.event(t, by, to=to, **kw)


def unremove(d: Doc, to: str) -> dict:
    """把用户刚删的一条批注、回复或标记找回来。"""
    if not any(e["t"] == "del" and e.get("to") == to and e["by"] == "user" for e in d.events()[0]):
        raise NoteError("没有删过这一条")
    return d.event("del", "user", to=to, back=True)


def suggest(d: Doc, by: str, unit: str, old: str, new: str, why: str, re_: str = "") -> dict:
    """提一条修改建议。先在这里试一遍，能不能接受当场就知道；正文不动。"""
    st = load(d)
    p = st["parts"][_need(st["parts"], unit)]
    old, new = clean_text(old), clean_text(new)
    if not old.strip():
        raise NoteError("原文是空的。要新加内容，把旁边的一句放进「原文」，再在「改成」里连它一起写")
    if old == new:
        raise NoteError("原文和改成一样")
    if p["raw"].count(old) != 1:
        n = unicodedata.normalize("NFC", old)
        alt = [m for m in re.finditer(re.escape(n), unicodedata.normalize("NFC", p["raw"]))]
        if not p["raw"].count(old) and len(alt) == 1 and unicodedata.normalize("NFC", p["raw"]) == p["raw"]:
            old = n
        else:
            raise NoteError(f"「原文」在 {unit} 里出现了 {p['raw'].count(old)} 次，应该正好 1 次。这一段现在是：\n{p['raw']}", 409)
    trial = apply_old_new(p["raw"], old, new)
    if [x["level"] for x in split(trial)] != [p["level"]] and p["level"] or len(split(trial)) != 1:
        raise NoteError("「改成」里多了或少了标题，或者代码块没有配对，会把条目切断", 422)
    if core.open_fence(trial) and not core.open_fence(p["raw"]):
        raise NoteError("「改成」里代码块的 ``` 没有配对", 422)
    if p["id"] and split(trial)[0]["id"] != p["id"]:
        raise NoteError(f"编号 {p['id']} 要保留")
    a = p["raw"].find(old)
    for s in st["suggestions"]:
        if s["state"] == "open" and s["unit"] == unit and s["kind"] != "delete" and (b := p["raw"].find(s["old"])) >= 0:
            if a < b + len(s["old"]) and b < a + len(old):
                raise NoteError(f"和还没决定的建议 {s['id']}（{s['by']}）改的是同一处，等用户决定后再提", 409)
    return d.event("suggest", by, kind="replace", unit=unit, old=old, new=new, why=clean_text(why, 2000), base=p["hash"], **_again(st, unit, re_, old))


def _again(st: dict, unit: str, re_: str, old: str = "") -> dict:
    """这条建议是不是重新提一条被退回的：写了 --re 就用它；没写而又是同一处，也算。"""
    back = [s for s in st["suggestions"] if s["turn"]]
    if re_:
        if not any(s["id"] == re_ for s in back):
            raise NoteError(f"{re_} 不是被退回的建议")
        return {"re": re_}
    same = [s for s in back if s["unit"] == unit and (old in s["old"] or s["old"] in old if old and s["old"] else not old and not s["old"])]
    return {"re": same[-1]["id"]} if same else {}


def suggest_label(d: Doc, by: str, unit: str, value: str, why: str, row: str | None = None) -> dict:
    if value not in LABELS:
        raise NoteError("标签只有必抄、待定、可删")
    st = load(d)
    if "cheatsheet-v2" in core._formats(st["text"]) or (
            st["strict"] and "cheatsheet-v2" in core._formats(d.accepted() or "")):
        raise NoteError("新版复习稿不用旧式标签，不能用 label 提议标签。", 422)
    p = st["parts"][_need(st["parts"], unit)]
    raw = p["raw"]
    if p["id"] and not core.is_item(p):
        raise NoteError("题目没有标签，只有条目和公式表的行才有")
    if row:
        lines = raw.split("\n")
        hit = [n for n, l in enumerate(lines) if row in l and label_column(raw, n) >= 0]
        if len(hit) != 1 and row_line(raw, row) >= 0:           # mdnote lookups 里写的那一行的名字：一模一样的只有一行，就是它
            hit = [row_line(raw, row)]
        if len(hit) != 1:
            raise NoteError(f"「{row}」对应到 {len(hit)} 行，应该正好 1 行（表格最后要有「标签」一列）")
        line, col = lines[hit[0]], label_column(raw, hit[0])
        label_cell_ok(line, col)
        return suggest(d, by, unit, line, row_with_label(line, col, value), why)
    lab, n = label_of(raw)
    if n < 0:
        head = raw.split("\n")[0]
        return suggest(d, by, unit, head, f"{head}\n标签：{value}", why)
    return suggest(d, by, unit, raw.split("\n")[n], f"标签：{value}", why)


def suggest_delete(d: Doc, by: str, unit: str, why: str, re_: str = "") -> dict:
    st = load(d)
    i = _need(st["parts"], unit)
    if not st["parts"][i]["level"]:
        raise NoteError("文件开头不能整段删除")
    return d.event("suggest", by, kind="delete", unit=unit, old="", new="", why=clean_text(why, 2000), base=tree_hash(st["parts"], i), **_again(st, unit, re_))


def look(d: Doc, by: str, unit: str, line: int | None = None, base: str | None = None) -> dict:
    """记一次「查过」：这一条（line 是段内行号时，表格里的这一行）被翻出来看过一次。不动正文，「编辑」关着也能记。"""
    with WLOCK:
        st = load(d)
        p = st["parts"][_need(st["parts"], unit)]
        if not core.is_item(p):
            raise NoteError("「查过」只记在带编号的条目和公式表的行上")
        row = None
        if line is not None:
            if isinstance(line, bool) or not isinstance(line, int):
                raise NoteError("行号不对")
            if base != p["hash"]:
                raise NoteError("这一段刚刚变过，请再点一次", 409, code="conflict")
            row = row_name(p["raw"], line)
        last = next((l for l in reversed(st["looks"]) if l["unit"] == unit and l["row"] == row), None)
        a, b = _local(last["at"]) if last else None, _local(core.now())
        if a and 0 <= (b - a).total_seconds() < TWICE:         # 手抖点了两下：只算一次
            return last
        return d.event("look", by, unit=unit, title=look_title(p), **({"row": row} if row else {}))


def unlook(d: Doc, by: str, to: str) -> dict:
    """点错了：这一次不算。追加一条「取消」，原来那条不删。"""
    with WLOCK:
        ev = d.events()[0]
        if not any(e["t"] == "look" and e["id"] == to for e in ev):
            raise NoteError("没有这一次「查过」的记录")
        return next((e for e in ev if e["t"] == "lookoff" and e.get("to") == to), None) or d.event("lookoff", by, to=to)


def tag(d: Doc, by: str, to: str, name: str, on: bool = True) -> dict | None:
    """给一条批注添上或去掉一个快捷标签。"""
    if name not in TAGS:
        raise NoteError("快捷标签只有：" + "、".join(TAGS))
    with WLOCK:
        c = next((c for c in load(d)["comments"] if c["id"] == to), None)
        if c is None:
            raise NoteError(f"没有 {to} 这一条批注")
        if c["mark"]:
            raise NoteError("这是标的重点，不是批注，不能加快捷标签")
        if (name in c["tags"]) == bool(on):
            return None                                        # 已经是这样了
        if not on and not c["text"].strip() and c["tags"] == [name]:
            raise NoteError("这条批注只有这一个标签，去掉就空了。不要了就删掉这条批注", 409)
        return d.event("tag", by, to=to, tag=name, on=bool(on))
