"""只读解释同一份正文和切段结果。所有范围均为标准化正文的码点下标。"""
import re
from collections import defaultdict
from urllib.parse import unquote

import mdnote_core as core

_MODULE = r"[A-Z]{1,3}"
_NUM = r"[1-9][0-9]?"
_BLOCK = _MODULE + _NUM
_POINT = _BLOCK + r"-(?:0[1-9]|[1-9][0-9]{1,2})"
_CHILDREN = {
    "root": [("module", _MODULE)],
    "module": [("block", _BLOCK)],
    "block": [("point", _POINT)],
    "point": [("single", _POINT + "e" + _NUM), ("method", _BLOCK + "-m" + _NUM)],
    "combined": [("synthesis", "Q-e" + _NUM)],
    "appendix": [("entry", r"APP-a[1-9][0-9]{0,2}")],
}
_INDEX = dict(module="modules", block="blocks", point="points", single="questions",
              synthesis="questions", method="methods", entry="appendices")
_QUESTIONS = ("single", "synthesis")
_FIELDS = ("主知识点", "关联", "方法", "题源")
_SUSPECT = re.compile(r"^\s*(?:>\s*)*([-+*]\s*|\d+[.)]\s*)?(主知识点|关联|方法|题源)(?=\s|[:：]|$)")
_INLINE_FIELD = re.compile(r"(主知识点|关联|方法|题源)[*_]*\s*[：:]")
_ESCAPED_FIELD = re.compile(r"^\s*\\-\s*(?:主知识点|关联|方法|题源)[：:]")
_FIELD = re.compile(r"- (主知识点|关联|方法|题源)：([^\s].*?)\s*$")
_CODE = re.compile(r"(?<![`\\])(`+)(?!`).*?(?<!`)\1(?!`)")
_MATH = re.compile(r"(?<!\\)(\${1,2})(?!\$)(.*?)(?<!\\)\1(?!\$)")
_LINK = re.compile(r"(?<![!\\])\[[^]\n]*\]\(#([^\s)]*)\)")
_BAR = re.compile(r"(?<!\\)\|")
_LABEL = re.compile(r"^\s*标签[：:]")
_PROMPT_HTML = re.compile(r"(?<!\\)<(?:!--|![A-Za-z]+[^<>]*>|/?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>)")
_ORDER = {"module": 0, "combined": 1, "appendix": 2}


def _header(text, parts):
    """只认文件头。残缺的复习稿声明不能降为普通稿，正文示例则不参与分流。"""
    front = parts and parts[0]["key"] == core.FRONT
    lines = parts[0]["raw"].split("\n") if front else text.split("\n", 200)[:200]
    if not front and not re.fullmatch(r"\s*(?:[-.]+|format\b.*)?", lines[0].lstrip("\ufeff").rstrip()):
        return "plain", 0
    if not front and re.fullmatch(r"---[ \t]*", lines[0]):
        # 起始线存在但前 200 行未闭合。更晚的声明只能用来报错，不能启用新版。
        lines = text.split("\n")
    fields = []
    for n, line in enumerate(lines, 1):
        if not front and (core.HEAD.match(line) or core.FENCE.match(line)
                          or n > 1 and re.fullmatch(r"(---|\.\.\.)[ \t]*", line)):
            break
        if re.match(r"\s*format\b", line, re.I):
            fields.append((n, line))
    if len(fields) > 1 and front:
        return "plain", fields[1][0]
    for n, line in fields:
        if "cheatsheet" in line.lower():
            m = re.fullmatch(r"format:[ \t]*cheatsheet-(v[12])[ \t]*", line)
            if front:
                for i, other in enumerate(lines[1:], 2):
                    if re.fullmatch(r"\s*(?:-{1,2}|-{4,}|\.{1,2}|\.{4,})\s*", other):
                        return "plain", i
            if not front or not m or "\r" in text or text.startswith("\ufeff"):
                return "plain", n
            return m[1], 0
    return "plain", 0


def _identity(p, parent):
    lv, title = p["level"], p["title"]
    if lv == 1 and title:
        return "root", "@root"
    if not parent or parent["level"] != lv - 1:
        return None
    kind = parent["kind"]
    if kind == "root" and title in ("综合题", "附录"):
        role = "combined" if title == "综合题" else "appendix"
        return role, "@" + role
    if kind in _QUESTIONS and title in ("我的做法", "解答"):
        role = "attempt" if title == "我的做法" else "answer"
        return role, role + "/" + parent["id"]
    for role, pattern in _CHILDREN.get(kind, []):
        sep = " · " if role in ("module", "block") else " "
        m = re.fullmatch("(" + pattern + ")" + sep + r"\S.*", title)
        if m:
            return role, m[1]
    return None


def _lines(p):
    """按源行保留偏移。围栏中只保留正文占位，不读其中的语法。"""
    fence, pos = None, p["start"]
    for i, raw in enumerate(p["raw"].split("\n")):
        line, start = p["line"] + i, pos
        pos += len(raw) + 1
        if not i and p["level"]:
            continue
        f = core.FENCE.match(raw)
        if fence:
            token = fence[0]
            if f and f[1][0] == token[0] and len(f[1]) >= len(token) and not f[2].strip():
                fence = None
        elif f and not (f[1][0] == "`" and "`" in f[2]):
            fence = (f[1], line)
        else:
            yield line, start, raw, _CODE.sub(lambda m: " " * len(m[0]), raw), False
            continue
        yield line, start, raw, "", False
    if fence:
        yield fence[1], pos, "", "", True


def _suspect_relation(kind, scan):
    """题干还要查行中字段。转义仅覆盖开头一个字段，不豁免其后的文字。"""
    match = _SUSPECT.match(scan)
    if kind in _QUESTIONS:
        return bool(match or _INLINE_FIELD.search(_ESCAPED_FIELD.sub("", scan, count=1)))
    if not match or match[1] or match[2] != "方法":
        return bool(match)
    # 正文可以直接写“方法：先看符号”。空值或带编号的残缺关系仍须核对。
    value = scan[match.end():].lstrip(" \t：:")
    return not value or bool(re.match(r"[A-Z]{1,3}[0-9]{0,2}-", value))


def _components(graph):
    """两遍迭代求强连通分量。分支、汇合及很长的依赖链不依赖递归深度。"""
    inverse = defaultdict(list)
    for src, targets in graph.items():
        for dst in targets:
            inverse[dst].append(src)
    visited, order = set(), []
    for node in graph:
        stack = [(node, False)]
        while stack:
            v, finish = stack.pop()
            if finish:
                order.append(v)
            elif v not in visited:
                visited.add(v)
                stack.append((v, True))
                stack.extend((w, False) for w in graph.get(v, []))
    roots = {}
    for node in reversed(order):
        stack = [node]
        while stack:
            v = stack.pop()
            if v not in roots:
                roots[v] = node
                stack.extend(inverse[v])
    return roots


class _Book:
    def __init__(self):
        self.out = dict(schema="plain", valid=True, objects=[], modules=[], blocks=[], points=[],
                        questions=[], methods=[], appendices=[], refs=[], ref_by={}, by_id={},
                        by_key={}, duplicates={}, diagnostics=[])
        self.seen = set()
        self.parents = {}
        self.children = defaultdict(list)
        self.origins = []
        self.html_prompts = set()

    def issue(self, obj, code, message, line=None, severity="error", *, edge=None):
        n = edge["line"] if edge else line or (obj["line"] if obj else 1)
        key = (n, code, obj["key"] if obj else None, edge["range"][0] if edge else None)
        if key in self.seen:
            return
        self.seen.add(key)
        diagnostic = dict(line=n, code=code, severity=severity, message=message,
                          affected_ids=[obj["id"]] if obj else [])
        if edge:
            diagnostic["range"] = edge["range"].copy()
        self.out["diagnostics"].append(diagnostic)
        if severity != "error":
            return
        self.out["valid"] = False
        # 排版和普通跳转错误只影响文档检查。身份仍然明确，不能让已有作答脱离目录。
        if not obj or code in ("TABLE_MATH", "LEGACY_LABEL", "HTML") or (edge and edge["kind"] == "link"):
            return
        obj["valid"] = False
        if obj["kind"] in ("answer", "attempt"):
            self.parents[obj["key"]]["valid"] = False

    def index(self, parts, size):
        stack, phase, ids = [], 0, defaultdict(list)
        for p in parts:
            if not p["level"]:
                if p["key"] != core.FRONT and p["raw"].strip():
                    self.issue(None, "LEVEL", "总标题之前只能留空行", p["line"])
                continue
            start = p["start"]
            while stack and stack[-1]["level"] >= p["level"]:
                stack.pop()["subtree_range"][1] = start
            parent = stack[-1] if stack else None
            identity = _identity(p, parent)
            kind, uid = identity or ("invalid", "@invalid/" + str(p["line"]))
            obj = {k: p[k] for k in ("key", "title", "level", "line", "hash")}
            obj.update(kind=kind, id=uid, valid=True, parent_id=parent["id"] if parent else None,
                       range=[start, start + len(p["raw"])], subtree_range=[start, size])
            stack.append(obj)
            self.out["objects"].append(obj)
            self.out["by_key"][p["key"]] = obj
            self.parents[p["key"]] = parent
            if not identity:
                bad_id = parent and parent["level"] + 1 == p["level"] and parent["kind"] in _CHILDREN
                self.issue(obj, "ID" if bad_id else "LEVEL", "请核对标题层级、编号范围和名称")
                if parent and parent["kind"] in _QUESTIONS + ("answer", "attempt"):
                    owner = parent if parent["kind"] in _QUESTIONS else self.parents[parent["key"]]
                    owner["valid"] = False
                continue
            ids[uid].append(obj)
            if parent:
                self.children[parent["key"]].append(obj)
            if kind in _INDEX:
                self.out[_INDEX[kind]].append(obj)
            if kind in _ORDER:
                if _ORDER[kind] < phase:
                    self.issue(obj, "LEVEL", "模块之后依次放综合题区、附录区")
                phase = max(phase, _ORDER[kind])
            self.connect(obj, parent)
        if "@root" not in ids:
            self.issue(None, "LEVEL", "请提供一个一级总标题")
        for uid, group in ids.items():
            if len(group) == 1:
                self.out["by_id"][uid] = group[0]
            else:
                self.out["duplicates"][uid] = [{k: x[k] for k in ("line", "range", "key")} for x in group]
                group[0]["valid"] = False
                if group[0]["kind"] in ("answer", "attempt"):
                    for child in group:
                        self.parents[child["key"]][child["kind"] + "_key"] = None
                for x in group[1:]:
                    self.issue(x, "DUPLICATE", f"编号或标题 {uid} 重复，首次在第 {group[0]['line']} 行")

    def connect(self, obj, parent):
        kind, uid = obj["kind"], obj["id"]
        if kind == "block":
            obj["point_ids"] = []
            if not re.fullmatch(parent["id"] + _NUM, uid):
                self.issue(obj, "ID", "题型编号需要匹配模块")
        elif kind == "point":
            obj.update(block_id=parent["id"], method_ids=[], question_ids=[])
            parent["point_ids"].append(uid)
            if uid.split("-")[0] != parent["id"]:
                self.issue(obj, "MOVED", f"{uid} 沿用原编号，现属 {parent['id']}", severity="info")
        elif kind == "method":
            obj["method_refs"] = []
            parent["method_ids"].append(uid)
        elif kind in _QUESTIONS:
            obj.update(primary_point=None, related_points=[], method_refs=[], answer_key=None,
                       attempt_key=None, prompt_range=None, meta_range=None, mask_candidate=False, source_meta=None)
            if kind == "single":
                parent["question_ids"].append(uid)
                obj["primary_point"] = parent["id"]
                if uid.split("e")[0] != parent["id"]:
                    self.issue(obj, "ID", "例题编号与所在知识点不符，请核对归属")
        elif kind in ("answer", "attempt"):
            field = kind + "_key"
            if not parent[field]:
                parent[field] = obj["key"]

    def edge(self, obj, uid, kind, n, start, end):
        edge = dict(from_id=obj["id"], to_id=uid, kind=kind, line=n, range=[start, end], status="ok")
        self.out["refs"].append(edge)
        self.origins.append(obj)

    def body(self, p, obj):
        rows, suspects, content = [], [], []
        prompt = {}
        display = False
        for n, start, raw, scan, unclosed in _lines(p):
            if unclosed:
                self.issue(obj, "FENCE", "代码块没有配对", n)
                continue
            rows.append((n, start, raw))
            if _suspect_relation(obj["kind"], scan):
                suspects.append(len(rows) - 1)
                continue
            if _LABEL.match(scan):
                self.issue(obj, "LEGACY_LABEL", "新版不使用旧标签行", n)
                continue
            if raw.strip():
                content.append((start + len(raw) - len(raw.lstrip()), start + len(raw.rstrip())))
            if re.match(r" {0,3}#{7,}(?:\s|$)", scan):
                self.issue(obj, "LEVEL", "标题不能超过六级", n)
            # 先配对同一公式的定界符，避免把相邻两格的列分隔符算成公式内容。
            if re.match(r"\s*(?:>\s*)*\|", scan) and any(_BAR.search(m[2]) for m in _MATH.finditer(scan)):
                self.issue(obj, "TABLE_MATH", r"表格里的公式含有 |，请核对后使用 \mid", n)
            visible = _MATH.sub(lambda m: " " * len(m[0]), scan)
            if re.fullmatch(r"\s*(?:>\s*)*\$\$\s*", visible):
                display = not display
            if display:
                continue
            if obj["kind"] in _QUESTIONS:
                prompt[n] = visible
            for m in _LINK.finditer(visible):
                self.edge(obj, unquote(m[1]), "link", n, start + m.start(1), start + m.end(1))
        kind = obj["kind"]
        # 被拒的疑似字段已经报错，不能再据此断定本段为空。合法尾行不算正文。
        valid_tail = not suspects or self.relations(obj, rows, suspects)
        if kind in _CHILDREN and kind != "point":
            roles = {k for k, _ in _CHILDREN[kind]}
            if not any(x["kind"] in roles for x in self.children[obj["key"]]):
                self.issue(obj, "EMPTY", "这个层级还缺少下一级内容")
        elif not content and valid_tail and kind != "invalid":
            self.issue(obj, "EMPTY", "请补齐本段正文，未准备好的可选栏目可直接省略")
        if kind in _QUESTIONS and content:
            obj["prompt_range"] = [content[0][0], content[-1][1]]
            # 只检查题干。跨行标签报起始行，保留引用以便核对和保护所引用的方法。
            lines = "\n".join(prompt.get(n, "") for n, _, _ in rows)
            line, pos = p["line"] + 1, 0
            for tag in _PROMPT_HTML.finditer(lines):
                line += lines.count("\n", pos, tag.start())
                pos = tag.start()
                self.html_prompts.add(obj["key"])
                self.issue(obj, "HTML", "题干请用 Markdown，去掉 HTML 标签和自定义样式", line)

    def relations(self, obj, rows, indices):
        first, last = indices[0], indices[-1]
        q = self.parents[obj["key"]] if obj["kind"] == "answer" else obj
        def fail(n):
            self.issue(obj, "RELATION", "请核对关系行的位置、空行、字段顺序、全角冒号和编号", n)
            return False
        if (q["kind"] not in (*_QUESTIONS, "method") or (obj is q and q.get("answer_key"))
                or first == 0 or rows[first - 1][2].strip() or any(x[2].strip() for x in rows[last+1:])
                or last - first + 1 != len(indices)):
            return fail(rows[first][0])
        allowed = {"single": _FIELDS[2:], "synthesis": _FIELDS, "method": ("方法",)}[q["kind"]]
        values, edges, previous = {}, [], -1
        for i in indices:
            n, pos, raw = rows[i]
            m = _FIELD.fullmatch(raw)
            if not m or m[1] not in allowed or _FIELDS.index(m[1]) <= previous:
                return fail(n)
            previous = _FIELDS.index(m[1])
            if m[1] == "题源":
                source = re.fullmatch(r"([a-zA-Z0-9._-]+)@([a-zA-Z0-9._-]+)", m[2])
                if not source:
                    return fail(n)
                values["source_meta"] = dict(id=source[1], version=source[2])
                continue
            ids = [s.strip() for s in m[2].split(",")]
            if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[a-zA-Z0-9-]+", s) for s in ids):
                return fail(n)
            if (previous == 0 and len(ids) != 1) or (previous == 1 and values.get("primary_point") in ids):
                return fail(n)
            values[("primary_point", "related_points", "method_refs")[previous]] = ids[0] if not previous else ids
            offset = m.start(2)
            for uid in ids:
                offset = raw.index(uid, offset) + len(uid)
                edges.append((uid, ("primary", "related", "method")[previous], n, pos + offset - len(uid), pos + offset))
        if q["kind"] == "synthesis" and not all(k in values for k in ("primary_point", "related_points")):
            return fail(rows[first][0])
        q.update(values, meta_range=[rows[first][1], rows[last][1] + len(rows[last][2].rstrip())])
        for edge in edges:
            self.edge(q, *edge)
        return True

    def resolve(self):
        out = self.out
        dependencies = defaultdict(list)
        pairs = list(zip(self.origins, out["refs"]))
        for src, edge in pairs:
            uid, role = edge["to_id"], edge["kind"]
            target = out["by_id"].get(uid)
            expected = {"primary": ("point",), "related": ("point",), "method": ("method",)}
            if not target and uid not in out["duplicates"]:
                edge["status"] = "missing"
                self.issue(src, "DANGLING", f"找不到引用目标 {uid}", edge=edge)
            elif not target or target["kind"] not in expected.get(role, _INDEX):
                edge["status"] = "ambiguous" if not target else "wrong_type"
                self.issue(src, "TARGET", f"引用目标 {uid} 重复或类型不符", edge=edge)
            elif src["id"] in out["duplicates"]:
                edge["status"] = "ambiguous"
            elif role == "method" and src["kind"] == "method":
                dependencies[src["id"]].append(uid)
        roots = _components(dependencies)
        for src, edge in pairs:
            if edge["kind"] == "method" and edge["status"] == "ok" and src["kind"] == "method":
                if roots[src["id"]] == roots[edge["to_id"]]:
                    edge["status"] = "cycle"
                    self.issue(src, "CYCLE", f"方法 {src['id']} 引用 {edge['to_id']} 形成循环", edge=edge)
        for q in out["questions"]:
            if q["kind"] == "synthesis" and q["valid"] and not q["primary_point"]:
                self.issue(q, "RELATION", "综合题需要一个主知识点和至少一个关联知识点")
        for obj in out["objects"]:
            parent = self.parents[obj["key"]]
            if parent and not parent["valid"]:
                obj["valid"] = False
        for src, edge in pairs:
            if edge["status"] == "ok":
                if not src["valid"] or not out["by_id"][edge["to_id"]]["valid"]:
                    edge["status"] = "unavailable"
                else:
                    out["ref_by"].setdefault(edge["to_id"], []).append(edge)
        blocked = {e["from_id"] for e in out["refs"] if e["kind"] != "link" and e["status"] != "ok"}
        for q in out["questions"]:
            q["mask_candidate"] = q["valid"] and q["id"] not in blocked and q["key"] not in self.html_prompts
        for pt in out["points"]:
            if pt["valid"] and not pt["question_ids"] and not any(
                    e["kind"] in ("primary", "related") for e in out["ref_by"].get(pt["id"], [])):
                self.issue(pt, "NO_QUESTION", f"{pt['id']} 未配题，先保留缺口", severity="info")
        out["refs"].sort(key=lambda e: e["range"][0])

    def finish(self, text):
        """短号只在这一份标准化正文中有效。关系用目标范围，其余用整行的码点范围。"""
        out = self.out
        out["snapshot"] = core.sha(text)
        rows = out["diagnostics"]
        rows.sort(key=lambda d: (d["line"], d.get("range", (-1,))[0], d["code"],
                                 tuple(d["affected_ids"]), d["message"]))
        numbers = defaultdict(set)
        if rows:
            starts = [0] + [m.end() for m in re.finditer("\n", text)]
            for i, d in enumerate((r for r in rows if r["severity"] == "error"), 1):
                n = d["line"]
                d.setdefault("range", [starts[n - 1], starts[n] - 1 if n < len(starts) else len(text)])
                d["issue_id"] = f"{i:03d}"
                for uid in d["affected_ids"]:
                    numbers[uid].add(i)
        # 只关联被阻断的父子段及依赖。普通导航失效不连带其他题。
        for obj in reversed(out["objects"]):
            parent = self.parents[obj["key"]]
            if parent and not parent["valid"] and parent["kind"] in (*_QUESTIONS, "answer", "attempt"):
                numbers[parent["id"]].update(numbers[obj["id"]])
        for obj in out["objects"]:
            parent = self.parents[obj["key"]]
            if parent and not parent["valid"]:
                numbers[obj["id"]].update(numbers[parent["id"]])
        for edge in out["refs"]:
            if edge["kind"] != "link" and edge["status"] == "unavailable" and not out["by_id"][edge["to_id"]]["valid"]:
                numbers[edge["from_id"]].update(numbers[edge["to_id"]])
        for obj in out["objects"]:
            obj["issue_ids"] = [f"{i:03d}" for i in sorted(numbers[obj["id"]])]
        return out


def blocked_view(text):
    """展示段不能与原文逐段对齐时，不复用旧索引或另一份正文的诊断。"""
    book = _Book()
    book.issue(None, "SNAPSHOT", "展示段与目录尚未对齐，请先核对外部变化")
    return book.finish(text)["diagnostics"]


def parse(text: str, parts: list[dict]) -> dict:
    """只接收 Doc.read 后的一次完整切段。重新核对包括标题和键，防止混用另一版位置。"""
    book = _Book()
    out = book.out
    if not isinstance(text, str) or not isinstance(parts, list) or parts != core.split(text):
        book.issue(None, "SNAPSHOT", "正文和切段不属于同一份快照，请重新读取")
        return book.finish(text if isinstance(text, str) else "")
    out["schema"], problem = _header(text, parts)
    if problem:
        book.issue(None, "FORMAT", "文件头需要唯一完整的 format: cheatsheet-v1 或 format: cheatsheet-v2", problem)
    if out["schema"] == "v2":
        # 默认保护无法识别时阻止初稿通过检查，仍保留已解析的目录和原有保护设置。
        if not core.is_sheet(text):
            n = next(i for i, line in enumerate(parts[0]["raw"].split("\n"), 1) if line.startswith("format:"))
            book.issue(None, "PROTECTION", "格式声明超出现有默认保护的识别范围，请把它放在开头分隔线之后并核对保护状态", n)
        book.index(parts, len(text))
        for p in parts:
            if p["level"]:
                book.body(p, out["by_key"][p["key"]])
        book.resolve()
    return book.finish(text)
