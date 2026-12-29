"""二轮作答。事实只追加，错分、条件分母和最近五次从同一份记录重放。"""
from __future__ import annotations

import collections
import datetime as dt
import json
import re

import mdnote_core as core
import mdnote_platform as platform
import mdnote_structure as structure
from mdnote_core import NoteError
from mdnote_document import load
from mdnote_tables import KINDS
from mdnote_proposals import check_write, digest

MODES = ("closed_book", "open_sheet")
RESULTS = ("correct", "wrong", "assisted", "pending")
TYPES = {"r2_start", "r2_attempt", "r2_correct", "r2_close"}


def require(ok, msg, status=422):
    if not ok:
        raise NoteError(msg, status)


def string(x, name):
    require(isinstance(x, str) and x.strip() and len(x) <= 500, "请核对" + name)
    return x.strip()


def time_order(iso):
    try:
        value = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        require(value.tzinfo is not None, "作答时间要带时区")
        return value.astimezone(dt.timezone.utc).isoformat()
    except (ValueError, AttributeError, TypeError, OverflowError):
        raise NoteError("请写有效的作答时间和时区", 422)


def questions(row):
    parts = row.get("parts", [])
    require(isinstance(parts, list), "小问应为列表")
    return sorted(set(string(x, "小问编号") for x in parts))


def normalize(payload, units):
    require(isinstance(payload, dict), "请给出一次作答")
    src = payload.get("source")
    if isinstance(src, str):
        src = {"id": src}
    require(isinstance(src, dict), "缺题源")
    mode = payload.get("mode")
    require(mode in MODES, "请标明闭卷或允许查表")
    uid = string(payload.get("attempt_id"), "作答编号")
    entries, errors = payload.get("units"), payload.get("causes", [])
    require(isinstance(entries, list) and entries and isinstance(errors, list), "请按知识点列出作答")
    seen, roots = {}, {}
    for item in entries:
        require(isinstance(item, dict), "知识点格式有误")
        key = string(item.get("unit"), "知识点编号")
        require(key in units and key not in seen, "知识点不存在或重复：" + key)
        result = item.get("result")
        require(result in RESULTS, "请分别记录每个知识点的结果")
        seen[key] = dict(unit=key, title=units[key], result=result, parts=questions(item))
    for item in errors:
        require(isinstance(item, dict), "错误记录格式有误")
        key = string(item.get("unit"), "错误所属知识点")
        require(key in seen and seen[key]["result"] == "wrong", "独立错误应归到出错的知识点")
        cid = string(item.get("cause_id"), "错误编号")
        require(cid not in roots, "相同错误的连带小问请合并到同一条")
        root = dict(cause_id=cid, unit=key, parts=questions(item))
        for k in ("comment_id", "reason", "kind"):
            if item.get(k) or (k == "comment_id" and k in item):
                root[k] = string(item[k], k)
        roots[cid] = root
    require({k for k, x in seen.items() if x["result"] == "wrong"} == {c["unit"] for c in roots.values()},
            "请给每个出错的知识点一个独立错误编号，无需重写错因")
    actual = payload.get("at")
    source = dict(id=string(src.get("id"), "题源"), version=string(src.get("version", "1"), "题目版本"))
    return dict(attempt_id=uid, source=source, mode=mode, units=list(seen.values()), causes=list(roots.values()),
                at=time_order(actual) if actual else None)


def state(events):
    rows = [e for e in events if e["t"] in TYPES]
    starts = [e for e in rows if e["t"] == "r2_start"]
    if not starts:
        return None
    issues = []
    starts.sort(key=lambda e: e["id"])
    if len(starts) > 1:
        issues.append("发现多份二轮起点，请核对")
    rid = starts[0]["id"]
    rows = sorted((e for e in rows if e.get("round_id") == rid), key=lambda e: e["id"])
    closes = [e for e in rows if e["t"] == "r2_close"]
    if len(closes) > 1:
        issues.append("存在多份封存记录，请核对")
    closed = closes[0] if closes else None
    history = {e["id"]: e for e in rows if e["t"] in ("r2_attempt", "r2_correct")}
    if closed:
        wanted = set(closed["included_ids"])
        if wanted - history.keys():
            issues.append("封存记录不完整，等待补齐")
        if history.keys() - wanted:
            issues.append("有封存外的迟到记录，未计入")
        history = {k: v for k, v in history.items() if k in wanted}
    heads = {}
    children = collections.defaultdict(list)
    for e in history.values():
        if e["t"] == "r2_correct":
            children[e["replaces"]].append(e)
    used = set()
    for e in history.values():
        if e["t"] != "r2_attempt":
            continue
        aid = e["fact"]["attempt_id"]
        if aid in heads:
            issues.append("作答编号冲突：" + aid)
            heads[aid] = None
            continue
        while e["id"] not in used:
            used.add(e["id"])
            kids = children[e["id"]]
            if not kids:
                heads[aid] = e
                break
            if len(kids) != 1 or kids[0]["fact"]["attempt_id"] != aid:
                issues.append("更正有分歧：" + aid)
                break
            e = kids[0]
    if set(history) - used:
        issues.append("有更正尚未找到对应作答")
    return dict(rid=rid, heads=heads, history=history, issues=issues, closed=closed)


def duplicates(st):
    counts = collections.Counter(p["id"] for p in st["parts"] if core.is_item(p))
    return {k for k, n in counts.items() if n > 1}


def catalog_mode(st):
    # 早期记录没有保存清单类型。已有普通标题作答时，后加一个编号不能淹没它们。
    starts = [e for e in st["events"] if e["t"] == "r2_start"]
    if starts:
        start = min(starts, key=lambda e: e["id"])
        if start.get("catalog_mode") in ("items","headings"):
            return start["catalog_mode"]
        for e in st["events"]:
            if e["t"] != "r2_attempt" or e["round_id"] != start["id"]:
                continue
            for u in e["fact"]["units"]:
                if not core.ID_RE.fullmatch(u["unit"]):
                    return "headings"
    return "items" if any(core.is_item(p) and p["key"] not in st["fresh"] for p in st["parts"]) else "headings"


def projection(parts):
    """新版目录与页码共用。旧稿返回 None，损坏的声明返回空目录，不能回退到所有标题。"""
    if not parts or parts[0]["level"] or "format" not in parts[0]["raw"].lower():
        return None
    text = core.joined(parts)
    # 待认可时展示段可能有旧偏移或改名前的标题。单独切展示文本，只对齐逐段相等的正文，
    # 不把重建的键、偏移传给页面或写入。歧义时停用投影。
    locked = any(p.get("locked") for p in parts)
    source = core.split(text) if locked else parts
    result = structure.parse(text, source)
    if result["schema"] != "v2" and result["valid"]:
        return None
    if locked and [p["raw"] for p in source] != [p["raw"] for p in parts]:
        return {}
    positions = {p["key"]: i for i, p in enumerate(source)}
    return {positions[obj["key"]]: obj for group in ("blocks", "points")
            for obj in result[group] if obj["valid"]}


def catalog(st):
    parts = st.get("catalog_parts") or st["parts"]
    layout = projection(parts)
    if layout is not None:
        items = [parts[i] for i, obj in layout.items() if obj["kind"] == "point"
                 and obj["id"] == parts[i]["key"]]
    elif catalog_mode(st) == "headings":
        items = [p for p in parts if p["level"] and p["key"] and
                 not (p["id"] and core.EX_RE.search(p["id"]))]
    else:
        items = [p for p in parts if core.is_item(p)]
    ambiguous = duplicates(st)
    return {p["key"]: p["title"] for p in items if p["id"] not in ambiguous and p["key"] not in st["fresh"]}


def bindings(st, data):
    """匹配到具体作答的标题变更。不能只凭编号给新条目继承旧分。"""
    if data["closed"]:
        return data["closed"].get("titles", {})
    names = {}
    for e in st["events"]:
        if e["t"] != "r2_title" or e.get("round_id") != data["rid"]:
            continue
        for target in e["targets"]:
            names.setdefault(target,{})[e["unit"]] = e["title"]
    return names


def follow_titles(d, st, before, after):
    """只跟随工具内明确的同编号改名。外部替换或改号须由本人核对。"""
    if not any(e["t"] == "r2_start" for e in st["events"]):
        return
    old = {p["id"]:p["title"] for p in before if core.is_item(p)}
    for p in after:
        key, title = p["id"], p["title"]
        if key not in old or title == old[key] or key in duplicates(st) or p.get("dup"):
            continue
        try:
            report = stats(st)
        except NoteError:
            # 损坏的二轮层已由页面提示。不要让它中断其余正文写入和撤销。
            return
        if not report or report["closed"]:
            return
        row = report["units"].get(key)
        if row and row["title"] == old[key] and row["records"]:
            d.event("r2_title","tool",round_id=report["round_id"],unit=key,title=title,
                    targets=sorted(x["id"] for x in row["records"]))


def bucket():
    return dict(total=0, wrong=0, assisted=0, pending=0, points=0, recent=[], percent=None)


def summary(rows, detached=()):
    counts = {m: collections.Counter() for m in MODES}
    affected = set()
    for r in rows.values():
        for m in MODES:
            b = r[m]
            if b["total"]:
                counts[m]["checked"] += 1
                counts[m]["errors" if b["wrong"] else "clean"] += 1
            else:
                counts[m]["assisted" if b["assisted"] else "pending" if b["pending"] else "empty"] += 1
    all_rows = [*rows.values(), *detached]
    for r in all_rows:
        for event in r["records"]:
            for c in event["causes"]:
                affected.update((event["attempt_id"], part) for part in c["parts"])
    return dict(counts=counts, score=sum(x["score"] for x in all_rows),
                affected=len(affected), size=len(rows))


def _page_code(p):
    """条目及其编号另有用途。空格分隔的短代号只在章和题型两级识别。"""
    if p["id"] or not p["level"]:
        return "", False
    numbered = re.match(r"^([A-Z]{1,3}\d{1,3})(?=$|[\s·:：、.])", p["title"])
    if numbered:
        return numbered[1], True
    code = core.code_of(p)
    if not code and p["level"] in (2, 3):
        prefix = re.match(r"^([A-Z]{1,2})\s+\S", p["title"])
        code = prefix[1] if prefix else ""
    return code, False


def sections(parts, rows=None):
    """每个题型和它下方的条目、例题及解答属于同一页。目录与统计共用。"""
    pages = []
    layout = projection(parts)
    if layout is not None:
        for i, block in layout.items():
            if block["kind"] != "block":
                continue
            end = core.subtree(parts, i)
            keys = [p["key"] for p in parts[i:end]]
            page = dict(key=parts[i]["key"], title=parts[i]["title"], keys=keys, numbered=True, code=block["id"])
            if rows is not None:
                page.update(summary({k: rows[k] for j, k in enumerate(keys, i)
                                     if k in rows and layout.get(j, {}).get("kind") == "point"}))
            pages.append(page)
        return pages
    markers, skip_until = {}, 0
    for i,p in enumerate(parts):
        if i < skip_until or not p["level"] or not p["key"]:
            continue
        if p["id"] or (p["level"] > 2 and p["title"] in KINDS):
            skip_until = core.subtree(parts,i)
            continue
        code, numbered = _page_code(p)
        if p["level"] == 2:
            # 先看直属题型，M1 这样的章名本身也可能带编号。
            end = core.subtree(parts, i)
            if any(x["level"] == 3 and _page_code(x)[0] for x in parts[i+1:end]):
                continue
        if code or p["level"] == 2:
            markers[i] = (code, numbered)
            if numbered:
                skip_until = core.subtree(parts,i)
    for i,(code,numbered) in markers.items():
        p = parts[i]
        end = core.subtree(parts,i)
        if any(j in markers and markers[j][0] for j in range(i+1,end)):
            continue
        keys = [x["key"] for x in parts[i:end]]
        item = dict(key=p["key"],title=p["title"],keys=keys,numbered=numbered,code=code)
        if rows is not None:
            item.update(summary({k:rows[k] for k in keys if k in rows}))
        pages.append(item)
    return pages


def stats(st):
    try:
        data = state(st["events"])
        if not data:
            return None
        units = catalog(st)
        frozen = (data["closed"] or {}).get("catalog")
        if frozen is not None:
            if frozen != units:
                data["issues"].append("正文已变动，封存统计保留当时的知识点")
            units = frozen
        names = bindings(st, data)
        detached = {}
        legacy_freeze = frozen is not None and "titles" not in data["closed"]
        if duplicates(st):
            data["issues"].append("有重复的知识点编号，请核对后继续")
        rows = {k: dict(title=t, score=0, records=[], **{m: bucket() for m in MODES}) for k, t in units.items()}
        facts = sorted((e for e in data["heads"].values() if e),
                       key=lambda e: (e["fact"]["at"], e["fact"]["attempt_id"]))
        for event in facts:
            fact = event["fact"]
            mode = fact["mode"]
            for x in fact["units"]:
                k = x["unit"]
                title = names.get(event["id"],{}).get(k,x["title"])
                if k in rows and (rows[k]["title"] == title or legacy_freeze):
                    r = rows[k]
                else:
                    # 保留完整的条件分母和作答明细，留在全轮，不占新目录的位置。
                    r = detached.setdefault((k,title), dict(unit=k, title=title, score=0, records=[],
                                                           **{m:bucket() for m in MODES}))
                outcome = x["result"]
                b = r[mode]
                causes = [c for c in fact["causes"] if c["unit"] == k]
                b["points"] += len(causes)
                r["score"] += len(causes)
                if outcome in ("wrong", "correct"):
                    b["total"] += 1
                    b["wrong"] += int(outcome == "wrong")
                else:
                    b[outcome] += 1
                if outcome != "pending":
                    b["recent"] = (b["recent"] + [outcome])[-5:]
                r["records"].append(dict(id=event["id"], attempt_id=fact["attempt_id"], at=fact["at"],
                                         mode=mode, source=fact["source"], parts=x["parts"], result=outcome, causes=causes))
        for r in [*rows.values(),*detached.values()]:
            for mode in MODES:
                b = r[mode]
                if b["total"]:
                    b["percent"] = round(100 * b["wrong"] / b["total"], 1)
        totals = summary(rows, detached.values())
        archived = set()
        if frozen is not None:
            current = catalog(st)
            archived = {k for k in rows if current.get(k) != rows[k]["title"]}
        topics = sections(st["parts"], {k:r for k,r in rows.items() if k not in archived})
        return dict(round_id=data["rid"], closed=bool(data["closed"]), units=rows, topics=topics, **totals,
                    archived=sorted(archived), detached=list(detached.values()), issues=list(dict.fromkeys(data["issues"])),
                    included_ids=sorted(data["history"]))
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        raise NoteError("二轮记录格式不完整，请核对原始记录", 409)


def record(d, action, payload, by="user", redo=False):
    """稳定的本机锁涵盖读取、去重与写入，主日志另用原来的追加锁。"""
    with core.WLOCK, platform.file_lock(core.ensure_dir(d.home) / "practice.lock"):
        st = load(d)
        check_write(d, st)
        snapshot = stats(st)
        current = state(st["events"])
        if action == "start":
            if current:
                return current["rid"]
            return d.event("r2_start", by, catalog_mode=catalog_mode(st))["id"]
        require(current and snapshot, "请先在页面启用二轮练习", 409)
        rid = current["rid"]
        if action == "close" and current["closed"]:
            return current["closed"]["id"]
        require(not current["issues"], "记录有冲突，请先核对", 409)
        require(isinstance(payload, dict), "输入应是一份作答记录")
        if action == "close":
            require(payload.get("included_ids") == snapshot["included_ids"], "记录已变化，重看清单后再封存", 409)
            require(not duplicates(st), "知识点编号有重复，请先核对再封存", 409)
            require(not any(x["result"] == "pending" for e in current["heads"].values() for x in e["fact"]["units"]),
                    "还有未核实的作答，请先更正", 409)
            return d.event("r2_close", by, round_id=rid, included_ids=snapshot["included_ids"], catalog=catalog(st),
                           titles=bindings(st,current))["id"]
        require(action in ("attempt", "correct"), "不支持的二轮操作")
        require(payload.get("round_id", rid) == rid, "轮次已变化，请核对", 409)
        aid = string(payload.get("attempt_id"), "作答编号")
        ident = digest(rid, action, aid, payload.get("replaces") if action == "correct" else None)
        eid = "r2-" + ident[:28]
        prev = current["history"].get(eid)
        # 同号重发即使原处已经不存在，也要按最初的事实核对。
        eligible = catalog(st)
        if prev:
            eligible.update({u["unit"]:u["title"] for u in prev["fact"]["units"]})
        fact = normalize(payload, eligible)
        if prev:
            if fact["at"] is None or action == "correct":
                fact["at"] = prev["fact"]["at"]
            require(prev["fact"] == fact, "同一编号的记录内容不同，请核对或更正", 409)
            return eid
        require(not current["closed"], "本轮已经封存", 409)
        refs = {c["comment_id"] for c in fact["causes"] if "comment_id" in c}
        if refs:
            # 只核对原始批注编号，后续删除或隐藏不改变记录，也不影响同号重发。
            known = {e["id"] for e in st["events"] if e["t"] == "comment" and not e.get("mark")}
            require(refs <= known, "关联批注不在这份文档中，请核对批注编号")
        head = current["heads"].get(aid)
        extra = {}
        if action == "correct":
            require(head and head["id"] == payload.get("replaces"), "旧记录已变，请核对最新编号", 409)
            extra["replaces"] = head["id"]
            fact["at"] = head["fact"]["at"]
        else:
            require(not head, "作答编号已使用", 409)
            fact["at"] = fact["at"] or time_order(core.now())
        def covered(row):
            return {p for x in row["units"] + row["causes"] for p in x["parts"]}

        parts = covered(fact)
        same = head and head["fact"]["source"] == fact["source"] and covered(head["fact"]) == parts
        if not redo and not same:
            for other in current["heads"].values():
                old = other["fact"]
                if old["attempt_id"] != aid and old["source"] == fact["source"]:
                    past = covered(old)
                    require(parts and past and not parts.intersection(past), "同一题已核对。确实重新独立作答时加 --redo", 409)
        return d.event("r2_" + action, by, id=eid, round_id=rid, fact=fact, **extra)["id"]
