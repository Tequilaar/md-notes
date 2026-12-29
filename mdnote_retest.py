"""复测只追加事实。需求、撤回和转交均从同一份记录重放，不写回二轮。"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import mdnote_core as core
import mdnote_platform as platform
import mdnote_output as output
import mdnote_practice as practice
import mdnote_structure as structure
from mdnote_core import NoteError
from mdnote_document import load
from mdnote_practice import require, string, time_order
from mdnote_proposals import check_write, digest

MARK = "<!-- mdnote:retest-handoff:v1 -->"
TRIGGERS = ("wrong", "assisted", "manual", "stuck")
METHODS = ("same_source", "variant", "scaffolded")
# 允许词间的单个斜线。标签名须有边界，避免把 0<x<1 和 <x, y> 当作标签。
PRIVATE = re.compile(
    r"[\\@\x00-\x1f\x7f-\x9f`]|\.(?:markdown|md|jsonl|png|jpe?g|pdf)(?![a-z0-9])"
    r"|\bimages/|(?<!\w)/|/(?!\w)|/[\w.-]+/"
    r"|<[!/?]|<[a-z][\w.:-]*(?=[\s/>]|$)", re.I)


def public(s):
    """旧题源允许自由文字。含路径等内容的标识以稳定代号区分。"""
    return "ref-" + digest(s)[:16] if PRIVATE.search(s) else s


def fingerprint(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def normalize(action, raw, rid, default_at):
    require(action in ("add", "verify") and isinstance(raw, dict), "请给出一份复测记录")
    require(raw.get("round_id", rid) == rid, "轮次已变，请核对", 409)
    event = dict(at=time_order(raw.get("at", default_at)))

    def take(name, options=None):
        value = string(raw.get(name), name)
        require(not PRIVATE.search(value) and len(value) <= 160, "请只填公开短语或编号，不含路径和身份")
        require(not options or value in options, "请核对 " + name)
        event[name] = value
        return value

    def flag(name):
        if name in raw:
            require(type(raw[name]) is bool, "标记应为布尔值")
            event[name] = raw[name]

    if action == "add":
        eid = "rt-" + digest(rid, action, take("entry_id"))[:28]
        opening = take("action", ("open", "prereq")) == "open"
        flag("needs_prereq")
        if "retest_method" in raw:
            take("retest_method", METHODS)
        if opening:
            take("trigger", ("stuck", "manual"))
            event.setdefault("needs_prereq", False)
            if "summary" in raw:
                take("summary")
        else:
            take("demand_id")
            require("needs_prereq" in raw or "retest_method" in raw, "缺少要更新的复测条件")
    else:
        previous = take("replaces") if "replaces" in raw else None
        eid = "rv-" + digest(rid, action, take("verify_id"), previous)[:28]
        take("demand_id")
        take("result", practice.RESULTS)
        take("basis", METHODS[:2])
        flag("prereq_done")
        event.setdefault("prereq_done", False)
    if "note" in raw or event.get("basis") == "variant":
        require(event.get("action") != "open", "登记请用 summary")
        take("note")
    if event.get("action") != "prereq":
        take("unit")
        take("mode", practice.MODES)
        source = raw.get("source")
        require(isinstance(source, dict) and set(source) == {"id", "version"}, "请核对题源和版本")
        event["source"] = {k: string(v, "题源") for k, v in source.items()}
        require("parts" in raw, "请列出小问，整题用空列表")
        event["parts"] = practice.questions(raw)
        require(not any(PRIVATE.search(x) for x in [*event["source"].values(), *event["parts"]]),
                "题源和小问请用公开编号")
    require(set(raw) <= set(event) | {"round_id"}, "复测记录有多余字段")
    return eid, event


def evidence(e, unit, fact, result, parts, causes=0):
    # 不透传任意原事件。身份、批注、原因、手写图和补充文字只留在本地。
    return dict(id=e["id"], unit=unit, result=result, at=fact["at"], mode=fact["mode"],
                parts=sorted(set(parts)), cause_count=causes, source=fact["source"],
                **{k: fact[k] for k in ("basis", "demand_id", "needs_prereq", "prereq_done",
                                       "retest_method") if k in fact})


def detail(x):
    return dict(id=x["id"], result=x["result"], unit=public(x["unit"]), mode=x["mode"],
                source={k: public(x["source"][k]) for k in ("id", "version")},
                parts=[public(p) for p in x["parts"]], basis=x.get("basis"))


class Episode:
    """开启记录固定。替换在原作答的位置重算，纠正误判本身不算又做了一次。"""

    def __init__(self, rid, x, prior):
        self.unit = x["unit"]
        self.id = "dmd-" + digest(rid, self.unit, x["id"])[:16]
        self.opened = x["at"]
        self.number = len(prior) + 1
        last = next((p for p in reversed(prior) if not p.merged_into), None)
        self.previous = last.id if last and last.status == "resolved" else None
        self.merged_into = None
        self.rows, self.removed = {}, {}
        self.reset()

    def reset(self):
        self.status, self.resolved_by = "open", None
        self.mode, self.needs, self.method = "open_sheet", False, "same_source"
        self.targets, self.triggers, self.trace = {}, [], []

    def matches_target(self, x):
        group = self.targets.get((x["source"]["id"], x["source"]["version"]), {})
        return any(group.get(p) and x["at"] >= group[p] for p in x["parts"] or [""])

    def step(self, x):
        result = x["result"]
        if result == "prereq":
            self.needs = x.get("needs_prereq", self.needs)
            self.method = x.get("retest_method", self.method)
            return
        if result in ("pending", "withdrawn"):
            return
        # 在原作答位置判断更正后的覆盖范围。合并前的同题核验可逐问生效，
        # 但绑定旧需求的变式不能解除整个合并后的需求。
        if result == "correct" and x.get("demand_id") != self.id:
            if x.get("basis") == "variant" or not self.matches_target(x):
                return
        self.trace.append(detail(x))
        src = (x["source"]["id"], x["source"]["version"])
        # 空串只代表整题，绝不让未知的小问范围覆盖具体小问。
        parts = x["parts"] or [""]
        if result in TRIGGERS:
            self.triggers.append(x)
            self.status, self.resolved_by = "open", None
            if x["mode"] == "closed_book":
                self.mode = "closed_book"
            self.needs |= x.get("needs_prereq", False)
            self.method = x.get("retest_method", self.method)
            target = self.targets.setdefault(src, {})
            for p in parts:
                target[p] = max(target.get(p) or "", x["at"])
            return
        if x.get("prereq_done"):
            self.needs = False
        if self.needs or (self.mode == "closed_book" and x["mode"] != self.mode) or self.resolved_by:
            return
        if x.get("basis") == "variant":
            for group in self.targets.values():
                for p in group:
                    if group[p] and x["at"] >= group[p]:
                        group[p] = None
        else:
            group = self.targets.get(src, {})
            for p in parts:
                if group.get(p) and x["at"] >= group[p]:
                    group[p] = None
        if self.targets and not any(any(g.values()) for g in self.targets.values()):
            self.status, self.resolved_by = "resolved", x["id"]

    def put(self, slot, x):
        old = self.rows.get(slot)
        if old and old["result"] in TRIGGERS:
            self.removed[old["id"]] = x
        elif old and x["result"] not in TRIGGERS:
            # 撤回原错和本次是否覆盖早先的错是两个判断。保留改判链的最新原因。
            for key, change in self.removed.items():
                if change["id"] == old["id"]:
                    self.removed[key] = x
        self.rows[slot] = x
        if not old:
            self.step(x)
            return
        self.reset()
        for row in self.rows.values():
            self.step(row)
        if not self.triggers:
            self.status = "retracted"

    def export(self, title):
        targets, remaining = [], []
        for (key, version), group in sorted(self.targets.items()):
            src = dict(id=public(key), version=public(version))
            missing = sorted(public(p) for p, at in group.items() if p and at)
            targets.append(dict(source=src, parts=sorted(public(p) for p in group if p),
                                whole="" in group, uncovered_parts=missing, whole_uncovered=bool(group.get(""))))
            if group.get(""):
                remaining.append(dict(source=src, parts=[]))
            if missing:
                remaining.append(dict(source=src, parts=missing))
        cancelled = next(reversed(self.removed.values())) if self.status == "retracted" else None
        row = dict(demand_id=self.id, unit=public(self.unit), unit_title=public(title), episode=self.number,
                   status=self.status, recurs_from=self.previous, triggers=sorted({x["result"] for x in self.triggers}),
                   required_mode=self.mode if self.triggers else None, needs_prereq=self.needs, retest_method=self.method,
                   targets=targets, uncovered_targets=remaining, evidence_ids=[x["id"] for x in self.triggers],
                   attempt_count=sum(x["result"] in ("wrong", "assisted") for x in self.triggers),
                   cause_count=sum(x["cause_count"] for x in self.triggers), retracted_evidences=list(self.removed),
                   latest_evidence=self.trace[-1] if self.trace else None, evidence=self.trace,
                   resolved_by=self.resolved_by, retracted_by=cancelled["id"] if cancelled else None,
                   retraction_reason="corrected_to_" + cancelled["result"] if cancelled else None)
        if self.merged_into:
            row.update(merged_into=self.merged_into, retraction_reason="merged_after_correction")
        return dict(row, state_hash=fingerprint(row))


class Replay:
    """沿用日志顺序和二轮的封存清单。每个知识点只向当前周期追加。"""

    def __init__(self, st):
        self.stats = practice.stats(st)
        require(self.stats, "请先启用二轮练习", 409)
        data = practice.state(st["events"])
        self.rid = data["rid"]
        self.series, self.demands, self.owner = {}, {}, {}
        self.progress, self.attempts, self.verify, self.registered = {}, {}, {}, {}
        self.titles = practice.catalog(st)
        self.titles.update({u: row["title"] for u, row in self.stats["units"].items()})
        self.conflict = bool(data["issues"] or st.get("conflicts"))
        for e in st["events"]:
            if e["t"] in ("rt_add", "rt_verify"):
                require(e.get("round_id") and isinstance(e.get("by"), str) and time_order(e.get("at")),
                        "复测记录的轮次或来源不完整", 409)
            if e.get("round_id") != self.rid:
                continue
            if e["id"] in data["history"]:
                self.attempt(e)
            elif e["t"] in ("rt_add", "rt_verify"):
                eid, fact = normalize(e["t"][3:], e["fact"], self.rid, None)
                require(eid == e["id"] and fact == e["fact"], "复测记录有冲突，请核对", 409)
                self.apply(e, fact)

    def push(self, slot, x):
        u, result = x["unit"], x["result"]
        self.progress[slot] = x
        series = self.series.setdefault(u, [])
        current = next((p for p in reversed(series) if p.status == "open"), None)
        ep = self.owner.get(slot)
        if ep is None:
            if result in TRIGGERS:
                ep = current or Episode(self.rid, x, series)
                if not current:
                    series.append(ep)
                    self.demands[ep.id] = ep
            elif (result == "correct" and current and x.get("demand_id", current.id) == current.id
                  and x["at"] >= current.opened):
                if slot[0] == "r2" and not current.matches_target(x):
                    return
                ep = current
            else:
                return
            self.owner[slot] = ep
        ep.put(slot, x)
        # 解除被更正后若已有后继周期，把后续证据并回最早仍有效的需求。
        if ep.status == "open" and current and current is not ep:
            ep, later = sorted([ep, current], key=lambda p: p.number)
            for key, row in list(later.rows.items()):
                self.owner[key] = ep
                ep.put(key, row)
            later.removed.update({r["id"]: dict(x, result="merged") for r in later.triggers})
            later.reset()
            later.status = "retracted"
            later.merged_into = ep.id

    def attempt(self, e):
        f = e["fact"]
        key = f["attempt_id"]
        old = self.attempts.get(key)
        require((old or {}).get("id") == e.get("replaces"), "二轮更正顺序有分歧，请核对", 409)
        self.attempts[key] = e
        units = {item["unit"]: item for item in f["units"]}
        for item in (old or {}).get("fact", {}).get("units", []):
            u = item["unit"]
            if u not in units:
                self.push(("r2", key, u), evidence(e, u, f, "withdrawn", []))
        for u, item in units.items():
            self.titles.setdefault(u, item["title"])
            causes = [c for c in f["causes"] if c["unit"] == u]
            parts = [p for c in causes for p in c["parts"]] or item["parts"]
            self.push(("r2", key, u), evidence(e, u, f, item["result"], parts, len(causes)))

    def apply(self, e, f):
        key = e["id"]
        self.registered[key] = f
        if f.get("action") == "open":
            self.push(("add", key), evidence(e, f["unit"], f, f["trigger"], f["parts"]))
            return
        ep = self.demands.get(f["demand_id"])
        require(ep and f["at"] >= ep.opened, "复测需求不存在或核验时间早于登记", 409)
        if f.get("action") == "prereq":
            require(ep.status == "open", "这条需求已结束", 409)
            ep.put(("add", key), dict(f, id=key, result="prereq"))
            return
        vid, previous = f["verify_id"], f.get("replaces")
        require(ep.unit == f["unit"], "复测与知识点不符", 409)
        require(self.verify.get(vid) == previous and
                (not previous or self.registered[previous]["demand_id"] == ep.id),
                "请核对核验编号、最新记录和原需求", 409)
        require(previous or ep.status == "open" or ep.status == "resolved" and f["result"] != "correct",
                "该需求已结束，请核对当前需求", 409)
        self.verify[vid] = key
        self.push(("verify", vid), evidence(e, ep.unit, f, f["result"], f["parts"]))

    def result(self):
        demands = [ep.export(self.titles.get(ep.unit, ep.unit)) for _, ep in sorted(self.demands.items())]
        progress = [detail(x) for x in self.progress.values() if x["result"] != "withdrawn"]
        pending = [x for x in progress if x["result"] == "pending"]
        totals = self.stats
        checked = any(k[0] == "r2" and x["result"] in ("wrong", "correct") for k, x in self.progress.items())
        history = dict(score=totals["score"] if checked else None,
                       units={public(k): summary(v) for k, v in totals["units"].items()},
                       detached=[dict(unit=public(v["unit"]), **summary(v)) for v in totals["detached"]])
        data = dict(schema_version=1, doc_ref=digest("document", self.rid), round_id=self.rid,
                    round_closed=totals["closed"], history_summary=history, pending_unverified=pending,
                    demands=demands, progress=progress)
        return dict(data, handoff_fingerprint=fingerprint(data))


def summary(row):
    result = {"score": row["score"] if any(row[m]["total"] for m in practice.MODES) else None}
    for mode in practice.MODES:
        b = row[mode]
        result[mode] = {k: b[k] if b["total"] else None for k in ("total", "wrong", "points", "percent")}
    return result


def replay(st):
    try:
        return Replay(st)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError):
        raise NoteError("复测记录不完整，请核对", 409)


def report(st, *, local=False):
    book = replay(st)
    require(not book.conflict and not st["problems"], "有记录冲突或损坏，请先核对", 409)
    result = book.result()
    if local:
        result["verify_heads"] = {v: dict(id=i, demand_id=book.registered[i]["demand_id"])
                                  for v, i in book.verify.items()}
    return result


def record(d, action, payload, by="user"):
    require(by == "user" or by in core.AGENTS, "请核对记录来源")
    with core.WLOCK, platform.file_lock(core.ensure_dir(d.home) / "practice.lock"):
        st = load(d)
        check_write(d, st)
        require(not st["pending"] and not st["problems"] and not st["mode_conflict"],
                "有待认可改动或记录异常，请先核对", 409)
        if "cheatsheet-v2" in core._formats(st["text"]):
            require(structure.parse(st["text"], st["parts"])["valid"], "请先核对复习稿结构", 409)
        book = replay(st)
        require(not book.conflict, "二轮记录有冲突，请核对", 409)
        eid, fact = normalize(action, payload, book.rid, core.now())
        prev = book.registered.get(eid)
        if prev:
            if "at" not in payload:
                fact["at"] = prev["at"]
            require(prev == fact, "同一复测编号的内容不同", 409)
            return eid
        u = fact.get("unit")
        if u is None:
            demand = book.demands.get(fact["demand_id"])
            u = demand and demand.unit
        eligible = set(practice.catalog(st))
        if book.stats["closed"]:
            eligible.update(book.stats["units"])
        require(u in eligible and u not in practice.duplicates(st), "知识点不存在或编号重复")
        book.apply({"id": eid}, fact)
        return d.event("rt_" + action, by, id=eid, round_id=book.rid, fact=fact)["id"]


def target_text(row):
    source = row["source"]
    prefix = source["id"] + " · 版本 " + source["version"]
    return prefix + " · " + ("、".join(row["parts"]) or "整题")


def overview(data, all_rows):
    """终端清单和转交正文共用状态与题源口径。"""
    score = data["history_summary"]["score"]
    state = "已封存" if data["round_closed"] else "进行中"
    groups = {"open": "待复测", "pending": "待核实", "resolved": "已解除", "retracted": "已撤回误判"}
    counts = {k: sum(x["status"] == k for x in data["demands"]) for k in groups}
    counts["pending"] = len(data["pending_unverified"])
    lines = ["# 复测清单", "", f"二轮{state}。历史错分 {score if score is not None else '暂无样本'}，"
             f"待复测 {counts['open']} 项，待核实 {counts['pending']} 项。"]
    for k, heading in groups.items():
        if not all_rows and k in ("resolved", "retracted"):
            continue
        lines.extend(["", f"## {heading}（{counts[k]}）", ""])
        if not counts[k]:
            lines.append("暂无。")
            continue
        lines.extend(["| 知识点 | 题源与小问 | 条件 | 编号 |", "| --- | --- | --- | --- |"])
        rows = data["pending_unverified"] if k == "pending" else [x for x in data["demands"] if x["status"] == k]
        for x in rows:
            mode = x.get("required_mode", x.get("mode"))
            cond = {"closed_book": "闭卷", "open_sheet": "允许查表", None: "已撤回"}[mode]
            if x.get("needs_prereq"):
                cond += "，先补前置"
            title = x.get("unit_title") or x["unit"]
            targets = x.get("uncovered_targets") or x.get("targets", [x])
            cells = (title, "；".join(map(target_text, targets)) or "已撤回", cond, x.get("demand_id") or x["id"])
            lines.append("| " + " | ".join(c.replace("|", r"\|") for c in cells) + " |")
    return "\n".join(lines), counts


def handoff(d, data, path):
    top, counts = overview(data, True)
    body = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)
    raw = (MARK + "\n\n" + top + "\n\n本文件不含排期与私密批注，由本人转交规划 AI。"
           "导出后仍待复测。请按需求编号和状态变化更新，不要重复安排。\n\n"
           "```json mdnote-retest-v1\n" + body + "\n```\n").encode()
    if path:
        requested = Path(path).expanduser().absolute()
        try:
            # 只解析到父目录，文件名本身若是链接则拒绝。后续写入也用核对过的目录。
            p = requested.parent.resolve() / requested.name
            protected = (d.path.resolve(), d.log.resolve(), d.home.resolve(), core.data_dir().resolve())
            require(requested.name not in ("", "..") and not platform.is_reparse_or_link(p) and p.suffix.lower() != ".jsonl"
                    and not any(p == base or base in p.parents for base in protected),
                    "请另选独立的转交文件", 409)
            if p.exists():
                approved = output.identity(p)
                with p.open("rb") as f:
                    require(f.readline(100).rstrip(b"\r\n") == MARK.encode(), "该文件不是复测导出，已保留原件", 409)
                output.replace(output._stage(p.parent, raw, 0o600), p, approved)
            else:
                output._write_new(p.parent, p.name, "", raw, 0o600, numbered=False)
        except OSError as err:
            raise NoteError("无法写入转交文件，请核对输出位置") from err
    return raw, dict(path=str(requested) if path else None, handoff_fingerprint=data["handoff_fingerprint"],
                     bytes=len(raw), counts=counts)
