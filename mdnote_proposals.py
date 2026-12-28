"""审批预览、旧请求保护与明确的新增写入。读取不会初始化或迁移。"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re

import mdnote_core as core
from mdnote_core import Doc, NoteError, WLOCK, index, split, subtree
from mdnote_document import load, prepare
from mdnote_entries import compose, put_in
from mdnote_history import UNDO, remember
from mdnote_storage import _linked
from mdnote_tables import apply_old_new
from mdnote_threads import glue


def digest(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def base(d, st):
    return digest(d.id, st["text"], d.accepted(), st["strict"])


def verified(d, st, request):
    if st.get("mode_conflict"):
        raise NoteError("请先核对两份保护记录",409)
    if request is not None and (request.get("stamp") != base(d, st) or d.read() != st["text"]):
        raise NoteError("文件有变化，请重新查看", 409)


def validate(seen, preview, *, rejecting=False):
    if not seen or not preview or (preview.get("blocked") and not rejecting) or any(
            not seen.get(k) or seen[k] != preview.get(k) for k in ("seen_base", "seen_diff_hash")):
        raise NoteError("内容或位置已经变化，请刷新后查看完整差异再决定", 409, code="stale")


def preview(stamp, sid, unit, before, after, where):
    return dict(seen_base=stamp, seen_diff_hash=digest(sid, unit, before, after, where),
                before=before, after=after, where=where)


def check_write(d, st, *, reviewing=False):
    _linked(st)
    d.log_here()
    if (st["danger"] and not reviewing) or st["strict"] and d.accepted() is None:
        raise NoteError("请先在页面核对文件与认可版本", 409)
    if any(n["kind"] == "lost" for n in st["notes"]):
        raise NoteError("有记录缺失，请先核对本机副本", 409)
    if st["conflicts"]:
        raise NoteError("同一记录编号对应不同内容，请先核对批注文件与副本", 409)


def already_present(st, a):
    # 旧版会补编号、标题及表格转义。标题相同也须先核对，不推断为同一次写入。
    def title(p):
        return p["title"].removeprefix(p.get("id") or "").lstrip(" ·：:")
    return a["text"].strip() in st["text"] or any(title(p) == a["title"].strip() for p in st["parts"])


def legacy_time(a):
    try:
        instant = dt.datetime.strptime(a["at"], "%Y-%m-%dT%H:%M:%S.%fZ")
        after = (instant + dt.timedelta(milliseconds=1)).isoformat(timespec="milliseconds") + "Z"
        if after > a["at"]:
            return after
    except (ValueError, OverflowError):
        pass
    raise NoteError("旧条目时间无法核对，请检查原记录", 409)


def legacy_guard(d: Doc):
    """只为未决旧请求补一条兼容标记。新版从原 add 本身还原提议。"""
    with WLOCK:
        st = load(d)
        legacy = [a for a in st["adds"] if a["t"] == "add" and a["state"] == "open"]
        if not legacy or st["loose"] is not None or st["conflicts"] or st["notes"] or d.log_away() or (st["strict"] and d.accepted() is None):
            return
        try:
            d.log_here()
        except NoteError:
            return
        have = {e["id"]: e for e in st["events"]}
        for a in legacy:
            if already_present(st, a):
                continue
            try:
                at = legacy_time(a)
            except NoteError:
                continue
            mid = "legacy-" + digest(a["id"])[:24]
            if mid not in have and a["at"] < at:
                d.append(dict(t="refused", id=mid, at=at, to=a["id"], by="tool", migrated=True,
                              why="已转为待审批，请在新版查看。"))


def idle(d, st, plan):
    acc = d.accepted() if st["strict"] else None
    return digest(st["text"]) == plan["before"] and digest(acc) == plan["accepted_before"]


def recover(d, st):
    """只补全可以用正文与认可版共同证明的完成记录。不在读取时调用。"""
    if st["notes"] or st["conflicts"] or st["loose"] is not None:
        return
    done = {e.get("to") for e in st["events"] if e["t"] in ("merged", "refused") and not e.get("migrated")}
    for p in st["events"]:
        if p["t"] != "add_prepare" or p["to"] in done:
            continue
        if p["after"] != digest(st["text"]) or (st["strict"] and p["accepted_after"] != digest(d.accepted())):
            continue
        d.event("merged", "tool", to=p["to"], unit=p["unit"], src=p.get("author", "tool"), recovered=True)
        done.add(p["to"])


def begin(d):
    with WLOCK:
        prepare(d)
        legacy_guard(d)
        recover(d, load(d))


def plan_add(d, st, a):
    parts = split(st["text"])
    at, block, uid = compose(d, a, parts, st["text"], st["events"])
    new = put_in(parts, st["text"], at, block)
    acc = d.accepted() if st["strict"] else None
    if acc is None or acc == st["text"]:
        accepted = new
    else:
        # 未决改动不应借新增被认可。两份文档独立定位同一个目标。
        ref = split(acc)
        here, body, number = compose(d, a, ref, acc, st["events"])
        if uid != number or block != body:
            raise NoteError("这处还有未决定的外部改动，请先核对再新增", 409)
        accepted = put_in(ref, acc, here, block)
        if lineage(split(new)).get(uid) != lineage(split(accepted)).get(uid):
            raise NoteError("新增条目的上级已经变化，请先核对外部改动", 409)
    left = parts[at - 1]["key"] if at else "文首"
    right = parts[at]["key"] if at < len(parts) else "文末"
    location = f"{left} 之后，{right} 之前"
    return new, accepted, uid, preview(base(d, st), a.get("id"), a["unit"], "", block, location)


def insert(d, st, a, seen=None):
    check_write(d, st)
    new, accepted, uid, proof = plan_add(d, st, a)
    if seen is not None:
        validate(seen, proof)
        if a["state"] != "open":
            raise NoteError("这条新增需要先核对，不能重复写入", 409)
    acc = d.accepted() if st["strict"] else None
    key = a.get("id") or core.new_id("u")
    # 若写入之后来不及登记，重试时先核对磁盘，不能再插一次。
    d.event("add_prepare", "tool", to=key, unit=uid, before=digest(st["text"]), after=digest(new),
            accepted_before=digest(acc), accepted_after=digest(accepted), title=a["title"], author=a["by"], fingerprint=digest(a))

    def build(old):
        if old != st["text"] or base(d, st) != proof["seen_base"]:
            raise NoteError("正文刚有变化，请重新查看插入位置", 409)
        return new
    old, actual = d.write(build)
    if acc is not None:
        d.accept_text(accepted)
    remember(d, old, actual, "加例题" if a["kind"] == "example" else "加条目", acc)
    return d.event("merged", "tool", to=key, unit=uid, src=a["by"], body=core.body_hash(a["text"]))


def add(d: Doc, by: str, kind: str, unit: str, title: str, text: str, module="", to="", operation_id=None):
    a = dict(by=by, kind=kind, unit=unit, title=title, text=core.clean_text(text),
             module=core.clean_text(module, 200), to=to)
    with WLOCK:
        st = load(d)
        if by == "user":
            if operation_id is not None:
                if not isinstance(operation_id, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{6,120}", operation_id):
                    raise NoteError("请刷新旧页面后再新增", 409)
                a["id"] = "manual-" + operation_id
                records = [e for e in st["events"] if e.get("to") == a["id"]]
                plan = next((e for e in reversed(records) if e["t"] == "add_prepare"), None)
                if plan:
                    if plan.get("fingerprint") != digest(a):
                        raise NoteError("这条新增内容变了，请核对上次保存的结果", 409)
                    merged = next((e for e in records if e["t"] == "merged"), None)
                    if merged:
                        return merged
                    if not idle(d, st, plan):
                        raise NoteError("上次保存可能已完成，请重新打开核对，未重复插入", 409)
            return insert(d, st, a)
        plan_add(d, st, a)
        del a["by"]
        return d.event("propose_add", by, **a)


def suggestion(st, s, stamp):
    parts = st["parts"]
    i = index(parts, s["unit"])
    if i < 0 or parts[i].get("locked"):
        raise NoteError("原位置找不到或有外部改动待核对", 409)
    raw = parts[i]["raw"]
    if s["kind"] == "delete":
        raw = glue(parts[i:subtree(parts, i)])
        new = ""
    else:
        new = apply_old_new(raw, s["old"], s["new"])
    return preview(stamp, s["id"], s["unit"], raw, new,
                   s["unit"] or "文件开头")


def review_suggestion(st, s, stamp):
    try:
        return suggestion(st, s, stamp)
    except NoteError as e:
        # 定位失效时仍能明确退回这条建议。这个凭据永远不能用来批准。
        return dict(blocked=str(e), seen_base=stamp, seen_diff_hash=digest(
            "blocked", s["id"], s["unit"], s["kind"], s["old"], s["new"], str(e)))


def decorate(d, st):
    stamp = base(d, st)
    for s in st["suggestions"]:
        if s["state"] == "open":
            s["preview"] = review_suggestion(st, s, stamp)
    out = []
    for a in st["adds"]:
        if a.get("duplicate"):
            st["problems"].append("这条旧请求有多次合入记录，请核对：" + a["title"])
        if a["state"] not in ("open", "check"):
            continue
        try:
            if a["state"] == "check":
                if not idle(d, st, a["planned"]):
                    raise NoteError("上次新增中断，请先核对正文，不能重复插入", 409)
                a = {**a, "state":"open"}
            if st["problems"] and already_present(st,a):
                raise NoteError("记录有异常，正文也已有相同标题或内容。请核对后结束这条提议",409)
            if a["t"] == "add" and (already_present(st, a) or not any(e.get("migrated") and e.get("to") == a["id"] for e in st["events"])):
                raise NoteError("旧条目可能已经写入，请先核对正文和日志", 409)
            proof = plan_add(d, st, a)[-1]
        except NoteError as e:
            proof = {"blocked": str(e)}
            # 中断或旧条目仅能显式结束。展示原请求，不猜测文字是否已落盘。
            try:
                check_write(d, st, reviewing=True)
            except NoteError:
                pass
            else:
                proof.update(seen_base=stamp, seen_diff_hash=digest("blocked-add", a, str(e)),
                             finish=a["t"] == "add" or "planned" in a)
        out.append({**a, "preview": proof})
    fresh = [p for p in st["parts"] if p["key"] in st["fresh"]]
    return {"stamp": stamp, "proposals": out, "whole": whole_review(d, st, stamp),
            "external": [{"unit": p["key"], "title": p["title"], "raw": p["raw"]} for p in fresh]}


def decide_add(d, b):
    with WLOCK:
        st = load(d)
        entries = decorate(d, st)["proposals"]
        a = next((p for p in entries if p["id"] == b["to"]), None)
        if a is None:
            raise NoteError("此条已经处理，请刷新", 409)
        if type(b.get("ok")) is not bool:
            raise NoteError("请明确批准或拒绝", 409)
        validate(b, a["preview"], rejecting=not b["ok"])
        if b["ok"] is True:
            insert(d, st, a, b)
        else:
            check_write(d, st, reviewing=True)
            why = core.clean_text(b.get("why", ""), 2000)
            extra = {}
            if a["preview"].get("finish"):
                why = "已核对并结束，未再写入正文"
            if a["t"] == "add" and a["at"] >= core.now():
                # 旧读者按时间而非事实归并。即使原机器时钟靠前也要排在 add 后面。
                extra["at"] = legacy_time(a)
            d.event("refused", "user", to=a["id"], why=why, **extra)


def lineage(parts):
    """编号本身不含上级名称。还要核对从章到条目的完整层级。"""
    stack, parents = [], {}
    for p in parts:
        while stack and stack[-1]["level"] >= p["level"]:
            stack.pop()
        parents[p["key"]] = tuple(x["key"] for x in stack)
        if p["level"]:
            stack.append(p)
    return parents


def whole_review(d, st, stamp):
    """单独展示层级、顺序或大范围缺失。认可单条新增永远不授权整份接受。"""
    if not st["strict"] or st["loose"] is not None or any(p.get("renamed") for p in st["pending"]):
        return None
    acc = d.accepted()
    if acc is None or acc == st["text"]:
        return None
    left, right = split(acc), split(st["text"])
    old, new = lineage(left), lineage(right)
    common = old.keys() & new.keys()
    moved = any(old[k] != new[k] for k in common)
    ordered = [k for k in old if k in common] == [k for k in new if k in common]
    missing = any(p["kind"] == "missing" for p in st["pending"])
    if not (st["danger"] or moved or not ordered or (missing and st["fresh"])):
        return None
    reason = "正文有较多缺失" if st["danger"] else "标题、顺序或所属章节已变动"
    return preview(stamp, "whole", "", acc, st["text"], reason)


def accept_current(d, seen):
    """只改认可版。完整预览包含尚未决定的修改、删除、新增与顺序。"""
    with WLOCK:
        st = load(d)
        check_write(d, st, reviewing=True)
        proof = whole_review(d, st, base(d, st))
        validate(seen, proof)
        verified(d, st, {"stamp": proof["seen_base"]})
        d.accept_text(st["text"])
        UNDO.pop(d.id, None)


def accept_external(d, b):
    """只推进明确看过的外部新增。已有段的文字、删除和相对次序仍取自认可版本。"""
    with WLOCK:
        st = load(d)
        check_write(d, st)
        if not st["strict"] or not b.get("stamp") or b["stamp"] != base(d, st):
            raise NoteError("文件已经变化，请重新核对外部新增", 409)
        keys = set(b["keys"])
        if not keys or not keys.issubset(st["fresh"]):
            raise NoteError("新增清单已变化，请刷新", 409)
        acc = split(d.accepted())
        disk = split(st["text"])
        original, actual = lineage(acc), lineage(disk)
        for i, p in enumerate(disk):
            key = p["key"]
            if key not in keys:
                continue
            ancestors = actual[key]
            if ancestors:
                if ancestors[-1] in original and original[ancestors[-1]] != actual[ancestors[-1]]:
                    raise NoteError("所属章节已经变化，请先展开「核对整份文件」查看前后顺序", 409)
                parent = index(acc, ancestors[-1])
                if parent < 0:
                    raise NoteError("请同时核对上级标题", 409)
                start, end = parent+1, subtree(acc, parent)
            else:
                start, end = 0, len(acc)
            # 保持认可版的章节顺序，只在正确的上级范围内找下一位兄弟。
            local = {acc[j]["key"]:j for j in range(start,end)}
            before = next((local[x["key"]] for x in disk[i+1:]
                           if x["key"] in local and actual[x["key"]] == ancestors),end)
            acc.insert(before, p)
        new = glue(acc)
        parsed = split(new)
        expected = {**original, **{k:actual[k] for k in keys}}
        if ([x["key"] for x in parsed] != [x["key"] for x in acc] or lineage(parsed) != expected
                or d.read() != st["text"] or b["stamp"] != base(d, st)):
            raise NoteError("段落的顺序或层级改变，请重新核对", 409)
        d.accept_text(new)
