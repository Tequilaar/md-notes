"""MD 批注 · 撤销记录和位置跟随。"""
from __future__ import annotations

import difflib
import mdnote_core as core
from mdnote_core import (Doc, index, locate, make_anchor, split)
from mdnote_lookups import (
    look_title, row_after, row_key)


UNDO: dict[str, list[dict]] = {}          # 每个文件最近的改动，新的在后；只在内存里


def remember(d: Doc, old: str, new: str, label: str, acc: str | None, event: str | None = None,
             back: list = (), still: set = frozenset(), *, isolate: bool = False) -> None:
    """记下一次改动，好让用户撤销。acc / acc2 是改动前后用户认可的版本。back：跟着挪了位置的批注和「查过」，撤销时放回去；still：动过的那几段上没有挪动的「查过」，撤销时也不动。"""
    s = UNDO.setdefault(d.id, [])
    gone = {p["id"] for p in split(old) if p["id"]} - {p["id"] for p in split(new)}
    if gone:                                                   # 删掉的编号记在本机，重启以后也不再用
        f = d.home / "used.json"
        core.write_json(f, sorted(gone | set(core.read_json(f, []))))
    s.append({"id": core.new_id("u"), "old": old, "new": new, "label": label, "event": event,
              "acc": acc, "acc2": None if acc is None else d.accepted(), "back": list(back),
              "still": set(still), "isolate": bool(isolate)})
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


def follow(d: Doc, st: dict, old: list[dict], new: list[dict], moved: dict | None = None, now: set | None = None,
           skip: set = frozenset(), *, isolate: bool = False) -> list[str]:
    """正文改过以后，让批注跟着走，并记下新的位置。返回挪动了哪几条。old / new 是改动前后的那几段，now 是现在全文有哪些段。"""
    out = []
    okeys, moved, now = {p["key"]: p for p in old}, dict(moved or {}), now or set()
    shown = {p["key"]: p for p in st["parts"]}
    if not isolate and new and old and index(new, old[0]["key"]) < 0:
        moved[old[0]["key"]] = new[0]["key"]
    nkeys = {p["key"] for p in new}
    retired = okeys.keys() - nkeys if isolate else set()
    for k in retired:
        moved[k] = k + "  （已移除）"
    for k in okeys:                                            # 删掉的那段，名字被后面同名的一段接走了：批注不能跟着跑到别人那里
        if k not in nkeys and k not in moved and k in now:
            moved[k] = f"{k}  （已删除）"
    for x in st["comments"] + st["hidden"] + [s for s in st["suggestions"] if s["state"] == "open"]:
        source = x["unit"]
        if isolate and source not in retired and (x.get("pos") or {}).get("unit") in retired:
            source = x["pos"]["unit"]
        if x["id"] not in skip and source in moved and (source not in okeys or not x.get("anchor") or source not in nkeys):
            event = {"id": core.new_id("n"), "at": core.now(), "by": "tool", "t": "anchor", "to": x["id"],
                     "unit": moved[source], "anchor": x.get("anchor")}
            if source in retired and event["anchor"]:
                # place 还会全稿找相同选文。保留原选文供核对，撤销用 back 恢复完整锚点。
                event.update(was=x.get("was") or event["anchor"]["quote"], anchor=None)
            out.append(event)
    for c in st["comments"] + st["hidden"]:
        pos = c["pos"]
        if c["id"] in skip or c["unit"] in retired or pos.get("unit") not in okeys or not c["anchor"]:
            continue
        if shown[pos["unit"]].get("locked") or shown[pos["unit"]]["hash"] != okeys[pos["unit"]]["hash"]:
            continue                                           # 页面上显示的不是磁盘上这一版，位置不能套过去
        o = okeys[pos["unit"]]["raw"]
        n = new[index(new, pos["unit"])] if index(new, pos["unit"]) >= 0 else None
        a = make_anchor(o, pos["s"], pos["e"], c["anchor"].get("view")) if "s" in pos else c["anchor"]
        best = None
        for p in ([n] if n else []) + ([] if isolate else [p for p in new if p is not n]):
            s, x, y = locate(p["raw"], a)
            if s == "ok":
                best = (p, x, y, False)
                break
        # 仅标题变了，整段正文逐字未动。标题后的短选区可能没有四个相邻字，
        # 此时可按完全相同的正文计算位置，不依赖新标题的长度。
        if not best and len(old) == len(new) == 1 and old[0]["level"] == new[0]["level"] and old[0]["level"]:
            head, _, body = o.partition("\n")
            other, _, same = new[0]["raw"].partition("\n")
            if body == same and pos.get("s", -1) > len(head):
                delta = len(other) - len(head)
                best = (new[0], pos["s"] + delta, pos["e"] + delta, False)
        if not best and n and "s" in pos:
            raw = n["raw"]
            # 删除重复选文时，另一份也可能正好压在相同的开头或末尾。
            # 定位已经存疑，不能再按公共前后缀把它写成永久的新位置。
            if a["quote"] in raw and (len(a["quote"]) >= 8 or o.count(a["quote"]) > 1):
                continue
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
