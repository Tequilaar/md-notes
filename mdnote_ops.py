"""mdnote_ops：在 mdnote_core 之上的操作。网页服务和命令行都用这里的函数。"""
from __future__ import annotations

import collections
import datetime as dt
import difflib
import os
import json
import re
import secrets
import shutil
import subprocess
import unicodedata
from pathlib import Path

import mdnote_core as core
from mdnote_core import (AGENTS, FRONT, LABELS, WLOCK, Doc, NoteError, body_hash, clean_text, index, label_of,
                         locate, make_anchor, reconcile, split, subtree)

UNDO: dict[str, list[dict]] = {}          # 每个文件最近的改动，新的在后；只在内存里
KEEP = True          # 「认可的版本」只由网页服务更新；命令行只读，设成 False，免得两边同时写


def glue(parts: list[dict]) -> str:
    raws = [p["raw"] for p in parts]
    return "".join(r if r.endswith("\n") or i == len(raws) - 1 else r + "\n" for i, r in enumerate(raws))


# ---------------------------------------------------------------- 读：现在是什么样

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
        ev, problems = d.events()
        strict = d.strict(ev, text)
        pending, notes = [], []
        loose = unlinked(d, ev, text, strict)                  # 不是 None：本机没有这份文件以前的记录，先问用户，什么都不往本机记
        if strict:
            acc = d.accepted()
            if acc is None:
                if loose is None:
                    _try(d.accept_text, text)
                acc = text
            show, pending, fresh = reconcile(acc, text)
            g = glue(show)                                     # 新加的段直接算认可；拼回去名字对不上就不写，免得越存越多
            if KEEP and loose is None and g != acc and [p["key"] for p in split(g)] == [p["key"] for p in show]:
                _try(d.accept_text, g)
            missing = [p for p in pending if p["kind"] == "missing"]
            danger = bool(missing) and (not text.strip() or len(missing) > max(2, len(show) // 3))
        else:
            show, danger = split(text), False
        if loose is None:
            lost = _try(d.mirror, ev)
            if lost:
                notes.append({"kind": "lost", "n": lost})
        else:
            notes.append({"kind": "moved", "from": loose})
        copies = [p.name for p in d.log_files()[1:]]
        if copies:
            problems.append("发现批注文件的副本，已经一起读进来：" + "、".join(copies))
        twin = re.compile(re.escape(d.path.stem) + r" \d+" + re.escape(d.path.suffix))
        for n in sorted(os.listdir(d.path.parent)):
            if twin.fullmatch(n):
                problems.append(f"旁边有一个同名副本「{n}」，可能是 iCloud 冲突。工具不会动它，请自己看一下")
        for p in show:
            if p.get("dup"):
                problems.append(f"编号 {p['id']} 出现了两次（第 {p['line']} 行）")
        return {"text": text, "parts": show, "events": ev, "strict": strict, "pending": pending, "danger": danger, "loose": loose,
                "problems": problems, "notes": notes, "looks": lookups(ev), **threads(ev, show)}


def threads(ev: list[dict], parts: list[dict]) -> dict:
    com, sug, adds, merged, order, quiet, steps = {}, {}, {}, [], {}, {}, {}
    for n, e in enumerate(ev):
        order[e["id"]] = n
        t, to = e["t"], e.get("to")
        if t == "comment":
            com[e["id"]] = {"id": e["id"], "by": e["by"], "at": e["at"], "unit": e.get("unit", ""), "anchor": e.get("anchor"),
                            "text": e.get("text", ""), "replies": [], "state": "open", "was": None,
                            "ask": bool(e.get("ask")), "mark": bool(e.get("mark")),      # ask：要 AI 回答；mark：只是标记，没有字
                            "tags": tags_of(e.get("tags"))}                               # 快捷标签：找不到、看不懂、缺一步
        elif t == "suggest":
            sug[e["id"]] = {k: e.get(k) for k in ("id", "by", "at", "unit", "kind", "old", "new", "why", "base", "re")} | {"replies": [], "state": "open"}
            if e.get("re") in sug:                              # 重新提了一条，被退回的那条就算处理完了
                sug[e["re"]]["closed"] = True
                sug[e["id"]]["before"] = sug[e["re"]].get("reason") or ""
        elif t == "add":
            adds[e["id"]] = {**e, "state": "open"}
        elif t == "merged":
            merged.append({"unit": e.get("unit"), "by": e.get("src") or e["by"], "id": e["id"]})
            if to in adds:
                adds[to]["state"] = "merged"
        elif t == "refused" and to in adds:
            adds[to].update(state="refused", why=e.get("why"))
        elif t == "reply" and (to in com or to in sug):
            (com.get(to) or sug[to])["replies"].append({"id": e["id"], "by": e["by"], "at": e["at"], "text": e.get("text", "")})
        elif t in ("edit", "short", "del"):
            for c in list(com.values()) + list(sug.values()):
                for m in [c] + c["replies"]:
                    if m["id"] == to:
                        if t == "short":
                            m["short"] = e.get("text", "")
                        elif t == "del":
                            m["gone"] = not e.get("back")      # back：删错了又找回来
                        elif m["by"] == e["by"]:
                            m.setdefault("first", m.get("text"))
                            m["text"] = e.get("text", "")
                            m.pop("short", None)
        elif t == "ask" and to in com:
            com[to]["ask"] = bool(e.get("ask"))
            quiet[to] = -1 if e.get("ask") else n
        elif t == "tag" and to in com:                         # 后来添上或去掉一个快捷标签：也是追加一行
            com[to]["tags"] = tags_of([x for x in com[to]["tags"] if x != e.get("tag")] + ([e.get("tag")] if e.get("on") else []))
        elif t == "state" and to in com:
            com[to]["state"] = e.get("state", "open")
        elif t == "state" and to in sug:
            sug[to]["closed"] = e.get("state") == "resolved"
        elif t == "anchor" and to in sug:
            sug[to]["unit"] = e.get("unit", "")
        elif t == "anchor" and to in com:
            com[to].update(unit=e.get("unit", ""), anchor=e.get("anchor"))
            com[to]["was"] = e.get("was") if e.get("back") else e.get("was") or com[to]["was"]
        elif t == "decide" and to in sug:
            ok = e.get("ok")
            if e.get("step"):
                steps[e["step"][0]] = e["step"][1]
            sug[to].update(state="open" if ok is None else "accepted" if ok else "returned", reason=e.get("why"), decided=e["at"], closed=False)
    keys, was = {p["key"] for p in parts}, {p["was"]: p["key"] for p in parts if p.get("was")}
    for x in [*com.values(), *sug.values()]:
        if x["unit"] not in keys and x["unit"] in was:
            x["unit"], x["alias"] = was[x["unit"]], True
    comments, hidden = [], []
    for c in com.values():
        if c.get("gone"):                                      # 删掉的批注也跟着正文走，找回来时还在原处
            c["pos"] = place(c, parts)
            hidden.append(c)
            continue
        c["replies"] = [r for r in c["replies"] if not r.get("gone")]
        last = (c["replies"] or [c])[-1]["by"]
        said = max((order[r["id"]] for r in c["replies"] if r["by"] != "user"), default=-1)
        talk = said >= 0 and quiet.get(c["id"], -1) < said           # AI 在下面说过话：用户再写一句就是接着问，除非之后点过「只给自己看」
        c["status"] = ("mark" if c["mark"] else "resolved" if c["state"] == "resolved" else "answered" if last != "user" and c["replies"]
                       else "open" if c["ask"] or talk else "note")      # note：用户写给自己看的，不用谁回答
        c["pos"] = place(c, parts)
        comments.append(c)
    for s in sug.values():
        s["replies"] = [r for r in s["replies"] if not r.get("gone")]
        # 退回之后：todo 该 AI 处理；answered AI 回了话，等用户看
        after = [r for r in s["replies"] if r["at"] >= s.get("decided", "")]
        s["turn"] = None if s["state"] != "returned" or s.get("closed") else "answered" if after and after[-1]["by"] != "user" else "todo"
        s["pos"] = place_suggestion(s, parts, steps) if s["state"] == "open" or s["turn"] == "answered" else None
    return {"comments": comments, "hidden": hidden, "suggestions": list(sug.values()), "adds": list(adds.values()), "merged": merged}


def place(c: dict, parts: list[dict]) -> dict:
    """批注现在落在哪里。"""
    i, a = index(parts, c["unit"]), c["anchor"]
    if i >= 0:
        if not a:
            return {"unit": c["unit"], "st": "whole"}
        st, s, e = locate(parts[i]["raw"], a)
        if st in ("ok", "changed"):
            return {"unit": c["unit"], "st": st, "s": s, "e": e}
    else:
        st = "gone"
    if a and len(a["quote"]) + len(a.get("pre", "")) + len(a.get("suf", "")) >= 16:      # 标题改名、段落搬家：全文里只有一处完全对得上才算
        hit = []
        for p in parts:
            for s in core.find_all(p["raw"], a["quote"]):
                e = s + len(a["quote"])
                if p["raw"][:s].endswith(a.get("pre", "")) and p["raw"][e:].startswith(a.get("suf", "")):
                    hit.append((p["key"], s, e))
        if len(hit) == 1:
            return {"unit": hit[0][0], "st": "ok", "s": hit[0][1], "e": hit[0][2]}
        pre, suf = a.get("pre", ""), a.get("suf", "")          # 连标题一起改了：只剩一边的前后文，也要全文唯一
        one = [(p["key"], s, s + len(a["quote"])) for p in parts for s in core.find_all(p["raw"], a["quote"])
               if (len(pre) >= 12 and p["raw"][:s].endswith(pre)) or (len(suf) >= 12 and p["raw"][s + len(a["quote"]):].startswith(suf))]
        if not hit and i < 0 and len(one) == 1:
            return {"unit": one[0][0], "st": "ok", "s": one[0][1], "e": one[0][2]}
    return {"unit": c["unit"] if i >= 0 else None, "st": st}


def tree_hash(parts: list[dict], i: int) -> str:
    """一段连同下面的小标题。删除是连同下面一起删的，所以下面多了什么也算变过。"""
    return body_hash(glue(parts[i:subtree(parts, i)]))


def place_suggestion(s: dict, parts: list[dict], steps: dict = {}) -> dict:
    i = index(parts, s["unit"])
    if i < 0:
        return {"unit": None, "st": "gone"}
    p, out = parts[i], {"unit": s["unit"], "st": "ok", "locked": bool(parts[i].get("locked"))}
    if s["kind"] == "delete":
        j = subtree(parts, i)
        out.update(st="whole", kids=sum(1 for q in parts[i + 1:j] if q["id"]), locked=any(q.get("locked") for q in parts[i:j]))
        return out | {"touched": s.get("base") != tree_hash(parts, i)}
    else:
        h = core.find_all(p["raw"], s["old"])
        if len(h) == 1:
            out.update(s=h[0], e=h[0] + len(s["old"]))
        else:
            out["st"] = "lost" if not h else "twice"
    base, seen = s.get("base"), set()                          # 提出以后只是接受了别的建议：不算改过，不用再确认一次
    while base != p["hash"] and base in steps and base not in seen:
        seen.add(base)
        base = steps[base]
    out["touched"] = base != p["hash"]
    return out


def sheet(parts: list[dict]) -> bool:
    """页面和导出把它当小抄来排：有带编号的条目，也有写了标签的。"""
    return any(core.is_item(p) for p in parts) and any(label_of(p["raw"])[0] for p in parts)


def view(d: Doc) -> dict:
    """给页面的数据。"""
    with WLOCK:
        st = load(d)
        if not st["danger"] and st["loose"] is None and any(a["state"] == "open" for a in st["adds"]):
            merge_adds(d, st)
            st = load(d)
        und = (UNDO.get(d.id) or [None])[-1]
        if und and carry(und["new"], und["old"], st["text"]) is None:
            und = None
        drafts = core.read_json(d.home / "drafts.json", {})
        return {
            "id": d.id, "path": str(d.path), "name": d.path.stem, "dir": str(d.path.parent), "log": d.log.name, "rev": rev(d),
            "strict": st["strict"], "danger": st["danger"], "problems": st["problems"], "notes": st["notes"],
            "sheet": sheet(st["parts"]),
            "parts": [{k: p.get(k) for k in ("key", "id", "level", "title", "raw", "hash", "line", "locked")} | {"label": label_of(p["raw"])[0]}
                      for p in st["parts"]],
            "pending": st["pending"], "comments": st["comments"],
            "tags": [{"name": t, "tip": tip} for t, tip in zip(TAGS, TAG_TIPS)], **looks_view(st),
            "suggestions": [s for s in st["suggestions"] if s["state"] == "open" or s["turn"] == "answered"],
            "returned": sum(s["state"] == "returned" for s in st["suggestions"]),
            "refused": [{"id": a["id"], "title": a.get("title"), "why": a.get("why"), "by": a["by"], "text": a.get("text", "")} for a in st["adds"] if a["state"] == "refused"],
            "merged": st["merged"], "drafts": drafts,
            "undo": und["label"] if und else None, "undo_id": und["id"] if und else None,
        }


def _drafts(home: Path) -> dict:
    """home 里存着的草稿，都写成 {名字: {t, v}}（早先存的是 {_t: 时间, 名字: 内容}）。"""
    old = core.read_json(home / "drafts.json", {})
    t0 = old.pop("_t", 0) if isinstance(old, dict) else 0
    return {k: x if isinstance(x, dict) and "v" in x else {"t": t0, "v": x} for k, x in old.items()} if isinstance(old, dict) else {}


def save_drafts(d: Doc, new) -> None:
    """没保存的字，一条一条存：{名字: {t: 时间, v: 内容或 null}}。只有更新的才盖掉旧的，两个窗口互不影响。"""
    f = d.home / "drafts.json"
    out = _drafts(d.home)
    for k, x in (new if isinstance(new, dict) else {}).items():
        if isinstance(x, dict) and "v" in x and x.get("t", 0) >= out.get(k, {}).get("t", 0):
            out[k] = {"t": x["t"], "v": x["v"]}
    week = (dt.datetime.now().timestamp() - 7 * 86400) * 1000
    core.write_json(f, {k: x for k, x in out.items() if x["v"] or x["t"] > week})


def rev(d: Doc) -> str:
    """便宜的版本号：只看文件的大小和时间，不读内容。"""
    out = []
    for p in [d.path, *d.log_files()]:
        try:
            s = os.stat(p)
            out.append(f"{p.name}:{s.st_size}:{s.st_mtime_ns}")
        except OSError:
            out.append(f"{p.name}:-")
    return core.sha("|".join(out) + core.file_state(d.path) + ("a" if os.path.exists(d.acc_path) else "") + ("m" if os.path.exists(d.home / MIRROR) else ""))


# ---------------------------------------------------------------- 搬家、改名以后
#
# 本机的记录（认可的版本、旧版本、草稿、批注第二份、图片第二份）按「文件完整路径的哈希」存放（core.doc_id）。
# 文件或它上面任何一层文件夹搬走、改名，新路径就对应一个空的编号。1.2 版在这里会悄悄把磁盘上的内容当成认可的版本；
# 现在先认出来（unlinked），问用户，再由 moved 把旧记录原样接到新编号上。什么都不删。

MIRROR = core.MIRROR
GONE = "forgotten.jsonl"                                       # 从「最近打开」里移出去的文件：编号和路径。记录还在，搬家以后靠它认
SPARE = ("drafts.json", "images", "tmp", ".DS_Store", "moved.jsonl")      # 还没决定时也可能留下的东西：接上旧记录以后并进去，不算「已经有记录」
OLD_DRAFT = "old:"                                             # 接记录时两边在同一个地方都有没保存的字：后写的留在原处，先写的换成这个开头的名字，页面最上面列出来
_fold = lambda x: unicodedata.normalize("NFC", str(x)).casefold()


def _mirror_ids(home: Path) -> set:
    out = set()
    try:
        for line in (home / MIRROR).read_bytes().split(b"\n"):
            try:
                out.add(json.loads(line)["id"])
            except (ValueError, KeyError, TypeError):
                pass
    except OSError:
        pass
    return out


def _old_texts(home: Path) -> list[str]:
    """旧记录里留着的正文：认可的版本，和最近一份旧版本。"""
    out = []
    try:
        last = sorted(x for x in (home / "versions").glob("*.md"))[-1:]
    except OSError:
        last = []
    for f in [home / "accepted.md", *last]:
        try:
            out.append(f.read_bytes().decode("utf-8-sig").replace("\r\n", "\n"))
        except (OSError, UnicodeDecodeError):
            pass
    return out


def alike(home: Path, ids: set, text: str) -> bool | None:
    """home 这份旧记录，和现在这个文件（批注编号 ids、正文 text）是不是同一份笔记。
    True 对得上；False 对不上；None 没有可比的东西。只认完全相同的批注编号和完全相同的段，不猜。"""
    theirs = _mirror_ids(home)
    if ids & theirs:
        return True
    mine, seen = {p["hash"] for p in split(text) if p["raw"].strip()}, False
    for t in _old_texts(home):
        seen = True
        old = {p["hash"] for p in split(t) if p["raw"].strip()}
        if mine and old and len(mine & old) * 2 >= min(len(mine), len(old)):      # 至少一半的段一字不差
            return True
    return False if seen or (ids and theirs) else None


def _unlike(home: Path, text: str) -> str:
    """对不上的时候说清楚差在哪里：两边开头的标题，一共几段，几段一字不差。"""
    hashes = lambda t: {p["hash"] for p in split(t) if p["raw"].strip()}
    head = lambda t: next((p["title"] for p in split(t) if p["level"] and p["title"]), "") or "没有标题"
    mine, old = hashes(text), _old_texts(home)
    if not old:
        return "新文件旁边的批注，和旧路径留下的批注没有一条相同"
    best = max(old, key=lambda t: len(mine & hashes(t)))
    return (f"新文件开头是「{head(text)}」，有 {len(mine)} 段；旧路径留下的记录开头是「{head(best)}」，有 {len(hashes(best))} 段；"
            f"两边一字不差的只有 {len(mine & hashes(best))} 段，也没有相同的批注")


def _places() -> dict:
    """本机记过的文件：编号 → 路径。从「最近打开」里移出去的也算，它们的记录还在。"""
    out = {}
    try:
        for line in (core.data_dir() / GONE).read_bytes().split(b"\n"):
            try:
                e = json.loads(line)
                out[str(e["id"])] = str(e["path"])
            except (ValueError, KeyError, TypeError):
                pass
    except OSError:
        pass
    files = core.known()
    for i, f in (files.items() if isinstance(files, dict) else ()):
        if isinstance(f, dict) and f.get("path"):
            out[str(i)] = str(f["path"])
    return out


def forget(i: str) -> None:
    """从「最近打开」里移出。文件和它的记录都不动；路径另记一笔，以后文件搬了家还认得出是哪一份。"""
    with WLOCK, core.files_locked():
        files = core.known()
        f = files.pop(i, None) if isinstance(files, dict) and isinstance(i, str) else None
        if f is None:
            return
        if isinstance(f, dict) and f.get("path") and (core.data_dir() / "docs" / i).is_dir():
            try:
                fd = os.open(core.data_dir() / GONE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                try:
                    os.write(fd, json.dumps({"at": core.now(), "id": i, "path": f["path"]}, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
                finally:
                    os.close(fd)
            except OSError:
                pass
        core.write_json(core.data_dir() / "files.json", files)


def _same(a, b) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def orphans(d: Doc, ev: list[dict], text: str, strict: bool = False) -> list[dict]:
    """本机留着的旧记录里，哪几份的文件已经不在原处（或者只是改了大小写，其实就是这个文件）、内容又和这个文件对得上。
    一份对得上的都没有、又开着「先同意再改」时，退一步：文件名相同、内容对不上的也列出来，标上 unsure。
    那多半是搬完以后又在别处改了很多；不列的话，改过的内容会不问一声就算成认可的版本。拿不准的只提醒，不替用户接。"""
    ids, out, weak = {e["id"] for e in ev}, [], []
    for i, path in _places().items():
        home = core.data_dir() / "docs" / i
        if i == d.id or not home.is_dir() or not (core.file_state(path) == "missing" or _same(path, d.path)):
            continue
        like = alike(home, ids, text)
        if like:
            out.append({"id": i, "path": path})
        elif like is False and strict and _fold(Path(path).name) == _fold(d.path.name):
            weak.append({"id": i, "path": path, "unsure": True})
    return out or weak


def unlinked(d: Doc, ev: list[dict], text: str, strict: bool) -> list[dict] | None:
    """这个文件在本机一点记录都没有（没有认可的版本，也没有批注的第二份），可它不像新文件：
    本机留着一份对得上的旧记录；或者开着「先同意再改」，而旁边的批注文件里已经有页面写下的记录
    （用户的批注、标记、决定，或工具自己记的），说明它在页面里用过。多半是搬过家或改过名。
    只有 AI 用命令行写过的不算：那是第一次用，照常开始。
    返回可能的旧记录 [{id, path}]（可以是空的；拿不准的那种带着 unsure，见 orphans）；不是这种情况返回 None。"""
    if d.accepted() is not None or os.path.exists(d.home / MIRROR) or not (ev or strict):
        return None
    try:
        os.listdir(core.data_dir())
    except FileNotFoundError:
        pass                                                   # 还没有记录文件夹：本机确实什么都没有
    except OSError:
        return None                                            # 读不了本机的记录（比如在沙盒里）：不知道有没有，就照旧，不乱提醒
    try:
        found = orphans(d, ev, text, strict)
    except OSError:
        found = []
    return found if found or (strict and any(e.get("by") in ("user", "tool") for e in ev)) else None


def _linked(st: dict) -> None:
    if st.get("loose") is not None:
        raise NoteError("本机还没有这份文件以前的记录。先在页面最上面决定：接上原来的记录，还是就从现在这一版开始", 409, code="loose")


def _old_id(op: Path) -> str:
    """旧路径对应的编号。文件已经不在了，大小写可能打得和当时不一样，所以也到记过的路径里找。"""
    places, full = _places(), lambda i: (core.data_dir() / "docs" / i).is_dir() and any((core.data_dir() / "docs" / i).iterdir())
    hits = [core.doc_id(op)] + [i for i, path in places.items() if _fold(path) == _fold(op)]
    have = [i for i in dict.fromkeys(hits) if full(i)]
    if not have:
        gone = [path for i, path in places.items() if full(i) and core.file_state(path) == "missing"]
        raise NoteError("旧路径在本机没有记录，没有可以接的。请核对旧路径（要写到 .md 文件，一个字不差）。"
                        + ("本机记着、现在找不到的文件有：\n" + "\n".join("  " + g for g in gone[:12]) if gone else "本机也没有记着哪个文件找不到了"))
    if len(have) > 1 and have[0] != core.doc_id(op):
        raise NoteError("旧路径对得上不止一份记录（只差大小写）。请把旧路径的大小写写得和当时一模一样")
    return have[0]


def moved(old: str, new: str, aside: bool = False, changed: bool = False) -> dict:
    """文件已经搬走或改了名：把旧路径名下的记录接到新路径上。只改名、合并，什么都不删。返回做了什么。
    changed：新文件的内容和旧记录对不上也接（用户明说了是同一份，只是搬完以后改了很多）。"""
    with WLOCK:
        op = Path(os.path.realpath(os.path.expanduser(str(old))))
        if not all(Path(str(x)).suffix.lower() in (".md", ".markdown") for x in (old, new)):
            raise NoteError("两个路径都要写到 .md 文件，不是文件夹。一个文件夹里有几个 MD，就一个一个接")
        d = Doc(new)
        s = core.file_state(d.path)
        if s != "ok":
            raise NoteError({"missing": "新路径上找不到这个文件", "cloud": "新路径上的文件还没从 iCloud 下载到本机", "denied": "没有权限读新路径上的文件",
                             "notfile": "新路径不是一个文件"}[s] + "，所以没有动。要先把文件搬好、改好名，再运行这条命令")
        if core.file_state(op) != "missing" and not _same(op, d.path):      # 只改了大小写时，两个写法是同一个文件
            raise NoteError("旧路径上的文件还在，所以没有动。这条命令只用在已经搬走或改了名的文件上")
        oid = _old_id(op)
        if oid == d.id:
            raise NoteError("两个路径是同一个文件，记录本来就在，不用接")
        out = _rekey(oid, str(op), d, aside, changed)
        ev, _ = d.events()
        text = d.read()
        left = unlinked(d, ev, text, d.strict(ev, text)) if out["thin"] else None      # 刚接的那份里没有认可的版本：本机也许还留着更早的一份
        for x in left or []:
            if not x.get("unsure"):
                out["notes"].append(f"本机还留着一份对得上的旧记录，是「{x['path']}」名下的。要接上它，再运行一次：mdnote moved 那个旧路径 现在的新路径")
        return out


SANDBOX = "如果你是在沙盒里运行的，本机的记录写不了：请用户自己在终端里运行这条命令，或者在页面最上面点「接上原来的记录」"


def _rekey(oid: str, old_path: str, d: Doc, aside: bool = False, changed: bool = False) -> dict:
    """把 docs/<oid> 改名成这个文件的编号。先把会失败的都查完，再动；动的只有改名这两下，之后的都是补记。"""
    docs = core.data_dir() / "docs"
    src, dst, out = docs / oid, d.home, {"from": old_path, "to": str(d.path), "notes": []}
    text = d.read()
    ev, _ = d.events()
    ids = {e["id"] for e in ev}
    if alike(src, ids, text) is False:
        if not changed:
            raise NoteError(f"对不上：{_unlike(src, text)}。所以没有接，旧记录原样留着。多半是路径写错了。\n"
                            "确实是同一份、只是搬完以后改了很多，就加上 --changed：记录照样接上，和旧记录不一样的地方，页面会当成工具外的改动，一处一处问用户")
        out["notes"].append(f"内容对不上，照你说的接上了（{_unlike(src, text)}）。和旧记录不一样的地方，页面会当成工具外的改动，一处一处问用户")
    try:
        out["thin"] = all(x.name in SPARE for x in src.iterdir())      # 旧路径名下只有草稿、图片：没有认可的版本，也没有旧版本
    except OSError:
        out["thin"] = False
    kept = None
    try:
        if os.path.lexists(dst):
            real = sorted(x.name for x in dst.iterdir() if x.name not in SPARE and (not x.is_dir() or any(x.iterdir())))
            if real and not aside:
                raise NoteError("新位置已经有自己的记录（" + "、".join(real) + "），所以没有接。确定要用旧位置的记录，就加上 --aside："
                                "新位置现有的记录会改名留在旁边，不会删")
            kept = dst.with_name(f"{d.id}.aside-{dt.datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}")
            os.rename(dst, kept)
        os.rename(src, dst)
    except OSError as e:                                       # 中途出错：把新位置原有的放回去。旧记录没有动过
        back = ""
        if kept and not os.path.lexists(dst):
            try:
                os.rename(kept, dst)
            except OSError:
                back = f"新位置原有的记录现在在 {kept}。"
        raise NoteError(f"没有接上（{e.strerror or e}）。什么都没有丢，旧路径的记录还在原处。{back}{SANDBOX}")
    UNDO.pop(oid, None)
    UNDO.pop(d.id, None)

    def merge():                                               # 没决定之前写下的草稿和图片并进来；放到一边的那份原样留着
        mine, new, both = _drafts(dst), {}, {}
        for k, x in _drafts(kept).items():
            o = mine.get(k) or {"t": 0, "v": None}
            t = max(x.get("t", 0), o.get("t", 0))
            if x["v"] and o["v"] and x["v"] != o["v"]:         # 同一个地方两边都有没保存的字，又不一样：两份都留。后写的在原处，先写的换个名字
                first, last = (o, x) if x.get("t", 0) >= o.get("t", 0) else (x, o)
                new[k] = {"t": t, "v": last["v"]}
                both[f"{OLD_DRAFT}{secrets.token_hex(3)}:{k}"] = {"t": t, "v": first["v"]}
            elif x["v"]:
                new[k] = {"t": t, "v": x["v"]}
            elif o["v"]:                                       # 新位置上「放弃」的不是旧记录里的这一份（那时它还没接过来，页面上看不到）：留着，时间往后拨，页面才会再显示它
                new[k] = {"t": t + 1, "v": o["v"]}
        save_drafts(d, {**new, **both})
        if both:
            out["notes"].append(f"有 {len(both)} 处，旧记录里和新位置上都有没保存的字，两份都留着：后写的在原处，先写的列在页面最上面，可以复制或丢掉")
        for f in sorted((kept / "images").glob("*")) if (kept / "images").is_dir() else []:
            if f.is_file() and not (dst / "images" / f.name).exists():
                shutil.copy2(f, core.ensure_dir(dst / "images") / f.name)
        if any(x.name not in SPARE for x in kept.iterdir()):
            out["notes"].append(f"新位置原有的记录留在 {kept}")

    def listed():                                              # 「最近打开」里换成新路径
        with core.files_locked():
            files = core.known()
            files = files if isinstance(files, dict) else {}
            was = files.pop(oid, None) or {}
            files[d.id] = {"path": str(d.path), "opened": core.now(), "mode": (files.get(d.id) or {}).get("mode") or was.get("mode")}
            core.write_json(core.data_dir() / "files.json", files)

    def trail():                                               # 只是留个底：从哪里接过来的
        with open(dst / "moved.jsonl", "ab") as f:
            f.write(json.dumps({"at": core.now(), "from": old_path, "to": str(d.path), "was": oid}, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
    for what, step in (("并入新位置上写的草稿和图片", merge if kept else None), ("更新「最近打开」", listed), ("记下是从哪里接过来的", trail)):
        try:
            step and step()
        except OSError as e:                                   # 记录已经接过来了；补记没做成不算失败，说一声
            out["notes"].append(f"记录已经接上了，只是「{what}」这一步没做成（{e.strerror or e}）" + (f"；原来那份在 {kept}" if kept and step is merge else ""))
    theirs, stem = _mirror_ids(dst), Path(old_path).stem
    if theirs and not ids:
        twin = d.path.with_name(stem + core.LOG_SUFFIX)
        if stem != d.path.stem and os.path.exists(twin):
            out["notes"].append(f"旁边的批注文件还叫旧名字「{twin.name}」，请把它改成「{d.log.name}」，批注才会显示")
        else:
            out["notes"].append(f"新位置旁边没有批注文件「{d.log.name}」。旧的那个请一起搬过来；找不到的话，打开页面会问要不要用本机留的那一份补回来")
    out["versions"] = len(list((dst / "versions").glob("*.md"))) if (dst / "versions").is_dir() else 0
    out["accepted"] = d.accepted() is not None
    return out


def relink(d: Doc, oid: str) -> None:
    """页面上点「接上原来的记录」。只接 load 自己认出来的那一份。"""
    with WLOCK:
        hit = next((x for x in load(d)["loose"] or [] if x["id"] == oid and not x.get("unsure")), None)
        if not hit:
            raise NoteError("这份旧记录现在接不上了，可能已经处理过。页面已经更新", 409, code="done")
        _rekey(oid, hit["path"], d)


def start_here(d: Doc) -> None:
    """页面上点「就从现在这一版开始」：不接旧记录，把现在的正文当作认可的版本，照常往下记。"""
    with WLOCK:
        st = load(d)
        if st["loose"] is None:
            raise NoteError("已经处理过了。页面已经更新", 409, code="done")
        if st["strict"]:
            d.accept_text(st["text"])
        core.ensure_dir(d.home)
        (d.home / MIRROR).touch()
        d.mirror(st["events"])


# ---------------------------------------------------------------- 写正文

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


def change(d: Doc, st: dict, label: str, find, make, exact: bool = False, undo_event: str | None = None) -> tuple[list, list]:
    """所有改正文的动作都走这里。find(parts) → (i, j)；make(旧文字) → 新文字。返回改动前后的那几段。"""
    _linked(st)
    box = {}

    def build(old_text: str) -> str:
        parts = split(old_text)
        i, j = find(parts)
        a = parts[i]["start"]
        b = parts[j]["start"] if j < len(parts) else len(old_text)
        mid = make(old_text[a:b], parts, i, j)
        head, tail = old_text[:a], old_text[b:]
        if mid and tail and not mid.endswith("\n"):
            mid += "\n"
        if mid and head and not head.endswith("\n"):
            head += "\n"
        new_text = head + mid + tail
        region = _region(parts, new_text, i, j)
        if exact and [p["level"] for p in region] != [p["level"] for p in parts[i:j]]:
            raise NoteError("新文字里多了或少了标题，会把条目切断，所以没有写入", 422)
        rest = parts[j:]                                        # 改了上级标题，后面小标题的完整名字也会变
        moved = {o["key"]: n["key"] for o, n in zip(rest, split(new_text)[-len(rest):] if rest else []) if o["key"] != n["key"]}
        box.update(old=parts[i:j], new=region, moved=moved)
        return new_text

    old_text, new_text = d.write(build)
    if old_text == new_text:
        return box["old"], box["new"]
    acc_old = d.accepted() if st["strict"] else None
    if st["strict"]:                                           # 这一段的新内容就是用户认可的；别的段保持认可的旧版
        acc = split(d.accepted() or old_text)
        keys = [p["key"] for p in box["old"]]
        if keys:
            k = index(acc, keys[0])
            keep = [p for p in acc if p["key"] not in keys]
            k = sum(1 for p in acc[:k] if p["key"] not in keys) if k >= 0 else len(keep)
            d.accept_text(glue(keep[:k] + box["new"] + keep[k:]))
    was = {x["id"]: x for x in st["comments"] + st["hidden"] + st["suggestions"] + st["looks"]}
    went = follow(d, st, box["old"], box["new"], box["moved"], {p["key"] for p in split(new_text)})
    more = lambda x: {k: x[k] for k in ("row", "title", "lost") if x.get(k)} | ({"title": ""} if x.get("title") == "" else {})      # 「查过」的记录撤销时还要放回去的：行的名字、标题、对不上的记号
    remember(d, old_text, new_text, label, acc_old, undo_event,
             [{"to": i, "unit": was[i]["unit"], "anchor": was[i].get("anchor"), "was": was[i].get("was"), **more(was[i])} for i in went])
    return box["old"], box["new"]


def remember(d: Doc, old: str, new: str, label: str, acc: str | None, event: str | None = None, back: list = ()) -> None:
    """记下一次改动，好让用户撤销。acc / acc2 是改动前后用户认可的版本。"""
    s = UNDO.setdefault(d.id, [])
    gone = {p["id"] for p in split(old) if p["id"]} - {p["id"] for p in split(new)}
    if gone:                                                   # 删掉的编号记在本机，重启以后也不再用
        f = d.home / "used.json"
        core.write_json(f, sorted(gone | set(core.read_json(f, []))))
    s.append({"id": core.new_id("u"), "old": old, "new": new, "label": label, "event": event, "acc": acc, "acc2": None if acc is None else d.accepted(), "back": list(back)})
    del s[:-20]


def _hunks(P: list[dict], Q: list[dict]) -> list[tuple]:
    """P 怎样变成 Q：[(P 的起, 止, Q 的起, 止)]。整块多出或少掉、而两头的字又一样时（几个「解答」写得相同），让这一块从最高一级的标题开始。"""
    cut = lambda ps: [p["raw"].rstrip("\n") for p in ps]
    X, Y = cut(P), cut(Q)
    ops, head = [], lambda r: r.split("\n", 1)[0]
    for tag, i, j, k, l in difflib.SequenceMatcher(None, X, Y, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        while i < j and k < l and head(X[i]) == head(Y[k]):      # 标题没变、只是字变了的段，一段一段分开算
            ops.append((i, i + 1, k, k + 1))
            i, k = i + 1, k + 1
        tail = []
        while i < j and k < l and head(X[j - 1]) == head(Y[l - 1]):
            tail.insert(0, (j - 1, j, l - 1, l))
            j, l = j - 1, l - 1
        ops += ([(i, j, k, l)] if i < j or k < l else []) + tail
    out = []
    for n, (i, j, k, l) in enumerate(ops):
        if (i == j) != (k == l):
            Z, R, s, e = (Y, Q, k, l) if i == j else (X, P, i, j)
            lo = out[-1][1 if i < j else 3] if out else 0
            hi = ops[n + 1][0 if i < j else 2] if n + 1 < len(ops) else len(Z)
            top = lambda s, e: R[s]["level"] == min(p["level"] for p in R[s:e])
            for step in (-1, 1):
                t = 0
                while not top(s + t, e + t) and (lo < s + t and Z[s + t - 1] == Z[e + t - 1] if step < 0 else e + t < hi and Z[s + t] == Z[e + t]):
                    t += step
                if top(s + t, e + t):
                    i, j, k, l = i + t, j + t, k + t, l + t
                    break
        out.append((i, j, k, l))
    return out


def carry(base: str, a: str, b: str) -> str | None:
    """base 改成了 a，别处又从 base 改成了 b：把两边的改动合到一起。两边动了同一段、或者会跑到别的标题下面，就返回 None。"""
    if b == base:
        return a
    if a == base:
        return b
    X, A, B = (split(t) for t in (base, a, b))
    hunks, same = [], {}
    for n, Y in enumerate((B, A)):
        at = d = 0
        hs = _hunks(X, Y)
        for i, j, k, l in hs + [(len(X), len(X), len(Y), len(Y))]:
            if n == 0:
                same.update({m: (Y[m + d]["raw"], m + d == len(Y) - 1) for m in range(at, i)})
            at, d = j, l - j
        for i, j, k, l in hs:
            up = []                                            # 这一块里每一段的上级标题：在块里就不用查，在外面的记下是 base 的哪一段
            for m in range(k, l):
                q = next((q for q in range(m - 1, -1, -1) if Y[q]["level"] < Y[m]["level"]), -1)
                if i == j and 0 <= q < k:
                    back = next((q - (l2 - j2) for i2, j2, k2, l2 in reversed(hs) if l2 <= q), q)
                    inside = any(k2 <= q < l2 for i2, j2, k2, l2 in hs)
                    q = None if inside else back
                else:
                    q = None
                up.append(q)
            hunks.append((i, j, n, [(Y[m]["raw"], m == len(Y) - 1, Y[m]["level"], u) for m, u in zip(range(k, l), up)]))
    hunks.sort(key=lambda h: (h[0], h[1], -h[3][0][2] if h[3] else 0, -h[2]))      # 插在同一处：小标题在前，大标题在后；同级的，原来就有的在前
    out, p = [], 0                                             # (文字, 原来是不是最后一段, 级别, base 的哪几段, 上级应该是 base 的哪一段)
    keep = lambda m: (*same.get(m, (X[m]["raw"], m == len(X) - 1)), X[m]["level"], range(m, m + 1), None)
    for i, j, n, new in hunks:
        if i < p:
            return None
        out += [keep(m) for m in range(p, i)] + [(r, last, lv, range(i, j), u) for r, last, lv, u in new]
        p = j
    out += [keep(m) for m in range(p, len(X))]
    for n, (_, _, lv, _, u) in enumerate(out):
        if u is not None and u not in next((o[3] for o in reversed(out[:n]) if o[2] < lv), ()):
            return None
    raws = [o[0] if n == len(out) - 1 else o[0].rstrip("\n") + "\n\n" if o[1] else o[0] if o[0].endswith("\n") else o[0] + "\n" for n, o in enumerate(out)]
    text = "".join(raws)
    ps = split(text)
    if [q["raw"] for q in ps] != raws or any(q.get("dup") for q in ps) and not any(q.get("dup") for q in B):      # 拼起来会切错段，或者编号撞了
        return None
    return text


def follow(d: Doc, st: dict, old: list[dict], new: list[dict], moved: dict | None = None, now: set | None = None, skip: set = frozenset()) -> list[str]:
    """正文改过以后，让批注跟着走，并记下新的位置。返回挪动了哪几条。old / new 是改动前后的那几段，now 是现在全文有哪些段。"""
    out = []
    okeys, moved, now = {p["key"]: p for p in old}, dict(moved or {}), now or set()
    shown = {p["key"]: p for p in st["parts"]}
    if new and old and index(new, old[0]["key"]) < 0:
        moved[old[0]["key"]] = new[0]["key"]
    nkeys = {p["key"] for p in new}
    for k in okeys:                                            # 删掉的那段，名字被后面同名的一段接走了：批注不能跟着跑到别人那里
        if k not in nkeys and k not in moved and k in now:
            moved[k] = f"{k}  （已删除）"
    for x in st["comments"] + st["hidden"] + [s for s in st["suggestions"] if s["state"] == "open"]:
        if x["id"] not in skip and x["unit"] in moved and (x["unit"] not in okeys or not x.get("anchor") or x["unit"] not in nkeys):
            out.append({"id": core.new_id("n"), "at": core.now(), "by": "tool", "t": "anchor", "to": x["id"],
                        "unit": moved[x["unit"]], "anchor": x.get("anchor")})
    for c in st["comments"] + st["hidden"]:
        pos = c["pos"]
        if c["id"] in skip or pos.get("unit") not in okeys or not c["anchor"]:
            continue
        if shown[pos["unit"]].get("locked") or shown[pos["unit"]]["hash"] != okeys[pos["unit"]]["hash"]:
            continue                                           # 页面上显示的不是磁盘上这一版，位置不能套过去
        o = okeys[pos["unit"]]["raw"]
        n = new[index(new, pos["unit"])] if index(new, pos["unit"]) >= 0 else None
        a = make_anchor(o, pos["s"], pos["e"], c["anchor"].get("view")) if "s" in pos else c["anchor"]
        best = None
        for p in ([n] if n else []) + [p for p in new if p is not n]:
            s, x, y = locate(p["raw"], a)
            if s == "ok":
                best = (p, x, y, False)
                break
        if not best and n and "s" in pos:
            raw = n["raw"]
            l = core._common_prefix(o, raw)
            r = min(core._common_suffix(o, raw), len(o) - l, len(raw) - l)
            if pos["e"] <= l:
                best = (n, pos["s"], pos["e"], False)
            elif pos["s"] >= len(o) - r:
                k = len(raw) - len(o)
                best = (n, pos["s"] + k, pos["e"] + k, False)
            else:
                s, x, y = locate(raw, a)
                if s == "changed":
                    best = (n, x, y, True)
        if best:
            p, x, y, changed = best
            na = make_anchor(p["raw"], x, y, None if changed else a.get("view"))
            if p["key"] != c["unit"] or any(na.get(k) != c["anchor"].get(k) for k in ("quote", "pre", "suf")):
                e = {"id": core.new_id("n"), "at": core.now(), "by": "tool", "t": "anchor", "to": c["id"], "unit": p["key"], "anchor": na}
                if changed or pos["st"] == "changed":
                    e["was"] = c["was"] or c["anchor"].get("view") or c["anchor"]["quote"]
                out.append(e)
    nparts, rows = {p["key"]: p for p in new}, {}
    for l in st.get("looks", []):                              # 「查过」的记录也跟着走：条目换了名字、标题在这里改了，或者表格里那一行换了名字
        if l["id"] in skip:
            continue
        o, unit, e = okeys.get(l["unit"]), moved.get(l["unit"], l["unit"]), {}
        n = nparts.get(unit)
        if o and n and l["title"] == look_title(o) != look_title(n):      # 记的就是这一条，标题是在工具里改的：还是它，记下新标题
            e["title"] = look_title(n)
        if o and n and l["row"] and not l["lost"]:
            if (l["unit"], l["row"]) not in rows:              # 同一行查过很多次：只算一遍
                rows[l["unit"], l["row"]] = row_after(l["row"], o["raw"], n["raw"])
            row = rows[l["unit"], l["row"]]
            e.update({"lost": True} if row is None else {"row": row} if row != row_key(l["row"]) else {})
        if unit != l["unit"] or e:
            out.append({"id": core.new_id("n"), "at": core.now(), "by": "tool", "t": "anchor", "to": l["id"], "unit": unit, **({"lost": True} if l["lost"] else {}), **e})
    done = {e["to"] for e in out} | set(skip)
    for x in st["comments"] + st["hidden"] + [s for s in st["suggestions"] if s["state"] == "open"]:      # 还写着 1.1 版的旧名字：趁标题没变先记成新名字
        if x.get("alias") and x["id"] not in done:
            out.append({"id": core.new_id("n"), "at": core.now(), "by": "tool", "t": "anchor", "to": x["id"], "unit": x["unit"], "anchor": x.get("anchor")})
    d.append(*out)
    return list({e["to"]: 1 for e in out})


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


def save(d: Doc, key: str, base: str, text: str) -> None:
    """用户在页面里改一段。"""
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        text = clean_text(text, core.MAX_MD).strip("\n")
        if not text.strip():
            raise NoteError("内容是空的。要删掉这一段，请用「删除」")
        if p["level"] and not core.HEAD.match(text.split("\n")[0]):
            raise NoteError("第一行要保留标题（以 # 开头）")

        def make(old, parts, i, j):
            if parts[i]["hash"] != base:
                raise NoteError("这一段刚刚被别处改过，没有保存。你的文字还在", 409, code="conflict", current=parts[i]["raw"])
            return text + (re.search(r"\n*\Z", old)[0] or "\n")
        if p["id"] and split(text)[0]["id"] != p["id"]:
            raise NoteError(f"标题里的编号 {p['id']} 要保留，批注靠它找位置")
        text = _bars(text, p["raw"])
        change(d, st, "编辑", lambda ps: ((k := _need(ps, key)), k + 1), make)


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


def decide(d: Doc, sid: str, ok: bool, why: str = "", confirm: bool = False) -> None:
    """接受或退回一条建议。只有网页会调用。"""
    with WLOCK:
        st = load(d)
        s = next((x for x in st["suggestions"] if x["id"] == sid), None)
        if not s or s["state"] != "open":
            raise NoteError("这条建议已经处理过了", 409, code="done")
        if not ok:
            d.event("decide", "user", to=sid, ok=False, why=clean_text(why, 2000))
            return
        _unlocked(st, s["unit"])
        step = None
        if s["pos"]["touched"] and not confirm:
            raise NoteError("建议提出以后，这一段又改过。看一眼再点一次接受", 409, code="touched")
        if s["kind"] == "delete":
            _delete(d, st, s["unit"], sid)
        else:
            a, b = change(d, st, "接受建议", lambda ps: ((k := _need(ps, s["unit"])), k + 1),
                          lambda old, *_: apply_old_new(old, s["old"], s["new"]), exact=True, undo_event=sid)
            step = [a[0]["hash"], b[0]["hash"]]
        d.event("decide", "user", to=sid, ok=True, **({"step": step} if step else {}))


def _delete(d: Doc, st: dict, key: str, sid: str | None = None) -> None:
    _tree(st, key)
    change(d, st, "删除", lambda ps: ((k := _need(ps, key)), subtree(ps, k)), lambda *_: "", undo_event=sid)


def delete(d: Doc, key: str) -> None:
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        if not p["level"]:
            raise NoteError("文件开头这一段不能整段删除，请用编辑")
        _delete(d, st, key)


def undo(d: Doc, uid: str = "") -> None:
    """撤销一次改动：不写 uid 就是最近一次。只退回它动过的那几段，别处后来的改动留着。"""
    with WLOCK:
        s = UNDO.get(d.id) or []
        u = next((x for x in s if x["id"] == uid), None) if uid else s[-1] if s else None
        if not u:
            raise NoteError("这一处已经撤销过了，或者隔得太久了" if uid else "没有可以撤销的")
        st, late = load(d), NoteError("这一段后来又改过，不能只撤销这一次。先撤销后面那次改动", 409, code="late")
        acc0 = d.accepted() or ""
        acc = carry(u["acc2"], u["acc"], acc0) if u["acc"] is not None else carry(u["new"], u["old"], acc0) if st["strict"] else None      # 改的时候还没开「先同意再改」
        if u["acc"] is not None and acc is None:
            raise late

        def build(text):
            t = carry(u["new"], u["old"], text)
            if t is None:
                raise late
            return t
        now, then = d.write(build)
        if acc is not None:
            d.accept_text(acc)
        if u.get("event"):
            d.event("decide", "user", to=u["event"], ok=None, why="撤销")
        s.remove(u)
        d.append(*({"id": core.new_id("n"), "at": core.now(), "by": "tool", "t": "anchor", "back": True, **b} for b in u["back"]))
        a, b = split(now), split(then)                         # 那次改动以后才写的批注：只看真正变了的几段
        same = lambda x, y: x["level"] == y["level"] and x["hash"] == y["hash"]
        i = 0
        while i < min(len(a), len(b)) and same(a[i], b[i]):
            i += 1
        j = 0
        while j < min(len(a), len(b)) - i and same(a[-1 - j], b[-1 - j]):
            j += 1
        x, y = a[i:len(a) - j], b[i:len(b) - j]
        moved = {p["key"]: q["key"] for p, q in zip(x, y) if p["key"] != q["key"]} if len(x) == len(y) else {}
        moved |= {p["key"]: q["key"] for p, q in [*zip(a[:i], b[:i]), *zip(a[len(a) - j:], b[len(b) - j:])] if p["key"] != q["key"]}      # 同名的几段，编号会跟着变
        follow(d, st, x, y, moved, {p["key"] for p in b}, {e["to"] for e in u["back"]})


# ---------------------------------------------------------------- 外部改动、标签、新条目

def pending(d: Doc, key: str | None, keep: bool, seen: dict | None = None) -> None:
    """工具外的改动：保留新的，或恢复原来的。key=None 表示全部保留（不包括不见了的条目）。
    seen 是用户在卡片上看到的那一版（段名 → 版本）；之后又变过，就先让用户再看一眼。"""
    with WLOCK:
        st = load(d)
        todo = [p for p in st["pending"] if (p["key"] == key if key is not None else p["kind"] == "changed")]
        if not todo:
            raise NoteError("这处改动已经处理过了", 409, code="done")
        if seen is not None and any(seen.get(p["key"]) != p["v"] for p in todo):
            raise NoteError("刚才又被改了一次，请看一眼新的内容再决定", 409, code="conflict")
        if not keep and todo[0]["kind"] == "missing":          # 上级标题也不见了的，一起恢复，不然放回去会认不出来
            gone, i = {p["key"]: p for p in st["pending"] if p["kind"] == "missing"}, index(st["parts"], key)
            lv = st["parts"][i]["level"]
            for p in reversed(st["parts"][:i]):
                if 0 < p["level"] < lv:
                    lv = p["level"]
                    if p["key"] in gone:
                        todo.insert(0, gone[p["key"]])
        UNDO.pop(d.id, None)
        for t in todo:
            if keep:
                acc = split(d.accepted() or "")
                i = index(acc, t["key"])
                if i >= 0:
                    acc[i:i + 1] = [{**acc[i], "raw": t["new"]}] if t["kind"] == "changed" else []
                    d.accept_text(glue(acc))
            else:
                def build(text, t=t):
                    parts = split(text)
                    i = index(parts, t["key"])
                    if i >= 0:
                        a, b = parts[i]["start"], parts[i]["start"] + len(parts[i]["raw"])
                    else:
                        order = [p["key"] for p in st["parts"]]
                        a = 0
                        for k in reversed(order[:order.index(t["key"])]):
                            if (m := index(parts, k)) >= 0:
                                a = parts[m]["start"] + len(parts[m]["raw"])
                                break
                        b = a
                    head, mid, tail = text[:a], t["old"], text[b:]
                    if head and not head.endswith("\n"):
                        head += "\n"
                    if tail and not mid.endswith("\n"):
                        mid += "\n"
                    return head + mid + tail
                d.write(build)


def restore_all(d: Doc) -> None:
    """文件被清空或截断：整个换回认可的版本。"""
    with WLOCK:
        if not load(d)["danger"]:
            raise NoteError("文件的内容又回来了，没有恢复。页面已经更新", 409, code="done")
        acc = d.accepted()
        if acc is None:
            raise NoteError("没有可以恢复的版本")
        UNDO.pop(d.id, None)
        d.write(lambda _t: acc)


def set_mode(d: Doc, strict: bool, rev_: str | None = None) -> None:
    with WLOCK:
        if rev_ and rev_ != rev(d):
            raise NoteError("文件刚刚又变了，请看一眼再决定", 409, code="conflict")
        _linked(load(d))                                       # 不然打开开关就等于悄悄选了「从现在这一版开始」
        UNDO.pop(d.id, None)
        if strict:
            d.accept_text(d.read())
        d.event("mode", "user", strict=strict)


def label_line(raw: str, value: str) -> str:
    _, n = label_of(raw)
    lines = raw.split("\n")
    if n > 0:
        lines[n] = f"标签：{value}"
    else:
        lines[1:1] = [f"标签：{value}", ""] if len(lines) > 1 and lines[1].strip() else [f"标签：{value}"]
    return "\n".join(lines)


def row_cells(line: str) -> list[tuple[int, int]]:
    """表格一行里每一格的起止位置；公式里写成 \\| 的不算分隔。"""
    bars = [m.start() for m in re.finditer(r"(?<!\\)\|", line)]
    return [(a + 1, b) for a, b in zip(bars, bars[1:])]


def label_column(raw: str, n: int) -> int:
    """第 n 行所在的表格里，「标签」是第几列；没有就 -1。"""
    lines = raw.split("\n")
    k = n
    while k > 0 and "|" in lines[k - 1] and lines[k - 1].strip():
        k -= 1
    cells = [lines[k][a:b].strip() for a, b in row_cells(lines[k])]
    return cells.index("标签") if "标签" in cells and n > k + 1 else -1


def row_with_label(line: str, col: int, value: str) -> str:
    cells = row_cells(line)
    if col < 0 or col >= len(cells):
        raise NoteError("这一行没有「标签」这一格")
    a, b = cells[col]
    return line[:a] + f" {value} " + line[b:]


def set_label(d: Doc, key: str, value: str, row: int | None = None, base: str | None = None) -> None:
    if value not in LABELS and not (value == "" and row is not None):
        raise NoteError("标签只有必抄、待定、可删")
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        if base and base != p["hash"]:
            raise NoteError("这一段刚刚变过，请再点一次", 409, code="conflict")

        def make(old, *_):
            if row is None:
                return label_line(old, value)
            lines = old.split("\n")
            if not 0 < row < len(lines):
                raise NoteError("这一行不在了", 409)
            lines[row] = row_with_label(lines[row], label_column(old, row), value)
            return "\n".join(lines)
        change(d, st, "改标签", lambda ps: ((k := _need(ps, key)), k + 1), make, exact=True)


def used_text(d: Doc, text: str, ev: list[dict]) -> list[str]:
    """哪些地方的编号算用过：正文、认可的版本、批注记录，还有删掉了但还能撤销回来的。"""
    return [text, d.accepted() or ""] + [str(e.get("unit", "")) for e in ev] + core.read_json(d.home / "used.json", [])


def next_number(d: Doc, prefix: str, text: str, ev: list[dict]) -> int:
    """编号用过就不再用。"""
    seen = used_text(d, text, ev)
    nums = [int(m) for s in seen for m in re.findall(rf"(?<![A-Z]){re.escape(prefix)}-(\d{{1,3}})", s)]
    return max(nums, default=0) + 1


KINDS = ("知识点", "解答方法", "题目", "易错")            # 题型下面的分类，按这个顺序排
TO = tuple(k for k in KINDS if k != "题目")               # add 能放的；题目用 example 加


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
    lab, _ = label_of(raw)
    bad = lab not in (None, "", "待定")
    for n, line in enumerate(raw.split("\n")):
        if "|" in line and (c := label_column(raw, n)) >= 0:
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
    if ai and not core.is_sheet(text) and not core.is_sheet(d.accepted() or ""):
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


def merge_adds(d: Doc, st: dict) -> None:
    for a in [x for x in st["adds"] if x["state"] == "open"]:
        box = {}

        def build(text, a=a):
            parts = split(text)
            at, block, uid = compose(d, a, parts, text, st["events"])
            box["uid"] = uid
            return put_in(parts, text, at, block)
        try:
            key = core.body_hash(a["text"])
            old, new = d.write(build)
            if a["by"] == "user":
                remember(d, old, new, "加例题" if a["kind"] == "example" else "加条目", None)      # 认可的版本要等下一次 load 才跟上，撤销时再从它里面退掉
            e = d.event("merged", "tool", to=a["id"], unit=box["uid"], src=a["by"], body=key)
        except NoteError as x:
            e = d.event("refused", "tool", to=a["id"], why=str(x))
        st["events"].append(e)


def add(d: Doc, by: str, kind: str, unit: str, title: str, text: str, module: str = "", to: str = "") -> dict:
    """AI 或用户新加条目 / 例题。先检查一遍，真正写进正文由服务完成。"""
    a = {"kind": kind, "unit": unit, "title": title, "text": clean_text(text)} | ({"module": clean_text(module, 200)} if module else {}) | ({"to": to} if to else {})
    st = load(d)                                               # 和别的动作一样先读一遍：第一次碰这个文件时，本机的记录从这里开始
    t, ev = st["text"], st["events"]
    at, block, _ = compose(d, {**a, "by": by}, split(t), t, ev)
    put_in(split(t), t, at, block)
    return d.event("add", by, **a)


def attempt(d: Doc, key: str, md: str) -> None:
    """把「我的做法」放进例题，解答前面；没有这一栏就新建。"""
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        _tree(st, key)
        sub = "#" * min(6, p["level"] + 1)

        def make(old, parts, i, j):
            kids = parts[i:j]
            mine = next((q for q in kids if q["title"].startswith("我的做法")), None)
            sol = next((q for q in kids[1:] if re.match(r"解答(?!方法)|Lösung|Solution", q["title"], re.I)), None)
            base = parts[i]["start"]
            if mine:
                at = mine["start"] + len(mine["raw"]) - base
                return old[:at].rstrip("\n") + "\n\n" + md + "\n\n" + old[at:]
            at = (sol["start"] - base) if sol else len(old)
            return old[:at].rstrip("\n") + f"\n\n{sub} 我的做法\n\n{md}\n\n" + old[at:]
        change(d, st, "贴图", lambda ps: ((k := _need(ps, key)), subtree(ps, k)), make)


def insert_after(d: Doc, key: str, base: str, line: int, md: str) -> None:
    """在段内第 line 行之前插入一块（图片）。"""
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        if p["hash"] != base:
            raise NoteError("这一段刚刚变过，请再贴一次", 409, code="conflict")

        def make(old, *_):
            lines = old.split("\n")
            k = max(label_of(old)[1] + 1, 1 if p["level"] else 0, min(line, len(lines)))      # 不把标签行和标题隔开
            a, b = "\n".join(lines[:k]).rstrip("\n"), "\n".join(lines[k:]).lstrip("\n")
            return a + ("\n\n" if a else "") + md + ("\n\n" + b if b.strip() else "\n\n" if old.endswith("\n\n") else "\n")
        change(d, st, "贴图", lambda ps: ((k := _need(ps, key)), k + 1), make, exact=True)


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
        return suggest(d, by, unit, lines[hit[0]], row_with_label(lines[hit[0]], label_column(raw, hit[0]), value), why)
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


def label_rows(raw: str) -> list[tuple[int, str, str, tuple]]:
    """一段里能单独带标签的那些行：(行号, 第一格, 标签之外的那几格用「 | 」连起来, 第一格和标签之外的各格)。"""
    out = []
    for n, line in enumerate(raw.split("\n")):
        if "|" not in line:
            continue
        col, cells = label_column(raw, n), row_cells(line)
        side = (cells[:col] or cells[col + 1:]) if 0 <= col < len(cells) else []
        if side:
            rest = tuple(line[a:b].strip() for k, (a, b) in enumerate(cells) if k != col and (a, b) != side[0])
            out.append((n, line[side[0][0]:side[0][1]].strip(), " | ".join(line[a:b].strip() for a, b in side), rest))
    return out


def row_line(raw: str, name: str, rows: list | None = None) -> int:
    """名字说的是哪一行（段内行号）：正好有一行的第一格、或者标签之外的那几格，和它一模一样。对不上或不止一行就是 -1，不去猜。"""
    name = row_key(name)
    hit = [r[0] for r in (label_rows(raw) if rows is None else rows) if name in r[1:3]]
    return hit[0] if len(hit) == 1 else -1


def row_name(raw: str, line: int, rows: list | None = None) -> str:
    """给一行起个名字：第一格的字；第一格分不清是哪一行时，用标签之外的那几格。"""
    rows = label_rows(raw) if rows is None else rows
    me = next((r for r in rows if r[0] == line), None)
    if me is None:
        raise NoteError("这一行不能单独记：它不在带「标签」一列的表格里", 409)
    for name in me[1:3]:
        if name and row_line(raw, name, rows) == line:
            return name
    raise NoteError("这一行和别的行写得一样，分不清是哪一行，所以没有记")


def row_after(name: str, old: str, new: str) -> str | None:
    """在工具里改过这一段以后，原来叫 name 的那一行现在叫什么。old、new 是这一段改动前后的原文。
    还叫 name：返回 name（这个名字现在哪一行都对不上时也是：以后名字回来了还认）。只是换了名字：返回新名字。
    None：这个名字现在是另一行的了，原来那一行又认不出来——这些记录不能再按名字算到谁头上。
    认一行靠的是位置和别的格子里一模一样的字，不按「差不多」去猜；拿不准就宁可说对不上。
    「认得出的格子」指：原来这一列里只有这一行写着的字，现在原样还在。每一行都写着一样的字（比如出处都是同一本讲义）的格子，说明不了是哪一行。
    - 名字还在：就是它。除非那一行换了位置、别的格子也变了，里面倒有原来另一行的认得出的格子（或者别的格子和另一行整个一样），
      而那另一行的名字现在不指着它原来的内容了——那是名字被另一行接走了。
    - 名字不在了（或者被接走了）：只在行数没变时，看原来的位置。位置上是一个以前没有的名字：别的格子一字没动、或者有一格认得出的格子还在
      （名字是几格拼成的那种行，第一格没动也算），是它改了名字。位置上的名字以前就有：要别的格子全都没动，而且不是原来叫那个名字的一行
      整行搬过来的，才算。只有名字和标签两列的表格没有别的格子可对，改了名字就接不上。"""
    name, a, b = row_key(name), label_rows(old), label_rows(new)
    at = lambda raw, rows, n: next((i for i, r in enumerate(rows) if r[0] == row_line(raw, n, rows)), -1)
    k = at(old, a, name)
    if k < 0:
        return name

    def named(raw, rows, r):
        try:
            return row_name(raw, r[0], rows)
        except NoteError:
            return None
    once = collections.Counter((i, c) for m in a for i, c in enumerate(m[3]) if c)
    kept = lambda m, y: any(c and c == d and once[i, c] == 1 for i, (c, d) in enumerate(zip(m[3], y[3])))      # 原来只有 m 这一行写着的字，y 里原样还在
    whole = lambda m, y: any(m[3]) and m[3] == y[3]
    r, same, q = a[k], len(a) == len(b), at(new, b, name)
    if q >= 0:
        left = lambda m: (n := named(old, a, m)) is None or (i := at(new, b, n)) < 0 or b[i][3] != m[3]      # 那一行原来的名字，现在不指着同样的内容了
        if (same and q == k) or b[q][3] == r[3] or kept(r, b[q]) or not any(m is not r and (whole(m, b[q]) or kept(m, b[q])) and left(m) for m in a):
            return name
    if same:
        now = named(new, b, b[k])
        w = at(old, a, now) if now else -1
        if now and now != name and (whole(r, b[k]) or kept(r, b[k]) or bool(r[1]) and r[1] == b[k][1] if w < 0 else whole(r, b[k]) and r[3] != a[w][3]):
            return now
    return None if q >= 0 else name


def lookups(ev: list[dict]) -> list[dict]:
    """还算数的「查过」记录，按时间排。取消过的不算，但那一行记录还在文件里。
    title：记的时候条目的标题（没有这一项的是早先的记录，只按编号认）。lost：在工具里改表格时，这一行的名字给了另一行，对不上了。"""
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


WHY = {"gone": "这一段现在不在文件里了", "title": "编号还在，标题换了", "row": "表格的这一行现在没有了", "mixed": "改表格的时候，这一行的名字给了另一行，对不上了"}


def look_groups(looks: list[dict], parts: list[dict]) -> list[dict]:
    """按条目、按行合起来。here：现在还找得到原处。找不到的照样留着（here 是 False，why 说为什么），一条不丢，也不算到别人头上：
    gone 编号没有了；title 编号还在、标题不是记的时候那个了；row 表格的那一行没有了；mixed 那一行的名字给了另一行。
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
                rows[l["unit"]] = label_rows(raw)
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
        if not c["tags"] or (since and day(c["at"]) < since):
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


# ---------------------------------------------------------------- 图片

def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc", b"heif"):
        return ".heic"
    return None


def save_image(d: Doc, data: bytes) -> str:
    """存进 MD 旁边的 images/，返回相对路径。从不覆盖已有文件。"""
    ext = sniff(data)
    if not ext:
        raise NoteError("剪贴板里的不是图片，或者是认不出的格式（支持 PNG、JPEG、GIF、WebP、HEIC）", 415)
    folder = d.path.parent / "images"
    folder.mkdir(exist_ok=True)
    stem = f"IMG-{dt.datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
    if ext == ".heic":
        tmp = core.ensure_dir(d.home / "tmp") / (stem + ".heic")
        tmp.write_bytes(data)
        out = tmp.with_suffix(".jpg")
        try:
            r = subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", str(tmp), "--out", str(out)], capture_output=True, timeout=40)
            if r.returncode or not out.exists():
                raise NoteError("这张 HEIC 图片转换失败。可以在 iPad 上把截图格式改成 SDR 再试", 415)
            data, ext = out.read_bytes(), ".jpg"
        finally:
            tmp.unlink(missing_ok=True)
            out.unlink(missing_ok=True)
    name = stem + ext
    with open(folder / name, "xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    copy = core.ensure_dir(d.home / "images") / name
    copy.write_bytes(data)
    return f"images/{name}"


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
