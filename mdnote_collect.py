"""新版稿的收录判断。按稳定编号重放，页面只消费有效状态和筛选范围。"""
from __future__ import annotations

import mdnote_core as core
import mdnote_document as document
import mdnote_proposals as proposals
import mdnote_structure as structure
from mdnote_anchors import locate
from mdnote_storage import rev

KINDS = {"point": "point", "single": "stem", "synthesis": "stem", "method": "method", "answer": "answer"}
CHOICES = ("must", "maybe", "skip")
STATES = (*CHOICES, "none")


def require(ok, msg="收录位置不对，请重新选择", status=422):
    if not ok:
        raise core.NoteError(msg, status)


def token(target):
    if isinstance(target, dict):
        kind, uid = target.get("kind"), target.get("id")
        if kind in (*KINDS.values(), "comment", "span") and isinstance(uid, str) and uid:
            return kind, uid


def replay(st):
    active = {}
    bad = False
    for e in st["events"]:
        if e["t"] != "collect":
            continue
        key = token(e.get("target"))
        if (not key or "choice" not in e or e["choice"] not in (*CHOICES, None)
                or e.get("by") != "user" or not isinstance(e.get("at"), str)):
            bad = True
        elif e["choice"] is None:
            active.pop(key, None)
        else:
            active[key] = e
    return active, bad


def available(st):
    return not (st["pending"] or st["notes"] or st["problems"] or st["conflicts"]
                or any(p.get("locked") for p in st["parts"]))


def body_range(obj, objects):
    start, end = obj["range"]
    meta = obj.get("meta_range")
    if obj["kind"] == "answer":
        meta = objects.get(obj["parent_id"], {}).get("meta_range")
    if meta and start <= meta[0] <= end:
        end = meta[0]
    return end - start


def valid_span(raw, obj, objects, i, j):
    return (obj["kind"] in (*KINDS, "entry", "attempt")
            and type(i) is int and type(j) is int and 0 <= i < j <= body_range(obj, objects)
            and i > raw.find("\n") >= 0 and bool(raw[i:j].strip()))


def find_span(raw, target):
    a = target.get("anchor")
    if not isinstance(a, dict) or not all(isinstance(a.get(k), str) for k in ("quote", "pre", "suf")):
        return None
    status, i, j = locate(raw, a)
    if status != "ok":
        return None
    # 原段变过时，两个同上下文命中即使一处恰好在旧下标，也不能作为可靠依据。
    if target.get("base") != core.sha(raw):
        hits = core.find_all(raw, a["quote"])
        if len(hits) > 1:
            exact = [h for h in hits if raw[:h].endswith(a["pre"]) and raw[h+len(a["quote"]):].startswith(a["suf"])]
            if exact != [i]:
                return None
    return i, j


def usable_keys(book):
    """输入可能是完整解析或页面快照。两者都只认父链完整且唯一的段。"""
    keys = {}
    for k, obj in book["by_key"].items():
        if obj["valid"] and obj["id"] not in book["duplicates"] and (
                obj["parent_id"] is None or obj["parent_id"] in keys):
            keys[obj["id"]] = k
    return keys


def project(st, book):
    if not book or book["schema"] != "v2":
        return None
    rows = book["by_key"]
    parts = {p["key"]: p for p in st["parts"]}
    keys = usable_keys(book)
    objects = {uid: rows[k] for uid, k in keys.items()}
    active, bad = replay(st)
    unseen = set(active)
    cards, comments, spans = {}, {}, []
    # 每个状态在块内按对象去重。方法可以同时命中原块、引用块和综合区。
    matches = {s: set() for s in STATES}
    blocks = {k: {s: set() for s in STATES} for k, o in rows.items() if o["kind"] == "block"}
    totals = dict.fromkeys(STATES, 0)
    hosts = {}
    for uid, obj in objects.items():
        if obj["kind"] in ("single", "synthesis"):
            for method in obj.get("method_refs", ()):
                hosts.setdefault(method, []).append(uid)

    def include(uid, row):
        state = row["effective"]
        totals[state] += 1
        for start in (uid, *hosts.get(uid, ())):
            pos = start
            while pos in keys:
                k = keys[pos]
                matches[state].add(k)
                if k in blocks:
                    blocks[k][state].add((row["kind"], row["id"]))
                pos = objects[pos]["parent_id"]

    def decide(kind, uid, parent=None):
        pair = kind, uid
        unseen.discard(pair)
        choice = active.get(pair, {}).get("choice")
        inherited = cards.get(keys.get(parent), {}).get("effective", "none")
        return dict(kind=kind, id=uid, choice=choice, effective=choice or inherited)

    for uid, obj in objects.items():
        kind = KINDS.get(obj["kind"])
        if kind:
            parent = obj["parent_id"] if obj["kind"] in ("single", "answer") else None
            row = cards[keys[uid]] = decide(kind, uid, parent)
            include(uid, row)
    for c in st["comments"]:
        k = c["pos"]["unit"]
        if c.get("gone") or c["mark"] or k not in rows or rows[k]["id"] not in keys:
            continue
        uid = rows[k]["id"]
        row = comments[c["id"]] = decide("comment", c["id"], uid)
        row["key"] = k
        include(uid, row)
    for (kind, sid), event in active.items():
        if kind != "span":
            continue
        target = event["target"]
        uid = target.get("owner")
        if not isinstance(uid, str) or uid not in keys:
            continue
        k = keys[uid]
        raw = parts[k]["raw"]
        found = find_span(raw, target)
        if found and valid_span(raw, objects[uid], objects, *found):
            i, j = found
            row = dict(decide(kind, sid, uid), owner=uid, key=k, start=i, end=j, quote=raw[i:j], stale=False)
            spans.append(row)
            include(uid, row)
    stale = []
    for pair, event in active.items():
        if pair not in unseen:
            continue
        a = event["target"].get("anchor")
        quote = a.get("quote") if isinstance(a, dict) else None
        stale.append(dict(kind=pair[0], id=pair[1], choice=event["choice"], stale=True,
                          quote=quote if isinstance(quote, str) else pair[1]))
    return dict(cards=cards, comments=comments, spans=spans, stale=stale, totals=totals,
                blocked=bad or not available(st) or not rows,
                matches={s: [k for k in rows if k in hits] for s, hits in matches.items()},
                blocks={k: {s: len(bag) for s, bag in counts.items()} for k, counts in blocks.items()})


def selection(st, book, target, current, choice):
    require(set(target) == {"kind", "owner", "start", "end", "quote"})
    owner, i, j = target["owner"], target["start"], target["end"]
    require(isinstance(owner, str))
    objects = book["by_id"]
    obj = objects.get(owner)
    require(obj and owner in usable_keys(book))
    raw = st["text"][slice(*obj["range"])]
    require(valid_span(raw, obj, objects, i, j))
    require(raw[i:j] == target["quote"], "选中文字已变化，请重新划选", 409)
    for s in current["spans"]:
        if (s["owner"], s["start"], s["end"]) == (owner, i, j):
            return {"kind": "span", "id": s["id"]}
    require(choice, "这里没有单独的判断，可以在整卡上取消")
    return dict(kind="span", id=core.new_id("span"), owner=owner, base=core.sha(raw),
                anchor=core.make_anchor(raw, i, j))


def apply(d, body):
    """拒绝过期页面。正文、认可版、练习和撤销记录均不参与写入。"""
    with core.WLOCK:
        require(body.get("by", "user") == "user", "只有本人能决定收录", 403)
        require("choice" in body and body["choice"] in (*CHOICES, None), "请选择收录状态")
        target, choice = body.get("target"), body["choice"]
        require(isinstance(target, dict) and "anchor" not in target)
        version = body.get("rev")
        require(version == rev(d), "记录已更新，请刷新后再选", 409)
        st = document.load(d)
        proposals.check_write(d, st)
        proposals.verified(d, st, body)
        require(available(st) and (not st["strict"] or d.accepted() == st["text"]), "请先核对文档变化", 409)
        book = structure.parse(st["text"], st["parts"])
        current = project(st, book)
        require(current and not current["blocked"], "当前文档不能收录，请先核对", 409)
        if target.get("kind") == "span" and "id" not in target:
            target = selection(st, book, target, current, choice)
        if "anchor" not in target:
            require(set(target) == {"kind", "id"} and token(target))
            rows = [*current["cards"].values(), *current["comments"].values(), *current["spans"]]
            if choice is None:
                rows.extend(current["stale"])
            require(any(token(t) == token(target) for t in rows))
            if target["kind"] == "span":
                target = replay(st)[0][token(target)]["target"]
        require(version == rev(d), "记录已更新，请刷新后再选", 409)
        require(not any(e["t"] == "collect" and e.get("at", "") > core.now() for e in st["events"]),
                "记录时间晚于本机，请先核对时间", 409)
        try:
            return d.event("collect", "user", target=target, choice=choice)
        except OSError as err:
            raise core.NoteError("收录未确认，请核对批注文件是否可写", 409) from err
