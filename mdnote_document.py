"""MD 批注 · 读取文档及其本机状态。"""
from __future__ import annotations

import os
import re
import mdnote_core as core
from mdnote_core import (Doc, LABELS, NoteError, WLOCK, label_of, reconcile, split)
from mdnote_tables import (
    _bars)
from mdnote_lookups import (
    lookups)
from mdnote_threads import (
    glue, threads)
from mdnote_storage import (
    MIRROR, _rekey, unlinked)



def _try(f, *a):
    """AI 在沙盒里跑命令行时写不了 ~/.local；读正文和批注不该因此失败。"""
    try:
        return f(*a)
    except PermissionError:
        return None


def load(d: Doc) -> dict:
    """一致的一份快照：正文各段、批注、建议、待决定的外部改动。"""
    with WLOCK:
        text = d.read()
        conflicts = set()
        ev, problems = d.events(conflicts=conflicts)
        strict = d.strict(ev, text)
        mode_conflict = bool(conflicts) and any(e["t"] == "mode" and
            (e["id"] in conflicts or e["id"].split("~")[0] in conflicts) for e in ev)
        if mode_conflict:
            strict = True
            problems.append("两份记录对是否开启保护说法不同，请先核对批注文件和副本")
        lost = _try(d.mirror, ev, False)
        if lost and any(e.get("t") == "mode" for e in d._lost) and d.accepted() is not None:
            strict = True
        try:
            d.log_here()
        except NoteError as err:
            problems.append(str(err))
        pending, notes, fresh = [], [], []
        catalog_parts = None
        loose = unlinked(d, ev, text, strict)                  # 不是 None：本机没有这份文件以前的记录，先问用户，什么都不往本机记
        if strict:
            acc = d.accepted()
            if acc is None:
                acc = text
            show, pending, fresh = reconcile(acc, text)
            if any(p.get("renamed") for p in pending):
                catalog_parts = split(acc)
            for part in show:
                if part["key"] in fresh:
                    part["locked"] = True
            missing = [p for p in pending if p["kind"] == "missing"]
            danger = bool(missing) and (not text.strip() or len(missing) > max(2, len(show) // 3))
        else:
            show, danger = split(text), False
        if loose is None:
            if lost:
                notes.append({"kind": "lost", "n": lost})
        else:
            notes.append({"kind": "moved", "from": loose})
        copies = [p.name for p in d.log_files() if p != d.log]
        if copies:
            problems.append("发现批注文件的副本，已经一起读进来：" + "、".join(copies))
        twin = re.compile(re.escape(d.path.stem) + r" \d+" + re.escape(d.path.suffix))
        for n in sorted(os.listdir(d.path.parent)):
            if twin.fullmatch(n):
                problems.append(f"旁边有一个同名副本「{n}」，可能是 iCloud 冲突。工具不会动它，请自己看一下")
        for p in show:
            if p.get("dup"):
                problems.append(f"编号 {p['id']} 出现了两次（第 {p['line']} 行）")
        return {"text": text, "parts": show, "events": ev, "strict": strict, "pending": pending, "fresh": fresh, "danger": danger, "loose": loose,
                "mode_conflict": mode_conflict, "catalog_parts": catalog_parts, "conflicts": conflicts, "problems": problems, "notes": notes, "looks": lookups(ev), **threads(ev, show)}


def relink(d: Doc, oid: str) -> None:
    """页面上点「接上原来的记录」。只接 load 自己认出来的那一份。"""
    with WLOCK:
        hit = next((x for x in load(d)["loose"] or [] if x["id"] == oid and not x.get("unsure")), None)
        if not hit:
            raise NoteError("这份旧记录现在接不上了，可能已经处理过。页面已经更新", 409, code="done")
        _rekey(oid, hit["path"], d)


def start_here(d: Doc, verify=None) -> None:
    """页面上点「就从现在这一版开始」：不接旧记录，把现在的正文当作认可的版本，照常往下记。"""
    with WLOCK:
        st = load(d)
        if verify:
            verify(d, st)
        if st["loose"] is None:
            raise NoteError("已经处理过了。页面已经更新", 409, code="done")
        if st["strict"]:
            d.accept_text(st["text"])
        core.ensure_dir(d.home)
        (d.home / MIRROR).touch()
        d.mirror(st["events"])


# ---------------------------------------------------------------- 写正文


# ---------------------------------------------------------------- 格式检查

def check(d: Doc) -> list[str]:
    text = d.read()
    out, parts = [], split(text)
    fence = None
    for n, line in enumerate(text.split("\n"), 1):
        f = core.FENCE.match(line)
        if fence:
            if f and f[1][0] == fence[1][0] and len(f[1]) >= len(fence[1]) and not f[2].strip():
                fence = None
            continue
        if f and not (f[1][0] == "`" and "`" in f[2]):
            fence = (n, f[1])
            continue
        if re.match(r"\s*(?:>\s*)*\|", line) and re.search(r"(?<!\\)\$[^$|]*(?<!\\)\|[^$]*\$", line) and _bars(line) != line:
            out.append(f"第 {n} 行：表格里的公式含有 |，会把表格切断，请写成 \\mid")
        bare = re.sub(r"`[^`]*`", "", line)
        if "$$" not in bare and len(re.findall(r"(?<!\\)\$", bare)) % 2:
            out.append(f"第 {n} 行：$ 的个数是单数，公式可能没有配对")
        for m in re.finditer(r"!\[[^\]]*\]\(<?([^)>\s]+)", line):
            if not re.match(r"[a-z]+:", m[1]) and core.file_state(d.path.parent / m[1]) == "missing":
                out.append(f"第 {n} 行：找不到图片 {m[1]}")
    if fence:
        out.append(f"第 {fence[0]} 行：代码块的 {fence[1]} 没有配对")
    for p in parts:
        if p.get("dup"):
            out.append(f"第 {p['line']} 行：编号 {p['id']} 重复")
        if core.is_item(p):
            lab = label_of(p["raw"])[0]
            if lab is not None and lab not in LABELS:
                out.append(f"第 {p['line']} 行：{p['id']} 的标签「{lab}」不认识，按待定处理")
            first = next((l for l in p["raw"].split("\n")[1:] if l.strip()), "")
            if lab is None and re.match(r"[ \t]*标签[：:]", first):
                out.append(f"第 {p['line']} 行：{p['id']} 的标签那一行只能写一个词（{'、'.join(LABELS)}），说明请另起一行")
        if re.match(r"解答(?!方法)|Lösung", p["title"]) and re.search(r"\\begin\{(aligned|align|cases)", p["raw"]):
            out.append(f"第 {p['line']} 行：解答里用了 aligned / cases，批注只能选整条公式；一步写一行 $…$ 更好")
    return out + d.events()[1]

def prepare(d: Doc) -> None:
    """显式打开时才建立第一次基线。旧资料缺记录时留给用户认领。"""
    with WLOCK:
        st = load(d)
        if st["loose"] is not None or d.log_away() or st["notes"]:
            return
        try:
            d.log_here()
        except NoteError:
            return
        if st["strict"] and d.accepted() is None:
            if st["conflicts"] or d.read() != st["text"]:
                return
            d.accept_text(st["text"])
        if not st["conflicts"]:
            d.mirror(st["events"])


def maintain(d: Doc) -> None:
    """处理完明确的写请求后维护第二份记录。不在预览和轮询中调用。"""
    with WLOCK:
        st = load(d)
        # 旧记录暂缺时仍保存此时可见的新记录。只追加，缺失提示保持到补回为止。
        if st["loose"] is None and not st["conflicts"]:
            try:
                d.log_here()
            except NoteError:
                return
            d.mirror(st["events"])
