"""新版稿的本人维护。先按当前稿的绝对码点范围准备全部修改，验完整稿后只调用一次 change。"""
from __future__ import annotations

import json

import mdnote_core as core
import mdnote_guard as guard
import mdnote_ops as ops
import mdnote_proposals as proposals
import mdnote_structure as structure
from mdnote_core import NoteError


QUESTIONS = ("single", "synthesis")
LABELS = {"range_edit": "局部编辑", "extract_method": "提炼通用方法", "reuse_methods": "调整通用方法",
          "replace_question": "替换代表题", "merge_questions": "合并代表题", "delete_object": "删除"}


def require(ok, message, status=422, **details):
    if not ok:
        raise NoteError(message, status, **details)


def read_list(path):
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError):
        values = None
    require(isinstance(values, list), "本机维护记录读不出来，已停止保存", 409)
    return values


def field(value, name, *, optional=False, line=False):
    text = core.clean_text(value, core.MAX_MD).strip()
    require(text or optional, "请填写" + name)
    require(not line or "\n" not in text, name + "只能写一行")
    require(not text or len(core.split("# 内容\n\n" + text)) == 1, name + "不能插入新标题")
    return text


def apply_edits(text, edits):
    items, cursor = [], 0
    for start, end, value in sorted(edits):
        require(cursor <= start <= end <= len(text), "多处修改范围重叠，请重新核对", 409)
        items.extend((text[cursor:start], value))
        cursor = end
    return "".join(items) + text[cursor:]


def methods(text, book, q, ids, body=None):
    """只替换方法行，保留其余字段、顺序及原段尾。精简解答也在同一段内完成。"""
    owner = book["by_key"].get(q.get("answer_key"), q)
    start, end = owner["range"]
    raw = text[start:end]
    base, tail = raw.rstrip("\n"), raw[len(raw.rstrip("\n")):]
    if q.get("meta_range"):
        lo, hi = q["meta_range"]
        base, rows = text[start:lo].rstrip("\n"), text[lo:hi].split("\n")
    else:
        rows = []
    if body is not None:
        base = raw.split("\n", 1)[0] + "\n\n" + body
    rows = [r for r in rows if not r.startswith("- 方法：")]
    if ids:
        at = len(rows) - int(bool(rows and rows[-1].startswith("- 题源：")))
        rows.insert(at, "- 方法：" + ", ".join(ids))
    return start, end, base + ("\n\n" + "\n".join(rows) if rows else "") + tail


def outside(book, obj):
    """按整个子树排除内部引用。同一行多个链接分别计数。"""
    a, b = obj["subtree_range"]
    refs = []
    for edge in book["refs"]:
        origin = book["by_id"][edge["from_id"]]
        target = book["by_id"][edge["to_id"]]
        if a <= target["range"][0] < b and not a <= origin["range"][0] < b:
            if origin["kind"] in ("answer", "attempt"):
                origin = book["by_id"][origin["parent_id"]]
            refs.append(dict(id=origin["id"], kind=edge["kind"], title=origin["title"]))
    return refs


def redirect(text, old, target):
    # 已先换题或删段，重新切段得到此时的偏移。只改解析器确认的链接，不碰同名文字、公式、代码。
    book = structure.parse(text, core.split(text))
    edits = []
    for edge in book["refs"]:
        if edge["to_id"] == old and edge["kind"] == "link":
            require(target, "正文仍有链接，请先处理引用", 409)
            edits.append((*edge["range"], target))
    if edits:
        text = apply_edits(text, edits)
        book = structure.parse(text, core.split(text))
        edits = []
    for obj in book["objects"]:
        if old in obj.get("method_refs", ()):
            ids = [target if i == old else i for i in obj["method_refs"]]
            edits.append(methods(text, book, obj, list(dict.fromkeys(i for i in ids if i))))
    return apply_edits(text, edits)


class Plan:
    def __init__(self, d, state, body):
        self.d, self.st, self.b = d, state, body
        self.text = state["text"]
        self.parts = core.split(self.text)
        self.book = structure.parse(self.text, self.parts)
        require(self.book["schema"] == "v2" and self.book["valid"], "请先核对新版复习稿的结构", 409)
        self.ids = self.book["by_id"]
        self.action = body.get("action")
        require(isinstance(self.action, str) and self.action in LABELS, "请选择维护操作")
        self.used = read_list(d.home / "used.json")
        require(all(isinstance(i, str) for i in self.used), "已用编号记录有误，请核对", 409)
        self.reserved = set(self.used)
        self.result = None
        self.edits = []
        self.redirect = None
        self.expected = set(self.ids)
        self.segment = None

    def obj(self, key, base):
        require(isinstance(key, str) and key in self.book["by_key"], "所选位置已变化", 409)
        obj = self.book["by_key"][key]
        require(base == obj["hash"], "这段刚被改过，请核对后重试", 409,
                code="conflict", current=self.text[slice(*obj["range"])])
        return obj

    def numbers(self, ids, kind):
        require(isinstance(ids, list) and all(isinstance(i, str) and self.ids.get(i, {}).get("kind") == kind
                                              for i in ids), "请检查编号和引用类型")
        return list(dict.fromkeys(ids))

    def allocate(self, prefix):
        taken = self.reserved | self.ids.keys()
        if self.accepted:
            taken.update(structure.parse(self.accepted, core.split(self.accepted))["by_id"])
        for i in range(1, 100):
            uid = prefix + str(i)
            if uid not in taken:
                self.reserved.add(uid)
                self.result = uid
                return uid
        raise NoteError("这里的编号已用完，请先整理题目", 409)

    def range_edit(self, obj):
        b = self.b
        i = core.index(self.parts, obj["key"])
        raw = self.parts[i]["raw"]
        a, z = b.get("start"), b.get("end")
        require(type(a) is type(z) is int and 0 <= a < z <= len(raw), "请在同一段重新选中文字")
        require(raw[a:z] == b.get("expected"), "选中的原文已变化，请重新核对", 409, current=raw)
        require("\n" in raw and a > raw.index("\n"), "请保留段首标题和原编号")
        mid = raw[:a] + core.clean_text(b.get("replacement"), core.MAX_MD) + raw[z:]
        guard.edit(self.d, self.st, self.parts, i, mid)
        require(i+1 == len(self.parts) or mid.endswith("\n"), "请保留下一段的换行")
        self.segment = (i, mid)
        self.edits.append((*obj["range"], mid))

    def extract(self, q):
        b = self.b
        key = b.get("point", q["primary_point"])
        point = self.ids.get(key) if isinstance(key, str) else None
        require(point and point["kind"] == "point", "请选择所属知识点")
        if "point_base" in b:
            self.obj(point["key"], b["point_base"])
        title = field(b.get("title"), "方法名称", line=True)
        body = field(b.get("body"), "方法正文")
        uid = self.allocate(point["block_id"] + "-m")
        self.expected.add(uid)
        simple = b.get("simplify_answer", False)
        require(type(simple) is bool, "请明确是否精简解答")
        answer = None
        if simple:
            self.obj(q["answer_key"], b.get("answer_base"))
            answer = field(b.get("new_answer"), "精简解答")
        self.edits.append(methods(self.text, self.book, q, q["method_refs"]+[uid], answer))
        pos = point["subtree_range"][1]
        gap = "" if self.text[:pos].endswith("\n\n") else "\n" if self.text[:pos].endswith("\n") else "\n\n"
        self.edits.append((pos, pos, f"{gap}##### {uid} {title}\n\n{body}\n\n"))

    def retire(self, obj, target=None):
        b, uid = self.b, obj["id"]
        refs = outside(self.book, obj)
        mode = b.get("ref_mode", "block")
        method = obj["kind"] == "method"
        if refs:
            if mode == "retarget" and method:
                target = b.get("retarget_id")
                self.numbers([target], "method")
                require(target != uid, "请选择另一种方法")
            elif mode == "unlink" and method and all(r["kind"] == "method" for r in refs):
                target = None
            elif mode != "retarget" or not target:
                raise NoteError("其他位置还在引用这里，请先选择处理方式", 409, refs=refs)
            self.redirect = uid, target
        a, z = obj["subtree_range"]
        for item in self.book["objects"]:
            if a <= item["range"][0] < z:
                self.expected.remove(item["id"])
                if item["kind"] not in ("answer", "attempt"):
                    self.reserved.add(item["id"])

    def question(self, q):
        b, uid = self.b, q["id"]
        combine = self.action == "merge_questions"
        if combine:
            drop = self.obj(b.get("drop"), b.get("drop_base"))
            require(drop["kind"] == q["kind"] and uid != drop["id"] and q["parent_id"] == drop["parent_id"],
                    "只能合并同一知识点的两道例题，或两道综合题")
            self.retire(drop, uid)
            self.edits.append((*drop["subtree_range"], ""))
        else:
            uid = self.allocate("Q-e" if q["kind"] == "synthesis" else q["parent_id"]+"e")
            self.retire(q, uid)
            self.expected.add(uid)
        title = field(b.get("title"), "题名", line=True)
        stem = field(b.get("stem"), "题干")
        answer = b.get("answer")
        if "answer" not in b and combine and q["answer_key"]:
            a = self.book["by_key"][q["answer_key"]]["range"]
            answer = self.text[a[0]:q["meta_range"][0] if q["meta_range"] else a[1]].partition("\n")[2]
        answer = field(answer if answer is not None else "", "解答", optional=True)
        head = "#" * q["level"]
        chunks = [f"{head} {uid} {title}", stem]
        if answer:
            chunks.extend([head+"# 解答", answer])
            self.expected.add("answer/"+uid)
        else:
            self.expected.discard("answer/"+uid)
        rows = []
        if q["kind"] == "synthesis":
            related = self.numbers(b.get("related_points", q["related_points"]), "point")
            rows += ["- 主知识点："+q["primary_point"], "- 关联："+", ".join(related)]
        else:
            require(not b.get("related_points"), "例题由所在知识点确定归属")
        ids = self.numbers(b.get("method_ids", q["method_refs"]), "method")
        if ids:
            rows.append("- 方法："+", ".join(ids))
        old = q.get("source_meta")
        source = b.get("source", old["id"]+"@"+old["version"] if combine and old else "")
        if source:
            rows.append("- 题源："+field(source, "题源", line=True))
        if rows:
            chunks.append("\n".join(rows))
        if combine and q["attempt_key"]:
            loc = self.book["by_key"][q["attempt_key"]]["range"]
            chunks.append(self.text[slice(*loc)].rstrip("\n"))
        self.edits.append((*q["subtree_range"], "\n\n".join(chunks)+"\n\n"))

    def prepare(self):
        self.accepted = self.d.accepted()
        b, action = self.b, self.action
        name = {"extract_method":"question", "reuse_methods":"question", "merge_questions":"keep"}.get(action, "unit")
        obj = self.obj(b.get(name), b.get("base"))
        self.result = obj["id"]
        if action == "range_edit":
            self.range_edit(obj)
        elif action == "delete_object":
            require(obj["kind"] in QUESTIONS+("method","point","entry"), "不可删除这个层级")
            self.retire(obj)
            self.edits.append((*obj["subtree_range"], ""))
        else:
            require(obj["kind"] in QUESTIONS, "请先选择一道题")
            if action == "extract_method":
                self.extract(obj)
            elif action == "reuse_methods":
                ids = self.numbers(b.get("method_ids"), "method")
                self.edits.append(methods(self.text, self.book, obj, ids))
            else:
                self.question(obj)
        trial = apply_edits(self.text, self.edits)
        if self.redirect:
            trial = redirect(trial, *self.redirect)
        result = structure.parse(trial, core.split(trial))
        if result["schema"] != "v2" or not result["valid"]:
            issue = next(e for e in result["diagnostics"] if e["severity"] == "error")
            raise NoteError(issue["message"], 422)
        require(result["by_id"].keys() == self.expected, "修改范围内出现了额外标题或编号")
        require(trial != self.text, "内容没有变化")
        self.trial = trial

    def write(self):
        if self.segment:
            i, mid = self.segment
            ops.change(self.d, self.st, LABELS[self.action], lambda _: (i,i+1), lambda *_: mid, exact=True)
        else:
            ops.change(self.d, self.st, LABELS[self.action], lambda ps: (0,len(ps)), lambda *_: self.trial,
                       isolate=True)


def apply(d, b):
    with core.WLOCK:
        op = b.get("operation_id")
        require(isinstance(op, str) and 0 < len(op.strip()) <= 128, "请刷新后重新操作", 409)
        require(b.get("by", "user") == "user", "请通过建议和审批修改正文", 403)
        fp = proposals.digest(b)
        path = d.home / "ops.json"
        records = read_list(path)
        for row in records:
            require(isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ("op","fp","id")),
                    "本机维护记录不完整，请核对", 409)
            if row["op"] == op:
                require(row["fp"] == fp, "同一次操作的内容已经变化，请重新核对", 409)
                return {"id":row["id"]}
        st = ops.load(d)
        review = proposals.decorate(d, st)
        if not b.get("stamp") or review["stamp"] != b["stamp"]:
            key = b.get("unit") or b.get("question") or b.get("keep")
            p = next((p for p in core.split(st["text"]) if p["key"] == key), None)
            raise NoteError("原文已更新，请核对最新内容", 409, code="conflict", current=p and p["raw"])
        proposals.check_write(d, st)
        # 位置事件按时刻回放，不能让已有的未来记录覆盖本次隔离或随后的撤销。
        now = core.now()
        require(not any(e["t"] in ("anchor", "comment", "look", "suggest") and e.get("at", "") > now
                        for e in st["events"]), "记录时间晚于本机，请先核对时间", 409)
        require(not (st["pending"] or st["mode_conflict"] or st["problems"] or review["whole"] or review["external"])
                and (not st["strict"] or d.accepted() == st["text"]), "请先核对外部变化和认可版本", 409)
        st["guard"] = review["stamp"]
        plan = Plan(d, st, b)
        plan.prepare()
        # 已分配的号即使随后撤销也不再使用。写正文之前先确保能保存编号记录。
        if plan.reserved != set(plan.used):
            core.write_json(d.home / "used.json", sorted(plan.reserved))
        plan.write()
        core.write_json(path, records[-99:] + [dict(op=op, fp=fp, id=plan.result)])
        return {"id":plan.result}
