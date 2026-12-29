"""只在保存、批准改文或删除时核对新版编号和引用。输入是本次实际要替换的段。"""
from collections import Counter

import mdnote_core as core
import mdnote_structure as structure


def _books(d, st, parts, i, j):
    """磁盘与认可版独立切段。不能让另一处未决改动暂时藏起编号或引用。"""
    text = core.joined(parts)
    acc = d.accepted() if st["strict"] else None
    targets = [p["key"] for p in parts[i:j]]
    versions = [(text, parts)]
    if acc is not None and acc != text:
        versions.append((acc, core.split(acc)))
    for raw, source in versions:
        if not source or source[0]["key"] != core.FRONT:
            continue
        book = structure.parse(raw, source)
        if book["schema"] != "v2":
            continue
        start = i if source is parts else core.index(source, targets[0])
        stop = start + len(targets)
        if start < 0 or [p["key"] for p in source[start:stop]] != targets:
            raise core.NoteError("这几段的位置有变化，先核对外部改动", 409)
        yield book, source, start, stop


def _numbered(obj):
    return obj["kind"] in ("module", "block", "point", "single", "synthesis", "method", "entry")


def _counts(book):
    return Counter(x["id"] for x in book["objects"] if _numbered(x))


def edit(d, st, parts, i, mid):
    """检查原位身份和全稿编号。单看编号集合会放过插入新标题并把原编号挪到后面的情况。"""
    for book, source, start, stop in _books(d, st, parts, i, i + 1):
        replacement = mid
        if stop < len(source) and replacement and not replacement.endswith("\n"):
            replacement += "\n"
        text = core.joined(source[:start]) + replacement + core.joined(source[stop:])
        trial = core.split(text)
        after = structure.parse(text, trial)
        obj = book["by_key"].get(source[start]["key"])
        if obj and _numbered(obj):
            other = after["by_key"].get(trial[start]["key"]) if start < len(trial) else None
            if not other or (obj["id"], obj["kind"]) != (other["id"], other["kind"]):
                raise core.NoteError(f"请保留原来的标题层级和编号 {obj['id']}，可以修改名称", 422)
        old, new = _counts(book), _counts(after)
        for uid in old - new:
            raise core.NoteError(f"这样改会丢失编号 {uid}，请保留原来的层级和编号", 422)
        for uid in new - old:
            if new[uid] > 1:
                raise core.NoteError(f"编号 {uid} 重复了，请换一个未用过的编号", 422)
    return mid


def remove(d, st, parts, i, j):
    """只看子树之外的有效引用。解答、我的做法里的链接按所属题号提示。"""
    outside = set()
    for book, source, start, stop in _books(d, st, parts, i, j):
        if not source[start]["level"]:
            raise core.NoteError("文件开头不能整段删除，请先核对", 409)
        if core.subtree(source, start) != stop:
            raise core.NoteError("要删除的范围有变化，先核对外部改动", 409)
        keys = {p["key"] for p in source[start:stop]}
        for key in keys:
            target = book["by_key"][key]
            for ref in book["ref_by"].get(target["id"], ()):
                origin = book["by_id"][ref["from_id"]]
                if origin["key"] not in keys:
                    uid = origin["parent_id"] if origin["kind"] in ("answer", "attempt") else origin["id"]
                    outside.add(origin["title"] if uid.startswith("@") else uid)
    if outside:
        names = "、".join(sorted(outside))
        raise core.NoteError(f"{names} 还在引用这里的内容，请先处理引用，再删除", 409)
    return ""
