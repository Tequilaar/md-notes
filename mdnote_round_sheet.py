"""只读核对新建的二轮初稿。旧资料、计分和普通打开均不依赖此模板。"""
import re
from types import SimpleNamespace

import mdnote_core as core
import mdnote_document as document
import mdnote_structure as structure
from mdnote_practice import sections
from mdnote_tables import KINDS


def content(p):
    lines = p["raw"].splitlines()[1:]
    return any(s.strip() and not core.LABEL_LINE.fullmatch(s.strip()) for s in lines)


def _v1(text, parts):
    errors, info = [], []
    if not (core.is_sheet(text) and parts and parts[0]["key"] == core.FRONT and
            re.search(r"^format:[ \t]*cheatsheet-v1[ \t]*$", parts[0]["raw"], re.M)):
        errors.append("文件头需要单独一行 format: cheatsheet-v1")
    if len([p for p in parts if p["level"] == 1]) != 1:
        errors.append("每份初稿应有一个一级总标题")
    stack, modules, topics = {}, set(), {}
    answers = set()
    for p in parts:
        lv, title, uid = p["level"], p["title"], p["id"]
        if not lv:
            continue
        def issue(msg):
            errors.append(f"第 {p['line']} 行「{title}」{msg}")
        stack = {k:v for k,v in stack.items() if k < lv}
        parent = stack.get(lv-1, {})
        stack[lv] = p
        kind = stack.get(4, {}).get("title", "")
        topic = core.code_of(stack[3]) if 3 in stack else ""
        if lv > 1 and not parent:
            issue("缺少上级标题")
        if uid and lv != 5:
            issue("编号知识点和题目应放在五级标题")
        if lv == 2:
            code = core.code_of(p)
            if not code.isalpha():
                issue("模块需要大写字母代号，例如 A · 基础")
            if code in modules:
                issue("模块代号重复")
            modules.add(code)
        elif lv == 3:
            module = core.code_of(parent) if parent else ""
            if not module or not re.fullmatch(re.escape(module)+r"[0-9]{1,2}", topic):
                issue("请使用所属模块加数字，例如 A1 · 比较区间")
            if topic in topics:
                issue("题型代号重复")
            topics[topic] = {"points":0, "questions":[]}
        elif lv == 4:
            if title not in KINDS:
                issue("分类应为" + "、".join(KINDS))
        elif lv == 5:
            if kind in ("解答方法", "易错"):
                if uid:
                    issue(f"「{kind}」不要占用知识点编号。专属内容写在该知识点下的六级标题里")
                continue
            if not uid or not uid.startswith(topic + "-") or topic not in topics:
                issue("条目编号需与所在题型一致")
                continue
            if not content(p):
                issue("请补齐正文")
            if kind == "知识点" and core.is_item(p):
                name = title[len(uid):].lstrip(" ·:：")
                if not name or name.startswith(("解答方法","易错")) or name in ("题目","解答"):
                    issue("知识点需要独立名称，方法和提醒请另列")
                if core.label_of(p["raw"])[0] not in core.LABELS:
                    issue("请在知识点标题后单独写一行标签，初稿用「标签：待定」")
                topics[topic]["points"] += 1
            elif kind == "题目" and uid.startswith(topic+"-e"):
                topics[topic]["questions"].append(p)
            else:
                issue("知识点用 A1-01 这样的编号，题目用 A1-e1 这样的编号")
        elif lv == 6:
            if kind == "题目" and title == "解答" and parent.get("id"):
                if parent["key"] in answers:
                    issue("一道题有多个解答标题，请合并到同一题下")
                if content(p):
                    answers.add(parent["key"])
            elif kind == "题目" and title != "我的做法":
                issue("题下请单列「解答」或「我的做法」")
            elif kind == "知识点" and title not in ("解答方法", "易错"):
                issue("知识点下可单列「解答方法」或「易错」")
    for code, data in topics.items():
        if not data["points"]:
            errors.append(f"{code} 缺少可单独核对的知识点")
        if not data["questions"]:
            info.append(f"{code} 未配题，先保留缺口")
        for p in data["questions"]:
            if p["key"] not in answers:
                errors.append(f"第 {p['line']} 行 {p['id']} 缺少解答，请在题干后另列六级「解答」并填写内容")
    pages = sections(parts)
    if not topics or [p["code"] for p in pages] != list(topics):
        errors.append("实际分块和三级主题不一致，请检查模块与题型标题")
    points = sum(t["points"] for t in topics.values())
    questions = sum(len(t["questions"]) for t in topics.values())
    info.insert(0, f"识别到 {len(pages)} 块、{points} 个知识点、{questions} 道题")
    return errors, info


def _unique_basic(messages, diagnostics):
    """基础检查器只给文本。仅对照同一行已明确识别的三类，保留图片、日志等其他错误。"""
    found = {(d["line"], d["code"]) for d in diagnostics}
    for msg in messages:
        m = re.fullmatch(r"第 (\d+) 行：(.*)", msg)
        if m:
            line, detail = int(m[1]), m[2]
            if ((line, "DUPLICATE") in found and re.fullmatch(r"编号 \S+ 重复", detail)
                    or (line, "FENCE") in found and detail.startswith("代码块的 ")
                    or (line, "TABLE_MATH") in found and detail.startswith("表格里的公式含有 |")):
                continue
        yield msg


def check_round_sheet(text, basic=(), *, only_v2=False):
    parts = core.split(text)
    result = structure.parse(text, parts)
    if only_v2 and result["schema"] != "v2":
        return list(basic), []
    if result["schema"] == "v1":
        errors, info = _v1(text, parts)
        return list(basic) + errors, info
    errors, info = list(_unique_basic(basic, result["diagnostics"])), []
    if result["schema"] == "v2":
        singles = sum(q["kind"] == "single" for q in result["questions"])
        info.append(f"识别到 {len(result['blocks'])} 块、{len(result['points'])} 个知识点、"
                    f"{singles} 道单点题、{len(result['questions']) - singles} 道综合题、"
                    f"{len(result['methods'])} 个方法、{len(result['appendices'])} 个附录")
    elif result["valid"]:
        errors.append("文件头需要单独一行 format: cheatsheet-v1 或 format: cheatsheet-v2")
    for d in result["diagnostics"]:
        dest = info if d["severity"] == "info" else errors
        extra = ""
        if "issue_id" in d:
            a, b = d["range"]
            names = "、".join(d["affected_ids"]) or "整份文稿"
            extra = (f"问题 {d['issue_id']} · {d['code']} · {names} · "
                     f"快照 {result['snapshot']} · [{a},{b}) · ")
        dest.append(f"{extra}第 {d['line']} 行：{d['message']}")
    return errors, info


def check_round_document(d, *, only_v2=False):
    """两套检查读同一份正文。基础检查仍核对原目录的图片和批注记录。"""
    text = d.read()
    snapshot = SimpleNamespace(read=lambda: text, path=d.path, events=d.events)
    return check_round_sheet(text, document.check(snapshot), only_v2=only_v2)


def check_default(d):
    """显式 v2 共用结构检查。其他稿件的普通 check 继续只做基础检查。"""
    return check_round_document(d, only_v2=True)[0]
