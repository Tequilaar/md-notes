"""MD 批注 · 构造待插入的条目与题目。"""
from __future__ import annotations

import re
import mdnote_core as core
from mdnote_core import (Doc, NoteError, clean_text, index, label_of, split, subtree)
from mdnote_tables import (
    KINDS, TO, _bars, label_column, row_cells)


def _region(old: list[dict], new_text: str, i: int, j: int) -> list[dict]:
    """改动只许发生在第 i 到 j 段之间；前后各段必须原样还在，否则不保存。"""
    new = split(new_text)
    tail = len(old) - j
    same = lambda a, b: len(a) == len(b) and all(x["hash"] == y["hash"] and x["level"] == y["level"] for x, y in zip(a, b))
    if len(new) < i + tail or not same(old[:i], new[:i]) or not same(old[j:], new[len(new) - tail:] if tail else []):
        raise NoteError("这样改会影响到别的条目（多半是代码块的 ``` 没有配对），所以没有保存", 422)
    ids = [p["id"] for p in new if p["id"]]
    dup = {x for x in ids if ids.count(x) > 1} - {p["id"] for p in old if p.get("dup")}
    if dup:
        raise NoteError("编号重复了：" + "、".join(sorted(dup)), 422)
    return new[i:len(new) - tail if tail else None]


def used_text(d: Doc, text: str, ev: list[dict]) -> list[str]:
    """哪些地方的编号算用过：正文、认可的版本、批注记录，还有删掉了但还能撤销回来的。"""
    used = [text, d.accepted() or ""] + [str(e.get("unit", "")) for e in ev]
    for e in ev:
        if e["t"] in ("r2_attempt", "r2_correct"):
            entries = e["fact"].get("units")
            if not isinstance(entries, list) or not all(isinstance(x, dict) for x in entries):
                raise NoteError("无法核对以前使用的知识点编号，请先检查二轮记录", 409)
            used.extend(str(x.get("unit", "")) for x in entries)
        elif e["t"] == "r2_close" and isinstance(e.get("catalog"), dict):
            used.extend(e["catalog"])
    return used + core.read_json(d.home / "used.json", [])


def next_number(d: Doc, prefix: str, text: str, ev: list[dict]) -> int:
    """编号用过就不再用。"""
    seen = used_text(d, text, ev)
    nums = [int(m) for s in seen for m in re.findall(rf"(?<![A-Z]){re.escape(prefix)}-(\d{{1,3}})", s)]
    if max(nums, default=0) >= 999:
        raise NoteError("编号已用到 999，请换一个模块")
    return max(nums, default=0) + 1


def find_code(parts: list[dict], name: str) -> int:
    """题型（D5）或模块（L）在第几段。也可以写整个标题，或者某个分类那一段的名字。"""
    i = index(parts, name)
    if i >= 0 and parts[i]["level"] and not parts[i]["id"]:
        return i
    hit = [i for i, p in enumerate(parts) if p["level"] and not p["id"] and core.code_of(p) == name] or [i for i, p in enumerate(parts) if p["level"] and not p["id"] and p["title"] == name]
    if len(hit) == 1:
        return hit[0]
    if hit:
        raise NoteError(f"「{name}」有 {len(hit)} 处，请写明是哪个题型，例如 D5" + ("，再加 --to " + name if name in TO else ""))
    mods = [core.code_of(p) + "（" + p["title"] + "）" for p in parts if core.code_of(p)]
    raise NoteError(f"没有「{name}」这个题型或模块。现有：" + ("、".join(mods) or "还没有（先写一行 ## L · 名称）"))


def kinds_in(parts: list[dict], i: int) -> list[int]:
    """第 i 段下面一级里的分类（知识点、题目……）。"""
    return [k for k in range(i + 1, subtree(parts, i)) if parts[k]["level"] == parts[i]["level"] + 1 and parts[k]["title"] in KINDS]


def slot(parts: list[dict], i: int, kind: str) -> tuple[int, str, int]:
    """题型 i 的「知识点」这一类的末尾在第几段；这一类还没有就带上它的标题。返回 (位置, 要补的标题, 条目的级别)。"""
    lv = parts[i]["level"] + 1
    for k in kinds_in(parts, i):
        if parts[k]["title"] == kind:
            return subtree(parts, k), "", lv + 1
    after = next((k for k in kinds_in(parts, i) if KINDS.index(parts[k]["title"]) > KINDS.index(kind)), subtree(parts, i))
    return after, "#" * lv + f" {kind}\n\n", lv + 1


def check_body(body: str, min_level: int) -> str:
    body = clean_text(body).strip("\n")
    if not body.strip():
        raise NoteError("内容是空的")
    for p in split(body):
        if p["level"] and p["level"] < min_level:
            raise NoteError(f"内容里不能有 {'#' * p['level']} 级标题，会把条目切断；" + (f"小标题请从 {'#' * min_level} 开始" if min_level <= 6 else "这里已经是最深一级，请改用加粗的短语"))
    if core.open_fence(body):
        raise NoteError("代码块的 ``` 没有配对")
    return _bars(body)


def _own_labels(body: str) -> None:
    """标签由用户定：AI 新加的内容一律从待定开始。"""
    raw = "### x\n" + body
    inner = split(raw)
    if (own := next((p["id"] for p in inner if core.is_item(p)), None)):
        raise NoteError(f"新内容里不能再带编号的条目（{own}）：编号由工具给，标签由用户定。有几条就分几次加，一次一条")
    bad = any(label_of(p["raw"])[0] not in (None, "", "待定") for p in inner)
    for n, line in enumerate(raw.split("\n")):
        if (c := label_column(raw, n)) >= 0:
            cells = row_cells(line)
            bad = bad or c < len(cells) and line[cells[c][0]:cells[c][1]].strip() not in ("", "待定")
    if bad:
        raise NoteError("新内容里先不要写标签（表格里的「标签」列留空）。加进去以后再用 mdnote label 提建议，由用户决定")


def compose(d: Doc, a: dict, parts: list[dict], text: str, ev: list[dict]) -> tuple[int, str, str]:
    """新条目 / 新例题要插在哪一段后面、写成什么样、编号是什么。"""
    title = " ".join(clean_text(a.get("title") or "", 200).split())
    if not title:
        raise NoteError("缺标题")
    ai = a.get("by") != "user"
    if "cheatsheet-v2" in core._formats(text) or "cheatsheet-v2" in core._formats(d.accepted() or ""):
        raise NoteError("新版复习稿不能用 add 或 example 新增。请在对话中给出可核对的 Markdown 草稿和插入位置。", 422)
    if ai and not core.is_sheet(text, include_notes=False) and not core.is_sheet(d.accepted() or "", include_notes=False):
        raise NoteError("这个文件不是 cheat sheet（开头没有 format: cheatsheet-v1），不能用 add / example 加编号条目。普通的 MD 请用 mdnote suggest：把旁边的一句放进「原文」，在「改成」里连它一起写")
    kind = " ".join((a.get("to") or "").split())
    if kind and kind not in KINDS:
        raise NoteError(f"没有「{kind}」这一类，只有：" + "、".join(KINDS))
    if a["kind"] == "item":
        head, mod = "", " ".join((a.get("module") or "").split())
        try:
            i = find_code(parts, a["unit"])
        except NoteError:
            if not mod:
                raise
            pre = core.CODE_RE.match(mod)
            if not pre or pre[1] != a["unit"]:
                raise NoteError(f"--module 要以 {a['unit']} 开头，例如 {a['unit']} · 名称")
            pre, letters = pre[1], re.sub(r"\d+$", "", a["unit"])
            up = next((k for c in (letters, letters[1:] if letters[0] == "T" else "") if c for k, p in enumerate(parts) if core.code_of(p) == c), -1)      # TG5 是 G 模块的小技巧
            if up < 0 and (kind or any(p["title"] in KINDS and p["level"] > 2 for p in parts)):
                raise NoteError(f"还没有 {letters} 这个模块，新题型没有地方放。现有的模块：" + ("、".join(p["title"] for p in parts if core.code_of(p) and p["level"] < 3) or "没有") + f"。要新模块，请用户先在正文里写一行「## {letters} · 名称」")
            if up >= 0 and pre != core.code_of(parts[up]):        # 新题型：放在它的模块最后
                if not kind:
                    raise NoteError("要写明放进哪一类：--to " + " / ".join(TO) + "（题目用 mdnote example 加）")
                lv = parts[up]["level"] + 1
                at, head, lv = subtree(parts, up), "#" * lv + f" {mod}\n\n" + "#" * (lv + 1) + f" {kind}\n\n", lv + 2
            else:
                at, head, lv = len(parts), f"## {mod}\n\n", 3
        else:
            if parts[i]["title"] in KINDS and not core.code_of(parts[i]):        # 直接指着某个分类
                kind, i = parts[i]["title"], next((k for k in range(i - 1, -1, -1) if 0 < parts[k]["level"] < parts[i]["level"]), i)
            pre = core.code_of(parts[i])
            if not pre:
                raise NoteError("题型或模块的标题要以大写字母开头，例如 ## L · Logic 或 ### D5 · 写成 FOL")
            below = [core.code_of(p) for p in parts[i + 1:subtree(parts, i)] if p["level"] == parts[i]["level"] + 1 and pre in core.code_of(p)]
            if below:
                raise NoteError(f"{pre} 是模块，请写到题型：" + "、".join(below))
            if kind or kinds_in(parts, i) or parts[i]["level"] > 2:              # 题型下面分了类
                if not kind:
                    raise NoteError("要写明放进哪一类：--to " + " / ".join(TO) + "（题目用 mdnote example 加）")
                at, head, lv = slot(parts, i, kind)
            else:
                at, lv = subtree(parts, i), parts[i]["level"] + 1
        if kind == "题目":
            raise NoteError("题目用 mdnote example 加")
        uid = f"{pre}-{next_number(d, pre, text, ev):02d}"
        body = check_body(a["text"], lv + 1)
        lab, _ = label_of("### x\n" + body)
        if ai:
            _own_labels(body)
        return at, head + "#" * lv + f" {uid} {title}\n" + ("" if lab else "标签：待定\n\n") + body, uid
    seen = used_text(d, text, ev)
    i = index(parts, a["unit"])
    p = parts[i] if i >= 0 else None
    code = p["id"].split("-")[0] if p and p["id"] else ""
    t = find_code(parts, code or a["unit"]) if not p or not p["id"] or any(core.code_of(q) == code and q["level"] > 2 for q in parts) else -1
    if t >= 0 and not core.code_of(parts[t]):                    # 指着「题目」这一类：往上找它的题型
        t = next((k for k in range(t - 1, -1, -1) if core.code_of(parts[k]) and parts[k]["level"] < parts[t]["level"]), -1)
    if t >= 0 and (kinds_in(parts, t) or parts[t]["level"] > 2):                 # 题型下面分了类：放进「题目」，编号 D5-e1
        code = core.code_of(parts[t])
        at, head, lv = slot(parts, t, "题目")
        nums = [int(m) for s in seen for m in re.findall(rf"(?<![A-Z]){re.escape(code)}-e(\d+)", s)]
        uid = f"{code}-e{max(nums, default=0) + 1}"
    else:
        if not p or not core.is_item(p):
            raise NoteError("例题要放在一个题型或条目下面，例如 D5 或 L-02")
        at, head, lv = subtree(parts, i), "", p["level"] + 1
        nums = [int(m) for s in seen for m in re.findall(rf"{re.escape(p['id'])}e(\d+)", s)]
        uid = f"{p['id']}e{max(nums, default=0) + 1}"
    if max(nums, default=0) >= 99:
        raise NoteError("例题编号已用到 99，请换一个题型")
    if ai:
        _own_labels(a["text"])
    q, _, sol = re.sub(r"(?m)^[ \t]*-{3,}[ \t]*解答[ \t]*-{3,}[ \t]*$", "\0", a["text"], count=1).partition("\0")
    out = head + "#" * lv + f" {uid} {title}\n\n" + check_body(q, lv + 2)
    if sol.strip():
        out += "\n\n" + "#" * (lv + 1) + " 解答\n\n" + check_body(sol, lv + 2)
    return at, out, uid


def put_in(parts: list[dict], text: str, at: int, block: str) -> str:
    """把新的一块放到第 at 段前面；会影响别的段就报错。"""
    pos = parts[at]["start"] if at < len(parts) else len(text)
    new = text[:pos].rstrip("\n") + "\n\n" + block + "\n" + ("\n" + text[pos:] if text[pos:] else "")
    _region(parts, new, at, at)
    return new
