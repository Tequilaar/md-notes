"""MD 批注 · 服务和命令行的兼容入口，协调正文写入和撤销。"""
from __future__ import annotations

import re
import mdnote_core as core
import mdnote_guard as guard
import mdnote_proposals as proposals
import mdnote_practice as practice
import mdnote_collect as collect
import mdnote_retest as retest
import mdnote_structure as structure
from mdnote_round_sheet import check_round_sheet, check_round_document, check_default as check
from mdnote_proposals import add, begin, accept_external, accept_current, decide_add
from mdnote_document import maintain
from mdnote_core import (Doc, LABELS, NoteError, WLOCK, clean_text, index, label_of, split, subtree)
from mdnote_tables import (
    KINDS, TO, _ATX, _BULLET, _FENCE_AT, _HR, _HTML, _HTML_NAMES, _HTML_TAG, _ORDERED, _PIPE, _REF,
    _ROW_PREFIX, _SHUT, _bars, _breaks, _fence_end, _html_end, _ind, _label_tables, _math_end, _split,
    _start, _strip, _table_at, apply_old_new, label_cell_ok, label_column, label_counts, label_line,
    label_rows, row_cells, row_with_label)
from mdnote_lookups import (
    TAGS, TAG_TIPS, TWICE, WHY, _local, day, known_tags, look_groups, look_rows, look_table, look_title,
    looks_view, lookups, row_after, row_key, row_line, row_name, tags_of)
from mdnote_threads import (
    glue, place, place_suggestion, sheet, threads, tree_hash)
from mdnote_entries import (
    _own_labels, _region, check_body, compose, find_code, kinds_in, next_number, put_in, slot, used_text)
from mdnote_history import (
    UNDO, _hunks, carry, follow, remember)
from mdnote_storage import (
    GONE, MIRROR, OLD_DRAFT, SANDBOX, SPARE, _drafts, _fold, _linked, _mirror_ids, _old_id, _old_texts,
    _places, _rekey, _same, _unlike, alike, forget, moved, orphans, rev, save_drafts, save_image, sniff,
    unlinked)
from mdnote_document import (
    _try, load, relink, start_here)
from mdnote_comments import (
    _again, _known, _need, _tree, _unlocked, comment, look, reanchor, reply, resolve, simple, suggest,
    suggest_delete, suggest_label, tag, unlook, unremove)


KEEP = True          # 「认可的版本」只由网页服务更新；命令行只读，设成 False，免得两边同时写


def open_document(d: Doc):
    with WLOCK:
        begin(d)
        maintain(d)
        return view(d)


def view(d: Doc):
    """纯读取。内容与页码来自同一次稳定的快照。"""
    with WLOCK:
        for _ in range(4):
            start = rev(d)
            result = _snapshot(d)
            if start == result["rev"] == rev(d):
                return result
        raise NoteError("文件还在变化，请稍后刷新", 409)


def _reading(st):
    """只为页面投影展示段。未认可的磁盘版本仅用于判断格式切换。"""
    parts = st["parts"]
    locked = {p["key"] for p in parts if p.get("locked")}
    review = bool(locked or st["pending"])
    text = core.joined(parts)
    if "format" not in text.lower() and not review:
        return None
    src = split(text) if review else parts
    book = structure.parse(text, src)
    mismatch = [(p["key"], p["raw"]) for p in src] != [(p["key"], p["raw"]) for p in parts]
    # 早期小抄只有无版本号的声明。仅在原有标签布局明确、文件头未切换时沿用旧页面。
    # 这条兼容规则不让旧稿通过新版检查，也不接收未知版本、混合声明或四级知识点。
    if book["schema"] == "plain" and not book["valid"] and not mismatch and parts and \
            parts[0]["key"] == core.FRONT and core.FRONT not in locked:
        fields = re.findall(r"(?im)^[ \t]*format\b.*$", parts[0]["raw"])
        if fields == ["format: cheatsheet"] and sheet(parts) and any(
                p["level"] in (3, 5) and core.is_item(p) and label_of(p["raw"])[0] for p in parts):
            return None
    if book["valid"] and book["schema"] != "v2":
        if not review or practice.projection(split(st["text"])) is None:
            return None
        mismatch = True
    result = dict(schema=book["schema"], valid=book["valid"], snapshot=book["snapshot"], by_key={}, by_id={}, ref_by={},
                  combined_key=None, appendix_key=None, duplicates=[], diagnostics=book["diagnostics"])
    if mismatch or core.FRONT in locked:
        result.update(schema="v2" if book["schema"] == "v2" else "plain",
                      valid=False, diagnostics=structure.blocked_view(text))
        return result
    objects = book["by_key"]
    result["duplicates"] = sorted(book["duplicates"])
    # 题干与两个可选子段共用核对状态。外部新增不能给原本的断链提供凭据。
    blocked = {x["id"] for k, x in objects.items() if not x["valid"] or k in locked
               or x.get("answer_key") in locked or x.get("attempt_key") in locked}
    for x in objects.values():
        if x["parent_id"] in blocked:
            blocked.add(x["id"])
    for k, x in objects.items():
        uid, kind = x["id"], x["kind"]
        row = {name: v for name, v in x.items() if name not in ("title", "key", "hash", "level", "line")}
        result["by_key"][k] = row
        if uid not in blocked and uid in book["by_id"]:
            if kind in ("combined", "appendix"):
                result[kind + "_key"] = k
            elif kind in ("module", "block", "point", "single", "synthesis", "method", "entry"):
                result["by_id"][uid] = k
        if "mask_candidate" in row:
            related = [uid, row["primary_point"], *row["related_points"], *row["method_refs"]]
            row["mask_candidate"] = x["mask_candidate"] and blocked.isdisjoint(related)
        if uid in blocked:
            row["valid"] = False
        if kind == "answer":
            # 归属在题目上，实际尾行在解答里。只把该段内的范围交给渲染器。
            parent = book["by_id"].get(x["parent_id"])
            if parent and parent["answer_key"] == k:
                row["meta_range"] = parent["meta_range"]
    for uid, edges in book["ref_by"].items():
        for edge in edges:
            if uid not in blocked and edge["from_id"] not in blocked:
                result["ref_by"].setdefault(uid, []).append(dict(from_id=edge["from_id"], kind=edge["kind"]))
    return result


def _snapshot(d: Doc) -> dict:
    with WLOCK:
        st = load(d)
        review = proposals.decorate(d, st)
        try:
            report = practice.stats(st)
        except NoteError as err:
            st["problems"].append(str(err) + "。二轮统计已暂停，仍可查看正文和批注。")
            report = None
        pages = None if report else practice.sections(st["parts"])
        reading = _reading(st)
        legacy = reading is None and sheet(st["parts"])
        und = (UNDO.get(d.id) or [None])[-1]
        if und and carry(und["new"], und["old"], st["text"]) is None:
            und = None
        drafts = core.read_json(d.home / "drafts.json", {})
        return {
            **review, "practice": report, "pages": pages, "id": d.id, "path": str(d.path), "name": d.path.stem, "dir": str(d.path.parent), "log": d.log.name, "rev": rev(d),
            "strict": st["strict"], "danger": st["danger"], "problems": st["problems"], "notes": st["notes"],
            "sheet": legacy, "structure": reading,
            "collect": collect.project(st, reading),
            "counts": label_counts(st["parts"]) if legacy else None,      # 每个标签有几条、几行：只在这里数，页面不自己数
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


def change(d: Doc, st: dict, label: str, find, make, exact: bool = False, undo_event: str | None = None,
           *, isolate: bool = False) -> tuple[list, list]:
    """所有改正文的动作都走这里。find(parts) → (i, j)；make(旧文字) → 新文字。返回改动前后的那几段。"""
    _linked(st)
    if any(n["kind"] == "lost" for n in st["notes"]):
        raise NoteError("请先补回缺失的记录，再改正文", 409)
    acc_old = d.accepted() if st["strict"] else None
    if st["strict"] and acc_old is None:
        raise NoteError("请先打开文件并核对认可版本", 409)
    reference = split(acc_old) if acc_old is not None else []
    by_key = {p["key"]:p for p in reference}
    d.log_here()                                               # 批注的位置要跟着记：记不了就先不动正文
    box = {}

    def build(old_text: str) -> str:
        if st.get("guard") and (old_text != st["text"] or proposals.base(d, st) != st["guard"]):
            raise NoteError("保存时内容已变化，请刷新后重看差异", 409)
        parts = split(old_text)
        i, j = find(parts)
        seen = split(st["text"])                               # 要动的这几段得和动手之前看到的一样：别的程序刚好在中间写过，就先让用户看一眼
        x, y = find(seen)
        if [p["hash"] for p in parts[i:j]] != [p["hash"] for p in seen[x:y]]:
            raise NoteError("这一段刚刚被别处改过，这次没有写入。请看一眼再试一次", 409, code="conflict", current=parts[i]["raw"])
        if st["strict"] and (d.accepted() != acc_old or any(
                p["key"] not in by_key or by_key[p["key"]]["hash"] != p["hash"]
                for p in parts[i:j])):
            raise NoteError("这一段或上级标题尚未核对，请先处理外部改动", 409)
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
    if st["strict"]:                                           # 这一段的新内容就是用户认可的；别的段保持认可的旧版
        acc = reference
        keys = [p["key"] for p in box["old"]]
        if keys:
            k = index(acc, keys[0])
            keep = [p for p in acc if p["key"] not in keys]
            k = sum(1 for p in acc[:k] if p["key"] not in keys) if k >= 0 else len(keep)
            d.accept_text(glue(keep[:k] + box["new"] + keep[k:]))
    practice.follow_titles(d, st, box["old"], box["new"])
    was = {x["id"]: x for x in st["comments"] + st["hidden"] + st["suggestions"] + st["looks"]}
    went = follow(d, st, box["old"], box["new"], box["moved"], {p["key"] for p in split(new_text)},
                  isolate=isolate)
    more = lambda x: {k: x[k] for k in ("row", "title", "lost") if x.get(k)} | ({"title": ""} if x.get("title") == "" else {})      # 「查过」的记录撤销时还要放回去的：行的名字、标题、对不上的记号
    remember(d, old_text, new_text, label, acc_old, undo_event,
             [{"to": i, "unit": was[i]["unit"], "anchor": was[i].get("anchor"), "was": was[i].get("was"), **more(was[i])} for i in went],
             {l["id"] for l in st["looks"] if l["unit"] in {p["key"] for p in box["old"]}} - set(went), isolate=isolate)
    return box["old"], box["new"]


def save(d: Doc, key: str, base: str, text: str) -> None:
    """用户在页面里改一段。"""
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        text = clean_text(text, core.MAX_MD).strip("\n")

        def make(old, parts, i, j):
            if parts[i]["hash"] != base:
                raise NoteError("这一段刚刚被别处改过，没有保存。你的文字还在", 409, code="conflict", current=parts[i]["raw"])
            mid = guard.edit(d, st, parts, i, text + (re.search(r"\n*\Z", old)[0] or "\n"))
            if not text.strip():
                raise NoteError("内容是空的。要删掉这一段，请用「删除」")
            if p["level"] and not core.HEAD.match(text.split("\n")[0]):
                raise NoteError("第一行要保留标题（以 # 开头）")
            if p["id"] and split(text)[0]["id"] != p["id"]:
                raise NoteError(f"标题里的编号 {p['id']} 要保留，批注靠它找位置")
            return mid
        text = _bars(text, p["raw"])
        change(d, st, "编辑", lambda ps: ((k := _need(ps, key)), k + 1), make)


def decide(d: Doc, sid: str, ok: bool, why: str = "", confirm: bool = False, *, seen=None) -> None:
    """接受或退回一条建议。只有网页会调用。"""
    if type(ok) is not bool:
        raise NoteError("请明确批准或拒绝", 409)
    with WLOCK:
        st = load(d)
        s = next((x for x in st["suggestions"] if x["id"] == sid), None)
        if not s or s["state"] != "open":
            raise NoteError("这条建议已经处理过了", 409, code="done")
        if seen is not None:
            st["guard"] = proposals.base(d, st)
            proposals.validate(seen, proposals.review_suggestion(st, s, st["guard"]), rejecting=not ok)
            confirm = True
        if not ok:
            d.event("decide", "user", to=sid, ok=False, why=clean_text(why, 2000))
            return
        proposals.check_write(d, st)
        _unlocked(st, s["unit"])
        step = None
        if s["pos"]["touched"] and not confirm:
            raise NoteError("建议提出以后，这一段又改过。看一眼再点一次接受", 409, code="touched")
        if s["kind"] == "delete":
            _delete(d, st, s["unit"], sid)
        else:
            def replace(old, parts, i, j):
                return guard.edit(d, st, parts, i, apply_old_new(old, s["old"], s["new"]))
            a, b = change(d, st, "接受建议", lambda ps: ((k := _need(ps, s["unit"])), k + 1),
                          replace, exact=True, undo_event=sid)
            step = [a[0]["hash"], b[0]["hash"]]
        d.event("decide", "user", to=sid, ok=True, **({"step": step} if step else {}))


def _delete(d: Doc, st: dict, key: str, sid: str | None = None) -> None:
    _tree(st, key)
    change(d, st, "删除", lambda ps: ((k := _need(ps, key)), subtree(ps, k)),
           lambda old, ps, i, j: guard.remove(d, st, ps, i, j), undo_event=sid)


def delete(d: Doc, key: str, seen=None) -> None:
    with WLOCK:
        st = load(d)
        p = _unlocked(st, key)
        if not p["level"]:
            raise NoteError("文件开头这一段不能整段删除，请用编辑")
        if seen is not None:
            st["guard"] = proposals.base(d, st)
            if st["guard"] != seen.get("stamp"):
                raise NoteError("删除范围已变化，请重新查看", 409)
        _delete(d, st, key)


def undo(d: Doc, uid: str = "") -> None:
    """撤销一次改动：不写 uid 就是最近一次。只退回它动过的那几段，别处后来的改动留着。"""
    with WLOCK:
        s = UNDO.get(d.id) or []
        u = next((x for x in s if x["id"] == uid), None) if uid else s[-1] if s else None
        if not u:
            raise NoteError("这一处已经撤销过了，或者隔得太久了" if uid else "没有可以撤销的")
        d.log_here()
        st, late = load(d), NoteError("这一段后来又改过，不能只撤销这一次。先撤销后面那次改动", 409, code="late")
        _linked(st)
        if st["notes"]:
            raise NoteError("请先补回缺失的记录，再撤销", 409)
        acc0 = d.accepted() or ""
        acc = carry(u["acc2"], u["acc"], acc0) if u["acc"] is not None else carry(u["new"], u["old"], acc0) if st["strict"] else None      # 改的时候还没开「先同意再改」
        if st["strict"] and acc is None:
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
        same = lambda x, y: x["level"] == y["level"] and x["hash"] == y["hash"] and (not u.get("isolate") or x["key"] == y["key"])
        i = 0
        while i < min(len(a), len(b)) and same(a[i], b[i]):
            i += 1
        j = 0
        while j < min(len(a), len(b)) - i and same(a[-1 - j], b[-1 - j]):
            j += 1
        x, y = a[i:len(a) - j], b[i:len(b) - j]
        moved = {p["key"]: q["key"] for p, q in zip(x, y) if p["key"] != q["key"]} if not u.get("isolate") and len(x) == len(y) else {}
        moved |= {p["key"]: q["key"] for p, q in [*zip(a[:i], b[:i]), *zip(a[len(a) - j:], b[len(b) - j:])] if p["key"] != q["key"]}      # 同名的几段，编号会跟着变
        practice.follow_titles(d, st, x, y)
        follow(d, st, x, y, moved, {p["key"] for p in b}, {e["to"] for e in u["back"]} | u["still"],
               isolate=u.get("isolate", False))


# ---------------------------------------------------------------- 外部改动、标签、新条目

def pending(d: Doc, key: str | None, keep: bool, seen: dict | None = None, *, request=None) -> None:
    """工具外的改动：保留新的，或恢复原来的。key=None 表示全部保留（不包括不见了的条目）。
    seen 是用户在卡片上看到的那一版（段名 → 版本）；之后又变过，就先让用户再看一眼。"""
    if type(keep) is not bool:
        raise NoteError("请明确保留还是恢复", 409)
    with WLOCK:
        st = load(d)
        proposals.verified(d, st, request)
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
                if t.get("renamed"):
                    # reconcile 已核对除这一行标题以外没有其他变动。
                    proposals.verified(d, st, request)
                    d.accept_text(st["text"])
                    continue
                acc = split(d.accepted() or "")
                i = index(acc, t["key"])
                if i >= 0:
                    acc[i:i + 1] = [{**acc[i], "raw": t["new"]}] if t["kind"] == "changed" else []
                    d.accept_text(glue(acc))
            else:
                def build(text, t=t):
                    if text != st["text"]:
                        raise NoteError("外部内容已变化，请重看", 409)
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
                _, st["text"] = d.write(build)


def restore_all(d: Doc, request=None) -> None:
    """文件被清空或截断：整个换回认可的版本。"""
    with WLOCK:
        st = load(d)
        proposals.verified(d, st, request)
        if not st["danger"]:
            raise NoteError("文件的内容又回来了，没有恢复。页面已经更新", 409, code="done")
        acc = d.accepted()
        if acc is None:
            raise NoteError("没有可以恢复的版本")
        def restore(text):
            proposals.verified(d, st, request)
            if text != st["text"]:
                raise NoteError("正文已经变化，未恢复", 409)
            return acc
        d.write(restore)
        UNDO.pop(d.id, None)


def set_mode(d: Doc, strict: bool, rev_: str | None = None, request=None) -> None:
    if type(strict) is not bool:
        raise NoteError("请明确是否开启保护", 409)
    with WLOCK:
        if rev_ and rev_ != rev(d):
            raise NoteError("文件刚刚又变了，请看一眼再决定", 409, code="conflict")
        st = load(d)
        proposals.verified(d, st, request)
        _linked(st)                                       # 不然打开开关就等于悄悄选了「从现在这一版开始」
        d.log_here()
        if strict and st["strict"] and d.accepted() is not None:
            return  # 重复开启不能顺便认可别的程序写入的内容。
        UNDO.pop(d.id, None)
        if strict:
            d.accept_text(st["text"])
        d.event("mode", "user", strict=strict)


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
            col = label_column(old, row)
            if col >= 0:
                label_cell_ok(lines[row], col)
            lines[row] = row_with_label(lines[row], col, value)
            return "\n".join(lines)
        change(d, st, "改标签", lambda ps: ((k := _need(ps, key)), k + 1), make, exact=True)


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
