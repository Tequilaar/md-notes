"""只使用自编资料。检验现有命令与教学说明能否配合，不模拟真实用户授权。"""
import base64
import inspect
import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_practice as practice
from tests import test_core_safety as safety
from tests.test_structure_v2 import fixture, parse

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/mdnote-round-two"
PLANNER = ROOT / "skills/mdnote-retest-planner"
FIX = ROOT / "tests/fixtures/m7"


def read(path):
    return path.read_text(encoding="utf-8")


def observe_files(watched):
    """只记录临时样本被尝试打开的文件名，不读取题目内容。子进程用同一观察器。"""
    def observe(event, args):
        if not watched or event != "open" or isinstance(args[0], int):
            return
        name = os.path.basename(os.fsdecode(args[0]))
        if name in watched:
            with open(watched[name], "a", encoding="utf-8") as output:
                output.write(name + "\n")

    sys.addaudithook(observe)


class Workflow(safety.Isolated):
    def cli(self, d, cmd, *args, data="", status=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "mdnote.py"), cmd, str(d.path), *args],
                                input=data, capture_output=True, encoding="utf-8")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, status, output)
        self.assertNotIn("RESERVED_SENTINEL_", output)
        return output

    def test_template(self):
        text = read(SKILL / "assets/example.md")
        d = self.doc(text, begin=False)
        self.assertIn("没有发现格式问题", self.cli(d, "check", "--round-two"))
        self.assertIn("没有发现格式问题", self.cli(d, "check"))
        book = parse(text)
        self.assertEqual(book["schema"], "v2")
        self.assertTrue(book["valid"], book["diagnostics"])
        self.assertTrue(text.startswith("---\nformat: cheatsheet-v2\n---\n\n# "))
        self.assertNotIn("标签：", text)
        self.assertEqual(len(book["blocks"]), 2)
        self.assertGreaterEqual(len(book["points"]), 2)
        singles = [q for q in book["questions"] if q["kind"] == "single"]
        self.assertEqual({bool(q["answer_key"]) for q in singles}, {False, True})
        q = book["by_id"]["Q-e1"]
        self.assertTrue(q["primary_point"] and q["related_points"] and q["source_meta"])
        self.assertTrue(any(set(s["method_refs"]) & set(q["method_refs"]) for s in singles))
        self.assertIn(r"\mid", text[slice(*book["by_id"]["APP-a1"]["range"])])
        self.assertFalse(d.log.exists() or d.acc_path.exists())

    def test_first_draft_contract(self):
        for path in ("SKILL.md", "references/initialize.md", "references/update.md", "references/practice.md"):
            with self.subTest(path=path):
                guide = read(SKILL / path)
                for phrase in ("纯知识骨架", "附录", "独立备查稿", "资料覆盖表", "不预填", "学习结束"):
                    self.assertIn(phrase, guide)
        for path in ("initialize.md", "update.md"):
            guide = read(SKILL / "references" / path)
            for phrase in ("题号", "小问", "版本", "KaTeX", "$...$", "$$...$$", "未闭合", "普通列表", "短段落"):
                self.assertIn(phrase, guide)

    def test_skeleton_scores_without_examples(self):
        text = read(SKILL / "assets/skeleton.md")
        for guide in (SKILL / "SKILL.md", SKILL / "references/initialize.md"):
            self.assertIn("assets/skeleton.md", read(guide))
        self.assertNotRegex(text, r"(?m)^\s*>")
        d = self.doc(text)
        book = parse(text)
        self.assertTrue(book["valid"], book["diagnostics"])
        self.assertFalse(book["questions"] or book["methods"])
        self.assertIn("没有发现格式问题", self.cli(d, "check", "--round-two"))
        self.assertIn("没有发现格式问题", self.cli(d, "check"))
        self.assertIn("A1-01", self.cli(d, "show"))
        self.assertIn("APP-a1", self.cli(d, "show"))
        rid = json.loads(self.cli(d, "r2-start"))["id"]
        self.record(d, "attempt", dict(round_id=rid, attempt_id="trial", source="move-1@2", mode="closed_book",
                                       units=[dict(unit="A1-01", result="wrong", parts=["a"])],
                                       causes=[dict(unit="A1-01", cause_id="sign", parts=["a"])]))
        state = json.loads(self.cli(d, "r2-stats", "--json"))
        self.assertEqual((state["size"], state["score"]), (1, 1))
        self.assertEqual(d.read(), text)

    def test_suggest_cannot_add_question_heading(self):
        text = fixture("minimal").replace("> - ", "- ")
        d = self.doc(text)
        before = safety.snapshot(d)
        # 用完整的普通列表行。摘取引用块里的半句话会让插入内容继续带上引用前缀。
        old, = [line for line in text.splitlines() if "向右为正" in line]
        new = old + "\n\n##### A1-01e2 One step\n\nWhere do you stop?"
        pair = f"<<<<<<< 原文\n{old}\n=======\n{new}\n>>>>>>> 改成\n"
        result = self.cli(d, "suggest", "--by", "codex", "A1-01", "--why", "增加例题", data=pair, status=1)
        self.assertIn("多了或少了标题", result)
        self.assertEqual(safety.snapshot(d), before)

    def test_teaching_contract(self):
        checks = {
            "SKILL.md": ("cheatsheet-v2", "cheatsheet-v1", "references/initialize.md", "references/practice.md",
                         "保留卷", "学习结束", "短问题号", "停点", "Markdown 草稿"),
            "references/initialize.md": ("format: cheatsheet-v2", "#### A1-01", "##### A1-01e1", "##### A1-m1",
                                         "###### 我的做法", "#### 解答", "### Q-e1", "### APP-a1", r"\mid",
                                         "已读", "仅见文件名", "缺失", "保留未看", "明确不在范围", "同源答案",
                                         "未覆盖不等于新增或不会考", "mdnote check --round-two", "mdnote show",
                                         "不覆盖", "尚未开启记分", "第一道", "CSS"),
            "references/practice.md": ("截图", "小问", "不重复估时", "学习结束", "mdnote todo", "mdnote show",
                                       "images/", "closed_book", "open_sheet", "assisted", "pending", "units",
                                       "r2-attempt", "r2-correct", "r2-close", "r2-stats", "replaces", "--redo",
                                       "问题 001", "SNAPSHOT", "[a, b)", "mdnote suggest", "Markdown 草稿", "插入位置"),
            "agents/openai.yaml": ("$mdnote-round-two", "v2", "保留卷", "结束"),
            str(ROOT / "给AI的说明_MD批注.md"): ("cheatsheet-v2", "cheatsheet-v1", "未覆盖", "短问题号",
                                              "SNAPSHOT", "学习结束", "对话", "Markdown 草稿", "插入位置"),
        }
        for file, phrases in checks.items():
            text = read(SKILL / file)
            with self.subTest(file=Path(file).name):
                if file.endswith("MD批注.md"):
                    text = text.split("## 二轮带练\n", 1)[1]
                    self.assertFalse("以下初始化与带练流程沿用" in text)
                self.assertEqual([x for x in phrases if x not in text], [])
        self.assertFalse("format: cheatsheet-v1" in read(SKILL / "references/initialize.md"))

    def test_update_routes(self):
        entry = read(SKILL / "SKILL.md")
        self.assertLessEqual(len(entry.splitlines()), 45)
        routes = entry.split("## 选择当前一步\n")[1].split("\n## ", 1)[0].splitlines()
        for target, words in (
            ("update.md#增量补稿", ("未结课", "新讲义", "新练习")),
            ("update.md#对照旧稿查漏", ("新稿", "旧 MD", "LaTeX")),
            ("practice.md#复测与转交", ("登记", "解除", "复测转交单")),
        ):
            with self.subTest(target=target):
                rows = [r for r in routes if r.startswith("|") and f"](references/{target})" in r]
                self.assertEqual(len(rows), 1)
                self.assertTrue(all(w in rows[0] for w in words), rows)
                path, anchor = target.split("#")
                self.assertRegex(read(SKILL / "references" / path), rf"(?m)^#{{1,2}} {anchor}$")
        interface = read(SKILL / "agents/openai.yaml")
        for word in ("补稿", "查漏", "复测"):
            self.assertIn(word, interface)
        for name in ("README.md", "给AI的说明_MD批注.md"):
            for path in (SKILL / "references/update.md", PLANNER / "SKILL.md"):
                with self.subTest(guide=name, link=path.name):
                    self.assertIn(f"]({path.relative_to(ROOT).as_posix()})", read(ROOT / name))

    def test_update_boundaries(self):
        path = SKILL / "references/update.md"
        self.assertTrue(path.is_file())
        text = read(path)
        self.assertLessEqual(len(text.splitlines()), 100)
        self.assertEqual(re.findall(r"^# (.+)$", text, re.M), ["增量补稿", "对照旧稿查漏"])
        update, compare = text.split("\n# 对照旧稿查漏\n")
        for phrase in ("mdnote check --round-two", "mdnote show", "最大编号", "顺延", "层级", "纯建稿期",
                       "未开启二轮", "无批注", "认可版", "隔离", "mdnote check ", "逐字节", "差异", "确认",
                       "mdnote suggest", "Markdown 草稿", "插入位置", "独立备查稿", "资料覆盖表", "缺失/未发",
                       "保留卷", "同源答案零读取", "mdnote add", "mdnote example", "mdnote label"):
            self.assertIn(phrase, update)
        for phrase in ("cheatsheet-v2", "旧 MD", "LaTeX", "题型", "反例", "术语", "公式", "## 附录",
                       "易错", "旧稿位置", "差异类型", "建议去向", "故意省略", "本人确认"):
            self.assertIn(phrase, compare)
        self.assertEqual(re.findall(r"^(\d+)\. ", compare, re.M), list("12345"))

    def test_incremental_draft_keeps_original_bytes(self):
        text = read(SKILL / "assets/example.md")
        original = self.doc(text, begin=False)
        before = safety.snapshot(original)
        self.cli(original, "check", "--round-two")
        self.assertIn("A1-01", self.cli(original, "show"))
        insert = "#### A1-02 新增条件\n\n只取带圆点的标牌。\n\n"
        pos = text.index("## B ·")
        draft = self.doc(text[:pos] + insert + text[pos:], begin=False)
        self.cli(draft, "check", "--round-two")
        self.cli(draft, "check")
        self.assertEqual([p["key"] for p in core.split(draft.read()) if p["id"] == "A1-02"], ["A1-02"])
        retained = b"".join(p["raw"].encode() for p in core.split(draft.read()) if p["id"] != "A1-02")
        self.assertEqual(retained, original.path.read_bytes())
        self.assertEqual(safety.snapshot(original), before)
        self.assertFalse(draft.log.exists() or draft.acc_path.exists())

    def test_finish_review_and_planner_boundaries(self):
        guide = read(SKILL / "references/practice.md")
        finish = guide.split("## 结束整理\n")[1].split("\n## ", 1)[0]
        for phrase in ("MD 批注 1.5", "局部编辑", "提炼", "复用", "替换", "合并", "隔离", "必抄", "可抄",
                       "不抄", "不代做收录", "建议再练", "建议考虑抄入小抄", "mdnote suggest", "Markdown 草稿"):
            self.assertIn(phrase, finish)
        for file in ("SKILL.md", "agents/openai.yaml"):
            self.assertTrue((PLANNER / file).is_file())
        spec = read(PLANNER / "SKILL.md")
        self.assertLessEqual(len(spec.splitlines()), 80)
        self.assertTrue(spec.startswith("---\nname: mdnote-retest-planner\n"))
        self.assertIn("$mdnote-retest-planner", read(PLANNER / "agents/openai.yaml"))
        for phrase in ("首行", "报错停止", "时间戳", "零新增", "解除后再犯", "先补前置", "先核实",
                       "closed_book", "open_sheet", "same_source", "variant", "scaffolded",
                       "resolved", "retracted", "withdrawn", "Deadliner", "日历", "原转交文件", "私人批注"):
            self.assertIn(phrase, spec)

    def test_planner_fields_match_real_export(self):
        """以实际导出的两份文件核对字段所在层级、状态变化和同题再犯。"""
        d = self.doc(read(SKILL / "assets/example.md"))
        rid = json.loads(self.cli(d, "r2-start"))["id"]
        target = self.root / "复测转交.md"
        marker, fence = "<!-- mdnote:retest-handoff:v1 -->", "```json mdnote-retest-v1"

        def send(cmd, **values):
            payload = json.dumps(dict(round_id=rid, **values))
            return json.loads(self.cli(d, cmd, "--by", "codex", data=payload))["id"]

        def export():
            before = safety.snapshot(d)
            receipt = json.loads(self.cli(d, "retest-export", "-o", str(target), "--json"))
            raw = read(target)
            self.assertEqual(raw, self.cli(d, "retest-export"))
            self.assertEqual(safety.snapshot(d), before)
            self.assertNotIn("demands", receipt)
            self.assertEqual(raw.splitlines()[0], marker)
            self.assertEqual(raw.splitlines().count(fence), 1)
            data = json.loads(raw.split(fence + "\n")[1].split("\n```")[0])
            self.assertEqual(data["schema_version"], 1)
            self.assertEqual(data["round_id"], rid)
            self.assertEqual(data["handoff_fingerprint"], receipt["handoff_fingerprint"])
            return data

        a = dict(unit="A1-01", source=dict(id="tray-1", version="1"), parts=["a"], mode="closed_book")
        send("retest-add", **a, entry_id="one", action="open", trigger="stuck")
        b = dict(unit="B1-01", parts=["b"])
        attempt = dict(attempt_id="two", source=dict(id="tray-3", version="1"), mode="open_sheet")
        bad = send("r2-attempt", **attempt, units=[dict(b, result="wrong")], causes=[dict(b, cause_id="pair")])
        first = export()
        prior = {row["unit"]: row for row in first["demands"]}
        did = prior["A1-01"]["demand_id"]
        send("retest-verify", **a, verify_id="try", demand_id=did, basis="same_source", result="correct")
        send("r2-correct", **attempt, units=[dict(b, result="pending")], replaces=bad, causes=[])
        send("retest-add", **dict(a, mode="open_sheet"), entry_id="again", action="open", trigger="manual",
             needs_prereq=True, retest_method="scaffolded")
        latest = export()
        self.assertEqual(first["doc_ref"], latest["doc_ref"])
        rows = {r["status"]: r for r in latest["demands"]}
        self.assertEqual(len(latest["demands"]), 3)
        self.assertEqual(set(rows), {"resolved", "retracted", "open"})
        self.assertEqual(rows["resolved"]["demand_id"], did)
        self.assertNotEqual(prior["A1-01"]["state_hash"], rows["resolved"]["state_hash"])
        self.assertEqual(rows["retracted"]["demand_id"], prior["B1-01"]["demand_id"])
        active = rows["open"]
        self.assertNotEqual(active["demand_id"], did)
        self.assertEqual(active["recurs_from"], did)
        self.assertIs(active["needs_prereq"], True)
        self.assertEqual((active["required_mode"], active["retest_method"]), ("open_sheet", "scaffolded"))
        goal, = active["uncovered_targets"]
        self.assertEqual(goal, dict(source=a["source"], parts=a["parts"]))
        pending, = latest["pending_unverified"]
        self.assertEqual((pending["unit"], pending["result"]), ("B1-01", "pending"))
        self.assertNotIn("demand_id", pending)

        # 从说明表提取字段，既查必需字段，也查说明中多写、写错层的字段。
        path = PLANNER / "SKILL.md"
        self.assertTrue(path.is_file())
        spec = read(path)
        for token in (marker, fence, *rows):
            self.assertIn(token, spec)
        for label, objects, required in (
            ("文件顶层", (first, latest), "schema_version doc_ref round_id demands pending_unverified"),
            ("每条需求", first["demands"] + latest["demands"],
             "demand_id state_hash status recurs_from needs_prereq required_mode retest_method uncovered_targets"),
            ("未覆盖目标", (goal,), "source parts"),
            ("题源", (goal["source"],), "id version"),
            ("待核实记录", (pending,), "id unit mode source parts"),
        ):
            with self.subTest(level=label):
                lines = [line for line in spec.splitlines() if line.startswith(f"| {label} |")]
                self.assertEqual(len(lines), 1)
                fields = set(re.findall(r"`([^`]+)`", lines[0].split("|")[2]))
                self.assertFalse(set(required.split()) - fields)
                for obj in objects:
                    self.assertFalse(fields - obj.keys())

    def old_command(self, d, cmd, layer):
        label = cmd == "label"
        tail = ["A1-01", "必抄", "--why", "练习"] if label else ["A1", "--title", "补充"]
        if cmd == "add":
            tail += ["--to", "知识点"]
        before = safety.snapshot(d)
        if layer == "cli":
            output = self.cli(d, cmd, "--by", "codex", *tail, data="一段补充", status=1)
        else:
            with self.assertRaises(core.NoteError) as err:
                if label:
                    ops.suggest_label(d, "codex", "A1-01", "必抄", "练习")
                else:
                    ops.add(d, "codex", "item" if cmd == "add" else cmd, "A1", "补充", "一段补充",
                            to="知识点" if cmd == "add" else "")
            self.assertEqual(err.exception.status, 422)
            output = str(err.exception)
        self.assertIn("不用旧式标签" if label else "Markdown 草稿", output)
        self.assertEqual(safety.snapshot(d), before)

    def test_v2_guards(self):
        text = read(FIX / "a/review.md")
        for state in ("v2", "header-removed", "v1-to-v2"):
            for cmd in ("add", "example", "label"):
                for layer in ("cli", "ops"):
                    with self.subTest(state=state, cmd=cmd, layer=layer):
                        d = self.doc(fixture("legacy") if state == "v1-to-v2" else text)
                        ops.comment(d, "user", "A1-01", "保留这条批注")
                        ops.maintain(d)
                        self.assertTrue(d.log.exists() and (d.home / core.MIRROR).exists())
                        if state == "header-removed":
                            d.path.write_text(text[text.index("# "):], encoding="utf-8")
                            self.assertEqual(d.accepted(), text)
                        if state == "v1-to-v2":
                            d.path.write_text(text, encoding="utf-8")
                            self.assertEqual(d.accepted(), fixture("legacy"))
                        self.old_command(d, cmd, layer)

    def test_invalid_drafts(self):
        for code in ("HTML", "TABLE_MATH", "LEGACY_LABEL", "LEVEL", "RELATION", "DUPLICATE"):
            with self.subTest(code=code):
                text = read(FIX / "invalid" / (code.lower().replace("_", "-") + ".md"))
                d = self.doc(text, begin=False)
                output = self.cli(d, "check", "--round-two", status=1)
                self.assertEqual(output, self.cli(d, "check", "--round-two", status=1))
                view = ops.view(d)["structure"]
                errors = [e for e in view["diagnostics"] if e["severity"] == "error"]
                self.assertEqual([e["code"] for e in errors], [code])
                error = errors[0]
                self.assertEqual(error["issue_id"], "001")
                start, end = error["range"]
                self.assertEqual(error["line"], text.count("\n", 0, start) + 1)
                self.assertEqual(text[start:end], text.splitlines()[error["line"] - 1])
                for piece in ("问题 001", code, view["snapshot"], f"[{start},{end})", f"第 {error['line']} 行"):
                    self.assertIn(piece, output)
                self.assertEqual(d.read(), text)

    def test_html_in_questions_only(self):
        text = read(FIX / "a/review.md")
        for prefix in ("<style>p{color:red}</style>", "<div class='hint'>x</div>", "<br/>",
                       "<SPAN style='color:red'>x</SPAN>", "<div\n class='test'>", "<!-- note -->"):
            for uid, start in (("A1-01e1", "Every visitor"), ("Q-e1", "Every red pass must")):
                with self.subTest(prefix=prefix, uid=uid):
                    book = parse(text.replace(start, prefix + " " + start, 1))
                    errors = [e for e in book["diagnostics"] if e["code"] == "HTML"]
                    self.assertEqual([e["affected_ids"] for e in errors], [[uid]])
                    self.assertEqual([q["id"] for q in book["questions"] if not q["mask_candidate"]], [uid])
        for ok in ("$a<b>c$", "`<span>`", "~~~\n<style>\n~~~\n", "x < y and z > 0",
                   "$$\nx<y>z\n$$\n", r"\<span\>"):
            with self.subTest(ok=ok):
                book = parse(text.replace("Every visitor", ok + " Every visitor"))
                self.assertTrue(book["valid"], book["diagnostics"])
        for src in ("蕴含（", "No. A blue", "把待检验"):
            self.assertTrue(parse(text.replace(src, "<b>x</b>" + src))["valid"])
        for old in (fixture("legacy"), fixture("plain")):
            self.assertFalse(parse(old + "\n<style>x</style>\n")["diagnostics"])

    def test_bad_prompt_does_not_remove_method_protection(self):
        text = read(FIX / "a/review.md").replace("Every visitor", "<b>Every</b> visitor")
        # 只留下出问题的这一题引用该方法。
        text = text.replace("- 方法：A1-m1\n- 题源：gate-3", "- 题源：gate-3")
        d = self.doc(text)
        view = ops.view(d)["structure"]
        self.assertFalse(view["by_key"]["A1-01e1"]["mask_candidate"])
        self.assertTrue(view["by_key"]["Q-e1"]["mask_candidate"])
        self.assertEqual([x["from_id"] for x in view["ref_by"]["A1-m1"]], ["A1-01e1"])
        key = view["by_id"]["A1-m1"]
        self.refuse(d, 409, ["A1-01e1"], ops.delete, d, key, ops.view(d))
        event = ops.suggest_delete(d, "codex", key, "核对引用")
        self.refuse(d, 409, ["A1-01e1"], safety.approve, d, event)
        self.assertEqual(ops.view(d)["suggestions"][0]["state"], "open")

    def test_original_formats(self):
        for fmt in ("cheatsheet-v1", "cheatsheet", "course-notes", "plain"):
            with self.subTest(fmt=fmt):
                old = fixture("legacy").replace("cheatsheet-v1", fmt)
                d = self.doc(old[old.index("# "):] if fmt == "plain" else old)
                self.assertEqual(self.cli(d, "check"), "没有发现格式问题\n")
                body = d.path.read_bytes()
                for cmd in ("add", "example"):
                    plain = fmt in ("course-notes", "plain")
                    options = ["--to", "知识点"] if cmd == "add" else []
                    output = self.cli(d, cmd, "--by", "codex", "A1", "--title", "补充",
                                      *options, data="一段补充", status=int(plain))
                    self.assertIn("不能用 add / example" if plain else "已提出新增", output)
                output = self.cli(d, "label", "--by", "codex", "A1-01", "必抄", "--why", "练习")
                self.assertIn("已提出", output)
                self.assertEqual(len(ops.view(d)["suggestions"]), 1)
                self.assertEqual(len(ops.load(d)["adds"]), 2 if fmt.startswith("cheatsheet") else 0)
                exported = self.root / (fmt + ".html")
                self.cli(d, "export", "--output", str(exported))
                self.assertIn("不相交的两组", read(exported))
                self.cli(d, "r2-start")
                # 无版本声明沿用旧展示，但二轮目录一直为空。与改前快照实测对照。
                expected = [] if fmt == "cheatsheet" else ["A1-01"]
                self.assertEqual(list(json.loads(self.cli(d, "r2-stats", "--json"))["units"]), expected)
                self.assertEqual(d.path.read_bytes(), body)

    @contextmanager
    def isolated_course(self, course):
        folder = self.root / course
        folder.mkdir()
        # 种子只用于造卷。先封存卷、同源答案和不可拆的混合册，再打开允许使用的材料。
        tokens = read(FIX / "reserved.txt").splitlines()
        self.assertEqual(len(set(tokens)), 2)
        marker = tokens[ord(course) - ord("a")]
        sealed = {}
        trace = folder / "observed.txt"
        watched = {}
        try:
            for name in ("simulation.md", "solutions.md", "mixed.md"):
                path = folder / name
                path.write_text(marker + "/" + name, encoding="utf-8")
                sealed[path] = path.stat().st_mode & 0o777
                path.chmod(0o000)
                self.assertEqual(path.stat().st_mode & 0o777, 0)
            for name in ["review.md", "outside.md", "scope.md", *(f.name for f in sealed)]:
                watched[name] = str(trace)
            # 真实 CLI 的启动钩子仅存在于本次临时目录。正对照分别核对主、子进程。
            hook = "import os, sys\n" + inspect.getsource(observe_files) + f"\nobserve_files({watched!r})\n"
            (folder / "sitecustomize.py").write_text(hook, encoding="utf-8")
            observe_files(watched)
            with patch.dict(os.environ, PYTHONPATH=str(folder)):
                scope = read(FIX / course / "scope.md")
                self.assertIn("scope.md", read(trace))
                for file in ("review.md", "outside.md"):
                    with (folder / file).open("xb") as out:
                        out.write((FIX / course / file).read_bytes())
                d, memo = core.Doc(folder / "review.md"), core.Doc(folder / "outside.md")
                trace.write_bytes(b"")
                self.cli(d, "check", "--round-two")
                self.assertIn("review.md", read(trace))
                yield scope, d, memo
                # 只读本课交付稿和隔离记录，不能为检查哨兵而翻开另一门课已归还的试卷。
                for path in (d.path, memo.path, *Path(os.environ["MDNOTE_DATA"]).rglob("*")):
                    if path.is_file():
                        data = path.read_bytes()
                        for token in tokens:
                            self.assertFalse(token.encode() in data, path.name)
                self.assertFalse({p.name for p in sealed}.intersection(read(trace).splitlines()))
        finally:
            watched.clear()
            for path, mode in sealed.items():
                path.chmod(mode)
                self.assertEqual(path.stat().st_mode & 0o777, mode)

    def test_two_courses(self):
        for course, points, methods, tables, gap, term, stem, solution in (
                ("a", ["A1-01", "B1-01"], 1, 0, "空集", "implication", "Must the pass", "A blue pass"),
                ("b", ["A1-01", "A1-02", "B1-01"], 0, 1, "有放回抽样", "Gegenereignis",
                 "Wie groß ist", "Der Rotanteil beträgt")):
            with self.subTest(course=course), self.isolated_course(course) as (scope, d, memo):
                before = safety.snapshot(d)
                text = d.read()
                summary = self.cli(d, "check", "--round-two")
                self.assertIn(f"2 块、{len(points)} 个知识点、3 道单点题、1 道综合题、"
                              f"{methods} 个方法、{tables} 个附录", summary)
                self.assertIn("没有发现格式问题", self.cli(d, "check"))
                outline = self.cli(d, "show")
                self.assertIn("Q-e1", outline)
                self.assertIn("A1-01e2", outline)
                self.assertIn(stem, scope)
                self.assertIn(term, text)
                self.assertIn(stem, self.cli(d, "show", "A1-01e1"))
                self.assertIn(solution, self.cli(d, "show", "A1-01e1/解答"))
                book = parse(text)
                self.assertTrue(book["valid"], book["diagnostics"])
                q = book["by_id"]["Q-e1"]
                self.assertEqual((q["primary_point"], q["related_points"]), ("A1-01", ["B1-01"]))
                self.assertTrue(all(x["mask_candidate"] for x in book["questions"]))
                self.assertIsNone(book["by_id"]["A1-01e2"]["answer_key"])
                self.assertFalse(book["by_id"]["A1-01e2"]["method_refs"])
                if course == "a":
                    self.assertEqual([r["from_id"] for r in book["ref_by"]["A1-m1"]], ["A1-01e1", "Q-e1"])
                else:
                    self.assertIn(r"\mid", text[slice(*book["by_id"]["APP-a1"]["range"])])
                    self.assertIn(r"\mid", text[slice(*book["by_id"]["A1-01"]["range"])])
                view = ops.view(d)
                self.assertIs(view["sheet"], False)
                self.assertIsNone(view["counts"])
                self.assertIsNone(view["practice"])
                self.assertIsNone(json.loads(self.cli(d, "r2-stats", "--json")))
                self.assertEqual([p["code"] for p in view["pages"]], ["A1", "B1"])
                self.assertEqual(list(practice.catalog(ops.load(d))), points)
                self.assertIn("没有发现格式问题", self.cli(memo, "check"))
                self.assertIsNone(ops.view(memo)["structure"])
                self.assertIn("未覆盖不等于新增或不会考", memo.read())
                self.assertIn(gap, scope)
                self.assertIn(gap, memo.read())
                self.assertNotIn(gap, text)
                self.assertEqual(safety.snapshot(d), before)
                self.assertFalse(d.log.exists() or d.acc_path.exists() or memo.log.exists())

    def record(self, d, action, body, status=0):
        output = self.cli(d, "r2-" + action, "--by", "codex", data=json.dumps(body), status=status)
        return json.loads(output)["id"] if not status else output

    def test_resume_then_review(self):
        for course, mode in (("a", "closed_book"), ("b", "open_sheet")):
            with self.subTest(course=course), self.isolated_course(course) as (scope, d, memo):
                self.assertIn("第 1、2 小问已", scope)
                self.assertIn("第 3 小问", scope)
                q = parse(d.read())["by_id"]["Q-e1"]
                rid = json.loads(self.cli(d, "r2-start"))["id"]
                # 本人贴图到题的批注。以一张自编小图代替手写原图。
                png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
                                       "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
                image = ops.save_image(d, png)
                self.assertRegex(image, r"^images/.+\.png$")
                cid = ops.comment(d, "user", q["key"], f"请核对条件 ![手写]({image})", ask=True)["id"]
                ops.maintain(d)
                base = (d.path.read_bytes(), d.acc_path.read_bytes())
                item = dict(unit=q["primary_point"], result="pending", parts=["3"])
                payload = dict(round_id=rid, attempt_id=course + "-third", mode=mode,
                               source=q["source_meta"], units=[item], causes=[])
                first = self.record(d, "attempt", payload)
                snap = safety.snapshot(d)
                self.assertEqual(self.record(d, "attempt", payload), first)
                self.assertEqual(safety.snapshot(d), snap)
                stats = json.loads(self.cli(d, "r2-stats", "--json"))
                count = stats["units"]["A1-01"][mode]
                self.assertEqual((count["pending"], count["total"], stats["score"]), (1, 0, 0))
                wrong = dict(payload, replaces=first, units=[dict(item, result="wrong")],
                             causes=[dict(cause_id="one", unit="A1-01", parts=["3"], comment_id=cid)])
                changed = self.record(d, "correct", wrong)
                self.assertEqual(self.record(d, "correct", wrong), changed)
                stats = json.loads(self.cli(d, "r2-stats", "--json"))
                self.assertEqual((stats["score"], stats["affected"]), (1, 1))
                self.assertEqual(stats["units"]["A1-01"][mode]["total"], 1)
                # 口述澄清后排除原错。原先三条事件只保留一条有效事实。
                fixed = dict(payload, replaces=changed, units=[dict(item, result="correct")])
                latest = self.record(d, "correct", fixed)
                stats = json.loads(self.cli(d, "r2-stats", "--json"))
                row = stats["units"]["A1-01"]
                self.assertEqual((stats["score"], row[mode]["pending"], row[mode]["total"]), (0, 0, 1))
                self.assertEqual([(r["id"], r["parts"]) for r in row["records"]], [(latest, ["3"])])
                self.assertFalse(stats["units"]["B1-01"]["records"])
                self.assertEqual(sum(row[m]["total"] for m in practice.MODES), 1)
                self.assertEqual(set(stats["included_ids"]), {first, changed, latest})
                self.assertEqual([e["t"] for e in d.events()[0]],
                                 ["r2_start", "comment", "r2_attempt", "r2_correct", "r2_correct"])
                self.assertEqual((d.path.read_bytes(), d.acc_path.read_bytes()), base)
                self.assertFalse(ops.view(d)["suggestions"])
                self.finish_session(d, course, image, png, cid)
                self.assertEqual((d.path.read_bytes(), d.acc_path.read_bytes()), base)
                self.assertEqual(json.loads(self.cli(d, "r2-stats", "--json")), stats)

    def finish_session(self, d, course, image, png, cid):
        """脚本从此处模拟本人明确说学习结束后才集中整理。"""
        before = safety.snapshot(d)
        todo = self.cli(d, "todo")
        self.assertIn(cid, todo)
        self.assertIn(image, todo)
        self.assertIn("Q-e1", self.cli(d, "show"))
        self.assertIn(image, self.cli(d, "show", "Q-e1"))
        self.assertEqual((d.path.parent / image).read_bytes(), png)
        self.assertEqual(safety.snapshot(d), before)
        old, new = (("灯亮不能反推证件颜色", "灯亮时红证、蓝证都可能出现") if course == "a" else
                    ("条件集合必须非空", "先确认满足条件的球数大于零"))
        self.propose(d, "A1-01", old, new)
        for cmd in ("add", "example", "label"):
            self.old_command(d, cmd, "cli")
        self.assertEqual(len(ops.view(d)["suggestions"]), 1)
        self.assertEqual([e["t"] for e in d.events()[0]][-1], "suggest")
        self.assertFalse(ops.load(d)["adds"])

    def propose(self, d, key, old, new):
        before = d.path.read_bytes(), d.acc_path.read_bytes()
        self.assertIn(old, self.cli(d, "show", key))
        pair = f"<<<<<<< 原文\n{old}\n=======\n{new}\n>>>>>>> 改成\n"
        result = self.cli(d, "suggest", "--by", "codex", key, "--why", "核对原文", data=pair)
        self.assertIn("正文没有动", result)
        self.assertEqual((d.path.read_bytes(), d.acc_path.read_bytes()), before)
        suggestion, = ops.view(d)["suggestions"]
        self.assertIn(suggestion["id"], result)
        return suggestion

    def test_same_snapshot_proposal_and_approval(self):
        original = read(FIX / "b/review.md")
        bad = original.replace("[样盒表](#APP-a1)", "🧰 [样盒表](#APP-a9)")
        d = self.doc(bad)
        state = ops.view(d)["structure"]
        row, = state["diagnostics"]
        output = self.cli(d, "check", "--round-two", status=1)
        self.assertEqual((row["issue_id"], row["code"], row["affected_ids"]), ("001", "DANGLING", ["A1-01"]))
        a, b = row["range"]
        self.assertEqual((state["snapshot"], bad[a:b]), (core.sha(bad), "APP-a9"))
        self.assertIn(f"问题 001 · DANGLING · A1-01 · 快照 {state['snapshot']} · [{a},{b}) · 第 {row['line']} 行", output)
        s = self.propose(d, "A1-01", "#APP-a9", "#APP-a1")
        self.assertEqual(self.cli(d, "check", "--round-two", status=1), output)
        # 只在自编副本模拟本人看过差异后同意，教学端没有代批入口。
        ops.decide(d, s["id"], True, seen=s["preview"])
        self.assertEqual(d.read(), bad.replace("#APP-a9", "#APP-a1"))
        self.assertEqual(d.read(), d.accepted())
        self.assertIn("没有发现格式问题", self.cli(d, "check", "--round-two"))
        self.assertNotEqual(ops.view(d)["structure"]["snapshot"], state["snapshot"])
        self.assertFalse(ops.view(d)["structure"]["diagnostics"])

    def test_external_change_invalidates_short_number(self):
        text = read(FIX / "b/review.md").replace("#APP-a1", "#APP-a9")
        d = self.doc(text)
        original = ops.view(d)["structure"]["snapshot"]
        d.path.write_text(text.replace("#APP-a9", "#APP-a8"), encoding="utf-8")
        before = safety.snapshot(d)
        view = ops.view(d)
        self.assertTrue(view["pending"])
        self.assertNotEqual(view["structure"]["snapshot"], core.sha(d.read()))
        self.assertEqual(original, view["structure"]["snapshot"])
        output = self.cli(d, "check", "--round-two", status=1)
        self.assertIn("问题 001", output)
        self.assertNotIn(original, output)
        self.assertIn(core.sha(d.read()), output)
        d.path.write_text(text.replace("cheatsheet-v2", "cheatsheet-v1"), encoding="utf-8")
        view = ops.view(d)
        self.assertEqual(view["structure"]["diagnostics"][0]["code"], "SNAPSHOT")
        self.assertFalse(view["suggestions"])
        self.assertEqual(safety.snapshot(d)[0][1:], before[0][1:])

    def test_only_points_score_and_closure_needs_explicit_confirmation(self):
        d = self.doc(read(SKILL / "assets/example.md"))
        rid = json.loads(self.cli(d, "r2-start"))["id"]
        before = safety.snapshot(d)
        body = dict(round_id=rid, attempt_id="trial", source="tray-3", mode="open_sheet")
        for invalid in ("A1-m1", "APP-a1", "A1-01e1", "Q-e1"):
            with self.subTest(invalid=invalid):
                result = self.record(d, "attempt", dict(body, units=[dict(unit=invalid, result="wrong")]), 1)
                self.assertIn("知识点不存在", result)
                self.assertEqual(safety.snapshot(d), before)
        body.update(units=[dict(unit="A1-01", result="wrong", parts=["a", "b"]),
                           dict(unit="B1-01", result="assisted", parts=["c"])],
                    causes=[dict(unit="A1-01", cause_id="one", parts=["a", "b"])])
        first = self.record(d, "attempt", body)
        state = json.loads(self.cli(d, "r2-stats", "--json"))
        self.assertEqual((state["size"], state["score"], state["affected"]), (2, 1, 2))
        assisted = state["units"]["B1-01"]["open_sheet"]
        self.assertEqual((assisted["assisted"], assisted["total"]), (1, 0))
        self.assertEqual(state["units"]["A1-01"]["open_sheet"]["percent"], 100)
        self.assertEqual(state["included_ids"], [first])
        self.assertIn("本人", self.cli(d, "r2-close", "--include", first, status=1))
        self.assertFalse(ops.view(d)["practice"]["closed"])
        self.cli(d, "r2-close", "--confirm", "--include", first)
        self.assertTrue(ops.view(d)["practice"]["closed"])
        self.assertEqual(ops.view(d)["practice"]["score"], 1)

    def test_draft_only_at_the_named_position(self):
        text = read(SKILL / "assets/example.md")
        d = self.doc(text)
        before = safety.snapshot(d)
        position = "##### A1-m1 圈定分母"
        self.assertEqual(text.count(position), 1)
        draft = "##### A1-01e3 Two labels\n\nOf two equally likely tags, one is round. What is its probability?\n\n"
        proposed = text.replace(position, draft + position)
        self.assertTrue(parse(proposed)["valid"])
        self.assertEqual(parse(proposed)["by_id"]["A1-01e3"]["parent_id"], "A1-01")
        self.assertNotIn("A1-01e3", ops.view(d)["structure"]["by_id"])
        self.assertEqual(before, safety.snapshot(d))
