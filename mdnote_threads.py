"""MD 批注 · 批注、回复、建议的还原和定位。"""
from __future__ import annotations

import re

import mdnote_core as core
from mdnote_core import (body_hash, index, label_of, locate, subtree)
from mdnote_lookups import (
    tags_of)


def glue(parts: list[dict]) -> str:
    raws = [p["raw"] for p in parts]
    return "".join(r if r.endswith("\n") or i == len(raws) - 1 else r + "\n" for i, r in enumerate(raws))


# ---------------------------------------------------------------- 读：现在是什么样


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
        elif t in ("add", "propose_add"):
            adds[e["id"]] = {**e, "state": "open"}
        elif t == "merged":
            merged.append({"unit": e.get("unit"), "by": e.get("src") or e["by"], "id": e["id"]})
            if to in adds:
                adds[to]["state"] = "merged"
        elif t == "refused" and to in adds and not e.get("migrated"):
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
    # 旧请求按事实合并，跨副本重放不依赖终态和原请求的排列。
    closed = {}
    for e in ev:
        if e["t"] in ("merged", "refused", "add_prepare") and not e.get("migrated"):
            closed.setdefault(e.get("to"), []).append(e)
    for aid, a in adds.items():
        history = closed.get(aid, [])
        done = [e for e in history if e["t"] == "merged"]
        refused = [e for e in history if e["t"] == "refused"]
        if done:
            a.update(state="merged", duplicate=len(done) > 1)
        elif refused:
            a.update(state="refused", why=refused[-1].get("why"))
        elif history:
            a.update(state="check", planned=history[-1])
    keys, was = {p["key"] for p in parts}, {p["was"]: p["key"] for p in parts if p.get("was")}
    for x in [*com.values(), *sug.values()]:
        if x["unit"] not in keys and x["unit"] in was:
            x["unit"], x["alias"] = was[x["unit"]], True
    comments, hidden = [], []
    for c in com.values():
        if c.get("gone"):                                      # 删掉的批注也跟着正文走，找回来时还在原处
            c["pos"] = place(c, parts)
            if c["by"] != "user" or c["mark"] or not any(not r.get("gone") for r in c["replies"]):
                hidden.append(c)
                continue
            c["deleted_root"] = True
            c["text"] = "已删除" + "".join("\n![](" + path + ")" for path in
                                             re.findall(r"!\[[^\]]*\]\((images/[^)]+)\)", c["text"]))
            c.pop("first", None)
            c.pop("short", None)
            c["tags"] = []
            c["ask"] = False
            c["state"] = "resolved"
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
