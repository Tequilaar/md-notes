"""只用自编稿和临时记录。分别核对原文、认可版、批注、镜像和撤销。"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_practice as practice
from tests.test_practice import answer
from tests.test_structure_v2 import fixture, parse

ROOT = Path(core.__file__).resolve().parent
FULL = fixture("complete")
METHOD = "##### A1-m1 统一正方向"
ENTRY = "### APP-a1 方向表"


def part(d, uid):
    text = d.read()
    key = parse(text)["by_id"][uid]["key"]
    return next(p for p in core.split(text) if p["key"] == key)


def approve(d, event):
    sid = event["id"]
    s = next(x for x in ops.view(d)["suggestions"] if x["id"] == sid)
    ops.decide(d, sid, True, seen=s["preview"])


def snapshot(d):
    return tuple(p.read_bytes() if p.exists() else None
                 for p in (d.path, d.acc_path, d.log, d.home / core.MIRROR)), len(ops.UNDO.get(d.id, ()))


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, MDNOTE_DATA=str(self.root / "records"), MDNOTE_PORT="49382")
        env.start()
        self.addCleanup(env.stop)
        self.serial = 0

    def doc(self, text=FULL, begin=True):
        self.serial += 1
        f = self.root / ("case%d.md" % self.serial)
        f.write_bytes(text.encode())
        d = core.Doc(f)
        self.addCleanup(ops.UNDO.pop, d.id, None)
        if begin:
            ops.begin(d)
        return d

    def refuse(self, d, status, names, call, *args):
        before = snapshot(d)
        with self.assertRaises(core.NoteError) as err:
            call(*args)
        self.assertEqual(err.exception.status, status, str(err.exception))
        for name in names:
            self.assertIn(name, str(err.exception))
        self.assertEqual(snapshot(d), before)


class Repeated(Isolated):
    def test_removed_middle_never_follows_the_last_copy(self):
        quote = "$g(t)=t+123$"
        for shift in (0, 4):
            with self.subTest(shift=shift):
                d = self.doc(fixture("repeated"))
                p = part(d, "A1-01")
                raw, key = p["raw"], p["key"]
                a, b = core.find_all(raw, quote)
                cut = raw[:raw.index("> - 乙")] + "多走四格"[:shift] + raw[raw.index("> - 丙"):]
                self.assertEqual(cut.index(quote), a + shift)
                self.assertGreater(b, a)
                c = ops.comment(d, "user", key, "只记乙", a, a + len(quote), p["hash"])
                before = d.log.read_bytes()
                ops.save(d, key, p["hash"], cut)
                current = ops.view(core.Doc(d.path))["comments"][0]
                self.assertIn(current["pos"]["st"], ("deleted", "unsure"), current["pos"])
                self.assertNotIn("s", current["pos"])
                self.assertEqual(current["anchor"], c["anchor"])
                self.assertEqual(d.log.read_bytes(), before)
                ops.undo(d)
                restored = ops.view(core.Doc(d.path))["comments"][0]
                self.assertEqual(restored["pos"], dict(st="ok", unit=key, s=a, e=a+len(quote)))
                self.assertEqual(d.read(), fixture("repeated"))

    def test_unique_long_hit_needs_evidence(self):
        for size in (8, 12, 20):
            q = "$" + "t"*(size-2) + "$"
            a = core.make_anchor("原来在左边【" + q + "】原来在右边", 6, 6+size)
            self.assertEqual(a["quote"], q)
            for n in range(4):
                with self.subTest(size=size, shared=n):
                    text = "另" + (a["pre"][-n:] if n else "") + q + "处"
                    self.assertEqual(core.locate(text, a), ("unsure", -1, -1))
            for lhs, rhs in (("左", "】原来在"), ("在左边【", "右")):
                self.assertEqual(core.locate(lhs+q+rhs, a), ("ok", len(lhs), len(lhs)+size))
            whole = core.make_anchor(q, 0, size)
            self.assertEqual(core.locate("a"+q+"b", whole), ("ok", 1, 1+size))

    def test_unchanged_file_ends_are_not_enough_for_a_repeated_selection(self):
        for last in (False, True):
            with self.subTest(last=last):
                quote = "$g(t)=t+123$"
                lines = ["左侧单独一条【"+quote, "右侧又有一条《"+quote]
                d = self.doc("# 记录\n"+"\n".join(lines)+"\n")
                p = core.split(d.read())[0]
                start = core.find_all(p["raw"], quote)[int(last)]
                ops.comment(d, "user", p["key"], "原处", start, start+len(quote), p["hash"])
                before = d.log.read_bytes()
                ops.save(d, p["key"], p["hash"], "# 记录\n"+lines[0 if last else 1]+"\n")
                self.assertIn(ops.view(d)["comments"][0]["pos"]["st"], ("deleted", "unsure"))
                self.assertEqual(d.log.read_bytes(), before)

    def test_empty_gap_beats_a_long_match_elsewhere(self):
        left, right, q = "中间唯一的左边界", "中间唯一的右边界", "abcdefgh"
        a = core.make_anchor(left+q+right, len(left), len(left+q))
        self.assertEqual(core.locate(left+right+"另有"+q+"。", a), ("deleted", -1, -1))


class Numbers(Isolated):
    def test_save_and_review_keep_every_semantic_number(self):
        for uid, new in (("A", "Z"), ("A1", "A8"), ("A1-01", "A1-08"), ("A1-01e1", "A1-01e9"),
                         ("Q-e1", "Q-e9"), ("A1-m1", "A1-m9"), ("APP-a1", "APP-a9"),
                         ("A1-m1", ""), ("APP-a1", ""), ("Q-e1", "")):
            for via in ("save", "decide"):
                with self.subTest(uid=uid, new=new, via=via):
                    d = self.doc()
                    p = part(d, uid)
                    title = p["raw"].splitlines()[0]
                    target = title.replace(uid, new, 1)
                    if via == "save":
                        self.refuse(d, 422, [uid], ops.save, d, p["key"], p["hash"],
                                    p["raw"].replace(title, target, 1))
                    else:
                        if p["id"]:
                            # 旧入口已拒绝提交短键改号。模拟从另一副本同步来的已有待审记录。
                            with self.assertRaises(core.NoteError):
                                ops.suggest(d, "codex", p["key"], title, target, "改号")
                            e = d.event("suggest", "codex", kind="replace", unit=p["key"],
                                        old=title, new=target, base=p["hash"], why="旧记录")
                        else:
                            e = ops.suggest(d, "codex", p["key"], title, target, "改号")
                        self.refuse(d, 422, [uid], approve, d, e)
                        self.assertEqual(ops.view(d)["suggestions"][0]["state"], "open")

    def test_duplicate_and_displaced_identity(self):
        for uid, title in (("A1-02", "##### A1-m1 另一个方法"), ("APP-a2", "### APP-a1 又一张表"),
                           ("A1-02", "#### A1-01 又一点"), ("A1", "### A1 不能这样写")):
            with self.subTest(uid=uid):
                d = self.doc()
                p = part(d, uid)
                self.refuse(d, 422, ["编号"], ops.save, d, p["key"], p["hash"],
                            p["raw"]+"\n"+title+"\n\n说明。\n")
        d = self.doc()
        p = part(d, "A1-m1")
        self.refuse(d, 422, ["A1-m1"], ops.save, d, p["key"], p["hash"],
                    "##### A1-m9 插在前面\n\n新内容\n\n"+p["raw"])

    def test_lost_heading_and_unrecognized_parent_are_refused(self):
        for uid, replacement in (("A1-m1", "原来是方法"), ("APP-a1", "### 查表"),
                                 ("A1-01", "### A1-01 变层"), ("@appendix", "## 杂项")):
            with self.subTest(uid=uid):
                d = self.doc()
                p = part(d, uid)
                raw = p["raw"].replace(p["raw"].splitlines()[0], replacement, 1)
                self.refuse(d, 422, ["编号"], ops.save, d, p["key"], p["hash"], raw)

    def test_colliding_title_and_accepted_id_change(self):
        for via in ("save", "decide"):
            with self.subTest(via=via):
                d = self.doc()
                p = part(d, "APP-a2")
                if via == "save":
                    self.refuse(d, 422, ["编号"], ops.save, d, p["key"], p["hash"],
                                p["raw"].replace("APP-a2", "APP-a1"))
                else:
                    s = ops.suggest(d, "codex", p["key"], "APP-a2", "APP-a1", "重复")
                    self.refuse(d, 422, ["编号"], approve, d, s)

    def test_plain_and_legacy_keep_their_title_rules(self):
        for head in ("", "---\nformat: cheatsheet-v1\n---\n"):
            d = self.doc(head + "# 文档\n\n" + ENTRY + "\n\n原有的说明。\n")
            p = core.split(d.read())[-1]
            ops.save(d, p["key"], p["hash"], p["raw"].replace("APP-a1", "APP-a9"))
            self.assertIn("APP-a9", d.read())
            ops.undo(d)
            self.assertIn(ENTRY, d.read())

    def test_referrers_outside_deleted_range(self):
        for uid, outside in (("A1-m1", ["A1-01e1", "A1-02e1", "B1-01e1", "Q-e1"]),
                             ("APP-a1", ["A1-01"]), ("A1-01", ["A1-02e1", "B1-01e1", "Q-e1"]),
                             ("A1-02", ["Q-e2"]), ("B1-01", ["Q-e1", "Q-e2"]), ("A", ["B1-01e1"])):
            for via in ("delete", "decide"):
                with self.subTest(uid=uid, via=via):
                    d = self.doc()
                    key = part(d, uid)["key"]
                    if via == "delete":
                        self.refuse(d, 409, outside, ops.delete, d, key, ops.view(d))
                    else:
                        e = ops.suggest_delete(d, "codex", key, "去掉")
                        self.refuse(d, 409, outside, approve, d, e)
                        self.assertEqual(ops.view(d)["suggestions"][0]["state"], "open")

    def test_method_dependency_and_outside_link_from_answer(self):
        start = FULL.replace("#### A1-02 往返", "- 方法：A1-m2\n\n##### A1-m2 先选轴\n\n确定方向。\n\n#### A1-02 往返")
        start = start.replace("$3-2=1$.", "$3-2=1$. [另表](#APP-a2)")
        self.assertTrue(parse(start)["valid"])
        for uid, source in (("A1-m2", "A1-m1"), ("APP-a2", "A1-01e1")):
            with self.subTest(uid=uid):
                d = self.doc(start)
                self.refuse(d, 409, [source], ops.delete, d, part(d, uid)["key"])

    def test_removal_of_internally_linked_tree_or_unused_item_is_reversible(self):
        extra = FULL.replace("#### A1-02 往返", "##### A1-m2 备用\n\n说明。\n\n#### A1-02 往返")
        for text, uid in ((fixture("minimal"), "A1-01"), (extra, "A1-m2"), (FULL, "APP-a2")):
            for via in ("delete", "decide"):
                with self.subTest(uid=uid, via=via):
                    d = self.doc(text)
                    key = part(d, uid)["key"]
                    if via == "delete":
                        ops.delete(d, key)
                    else:
                        approve(d, ops.suggest_delete(d, "codex", key, "删掉"))
                    self.assertNotIn(uid, parse(d.read())["by_id"])
                    self.assertEqual(d.accepted(), d.read())
                    ops.undo(d)
                    self.assertEqual((d.read(), d.accepted()), (text, text))

    def test_guard_rechecks_disk_and_accepted_references(self):
        # 新引用还未认可、旧引用还未批准移除，均不允许在另一段删除目标。
        for uid, before, after in (("APP-a2", "方向表](#APP-a1)", "方向表](#APP-a2)"),
                                   ("APP-a1", "方向表](#APP-a1)", "方向表](#APP-a2)")):
            with self.subTest(uid=uid):
                d = self.doc()
                key = part(d, uid)["key"]
                d.path.write_text(FULL.replace(before, after), encoding="utf-8")
                self.assertTrue(ops.load(d)["pending"])
                self.refuse(d, 409, ["A1-01"], ops.delete, d, key)

    def test_reference_arrives_after_load(self):
        d = self.doc()
        key = part(d, "APP-a2")["key"]
        write = d.write

        def concurrent(build):
            d.path.write_text(FULL.replace("#APP-a1", "#APP-a2"), encoding="utf-8")
            return write(build)

        with patch.object(d, "write", concurrent):
            with self.assertRaises(core.NoteError) as err:
                ops.delete(d, key)
        self.assertEqual(err.exception.status, 409)
        self.assertIn("APP-a2 小灯环", d.read())
        self.assertEqual(d.accepted(), FULL)
        self.assertFalse(d.log.exists())


class Follow(Isolated):
    def test_same_id_comments_suggestions_and_look_replay(self):
        for uid, name, new, quote in (("A1-m1", "统一正方向", "统一方向约定", "各次移动"),
                                      ("APP-a1", "方向表", "符号方向表", "移动量")):
            for via in ("save", "decide"):
                with self.subTest(uid=uid, via=via):
                    d = self.doc()
                    p = part(d, uid)
                    key, raw = p["key"], p["raw"]
                    start = raw.index(quote)
                    whole = ops.comment(d, "user", key, "整段")["id"]
                    partial = ops.comment(d, "user", key, "局部", start, start+len(quote), p["hash"])["id"]
                    other = ops.suggest(d, "codex", key, quote, quote+"说明", "待处理")["id"]
                    # 新查阅只允许知识点。重放旧版日志中已有的段级查阅。
                    with self.assertRaises(core.NoteError):
                        ops.look(d, "user", key)
                    look = d.event("look", "user", unit=key, title=ops.look_title(p))["id"]
                    original = d.log.read_bytes()

                    def check(expected):
                        doc = core.Doc(d.path)
                        current = part(doc, uid)
                        self.assertEqual(current["key"], expected)
                        st = ops.load(doc)
                        self.assertEqual(st["pending"], [])
                        self.assertEqual(doc.read(), doc.accepted())
                        comments = {c["id"]: c["pos"] for c in st["comments"]}
                        self.assertEqual(comments[whole], dict(st="whole", unit=expected))
                        pos = comments[partial]
                        self.assertEqual((pos["unit"], pos["st"]), (expected, "ok"))
                        self.assertEqual(current["raw"][pos["s"]:pos["e"]], quote)
                        suggestion = next(x for x in st["suggestions"] if x["id"] == other)
                        self.assertEqual((suggestion["unit"], suggestion["pos"]["st"]), (expected, "ok"))
                        self.assertEqual([(x["id"], x["unit"], x["title"]) for x in st["looks"]],
                                         [(look, expected, ops.look_title(current))])
                        self.assertTrue(doc.log.read_bytes().startswith(original))
                        self.assertEqual(len(parse(doc.read())["ref_by"][uid]), len(parse(FULL)["ref_by"][uid]))

                    if via == "save":
                        ops.save(d, key, p["hash"], raw.replace(name, new))
                    else:
                        approve(d, ops.suggest(d, "codex", key, name, new, "改名"))
                    check(key.replace(name, new))
                    ops.undo(d)
                    check(key)
                    self.assertEqual(d.read(), FULL)

    def test_point_with_method_moves_as_one_after_explicit_review(self):
        d = self.doc()
        p = part(d, "A1-m1")
        key = p["key"]
        for k in ("A1-01", key):
            ops.comment(d, "user", k, "保留整段")
        a = p["raw"].index("这些位移")
        ops.comment(d, "user", key, "选区", a, a+4, p["hash"])
        ops.look(d, "user", "A1-01")
        practice.record(d, "start", {})
        practice.record(d, "attempt", answer("q1", unit="A1-01"))
        text = FULL[FULL.index("#### A1-01 "):FULL.index("#### A1-02 ")]
        moved = FULL.replace(text, "").replace("## 综合题", text+"## 综合题")
        log = d.log.read_bytes()
        d.path.write_text(moved, encoding="utf-8")
        v = ops.view(d)
        self.assertIsNotNone(v["whole"])
        self.assertEqual(d.accepted(), FULL)
        ops.accept_current(d, v["whole"])
        self.assertEqual(d.accepted(), moved)
        self.assertEqual(part(d, "A1-m1")["key"], key)
        self.assertEqual(parse(moved)["by_id"]["A1-01"]["block_id"], "B1")
        st = ops.load(core.Doc(d.path))
        self.assertEqual([(c["pos"]["unit"], c["pos"]["st"]) for c in st["comments"]],
                         [("A1-01", "whole"), (key, "whole"), (key, "ok")])
        self.assertEqual([x["unit"] for x in st["looks"]], ["A1-01"])
        report = practice.stats(st)
        self.assertEqual((report["size"], report["score"], report["units"]["A1-01"]["score"]), (3, 1, 1))
        self.assertEqual(d.log.read_bytes(), log)

    def test_external_reorder_in_one_region_stays_locked_until_review(self):
        for uid, start, end, dest in (("APP-a1", ENTRY, "### APP-a2", ""),
                                      ("A1-m1", METHOD, "#### A1-02 ", "##### A1-01e1")):
            with self.subTest(uid=uid):
                item = FULL[FULL.index(start):FULL.index(end)]
                rest = FULL.replace(item, "")
                if not dest:
                    rest = rest.rstrip("\n")+"\n\n"
                    new = rest+item.rstrip("\n")+"\n"
                else:
                    new = rest.replace(dest, item+dest)
                d = self.doc()
                before = part(d, uid)["key"]
                d.path.write_text(new, encoding="utf-8")
                v = ops.view(d)
                self.assertIsNotNone(v["whole"])
                self.assertTrue(next(p["locked"] for p in v["parts"] if p["key"] == before))
                self.assertEqual(d.accepted(), FULL)
                ops.accept_current(d, v["whole"])
                self.assertFalse(any(p["locked"] for p in ops.view(d)["parts"]))

    def test_outside_rename_move_duplicate_are_not_accepted(self):
        method = FULL[FULL.index(METHOD):FULL.index("#### A1-02 ")]
        entry = FULL[FULL.index(ENTRY):FULL.index("### APP-a2 ")]
        for uid, disk in (("A1-m1", FULL.replace(METHOD, METHOD+"改名")),
                          ("APP-a1", FULL.replace(ENTRY, ENTRY+"改名")),
                          ("A1-m1", FULL.replace(method, "").replace("## B ·", method+"## B ·")),
                          ("APP-a1", FULL.replace(entry, "").replace("## 附录", "## 附录改名\n\n"+entry.rstrip())),
                          ("A1-m1", FULL.replace(method, method.replace("正方向", "反方向", 1)+method)),
                          ("APP-a1", FULL.replace(entry, entry.replace("方向表", "同编号", 1)+entry))):
            with self.subTest(uid=uid, length=len(disk), duplicate=uid in parse(disk)["duplicates"]):
                d = self.doc()
                key = part(d, uid)["key"]
                ops.comment(d, "user", key, "不挪到上级")
                d.path.write_text(disk, encoding="utf-8")
                before = snapshot(d)
                v = ops.view(d)
                self.assertTrue(v["strict"])
                self.assertTrue(v["pending"] or v["external"])
                self.assertTrue(any(x["locked"] for x in v["parts"]))
                self.assertEqual(v["comments"][0]["unit"], key)
                self.assertIn(v["comments"][0]["pos"]["unit"], (key, None))
                if uid in parse(disk)["duplicates"]:
                    self.assertNotIn(uid, v["structure"]["by_id"])
                self.assertEqual(d.accepted(), FULL)
                self.assertEqual(snapshot(d), before)


def header(fmt, pos, end="---"):
    prefix = "---\nextra: "
    return prefix + "x" * (pos-len(prefix)-1) + "\nformat: " + fmt + "\n" + end + "\n"


class Protection(Isolated):
    def test_positions_all_three_formats(self):
        for fmt in ("cheatsheet-v1", "cheatsheet-v2", "course-notes"):
            for at in (1900, 1990, 2100, 40000):
                with self.subTest(fmt=fmt, at=at):
                    text = header(fmt, at) + "\n# 文档\n"
                    d = self.doc(text, begin=False)
                    self.assertEqual(text.index("format:"), at)
                    before = snapshot(d)
                    self.assertEqual(core.joined(core.split(text)), text)
                    state = (core.is_sheet(text), d.strict([], text), ops.view(d)["strict"])
                    self.assertEqual(snapshot(d), before)
                    self.assertFalse(d.home.exists())
                    self.assertEqual(state, (True, True, True))

    def test_long_header_cli_and_bom_crlf(self):
        for at in (1900, 1990, 2100, 40000):
            with self.subTest(at=at):
                text = header("cheatsheet-v2", at, "...") + fixture("minimal").split("---\n", 2)[2]
                raw = "\ufeff"+text.replace("\n", "\r\n")
                d = self.doc(raw, begin=False)
                before = snapshot(d)
                self.assertEqual(core.joined(core.split(raw)).encode(), raw.encode())
                self.assertEqual(d.read(), text)
                self.assertEqual(core.split(d.read())[0]["key"], core.FRONT)
                proc = subprocess.run([sys.executable, "-B", str(ROOT/"mdnote.py"), "check",
                                       "--round-two", str(d.path)], capture_output=True, text=True, timeout=30)
                self.assertEqual(snapshot(d), before)
                self.assertFalse(d.home.exists())
                self.assertEqual(proc.returncode, 0, proc.stdout+proc.stderr)
                self.assertTrue(core.is_sheet(raw))
                self.assertTrue(ops.view(d)["strict"])
                self.assertTrue(parse(text)["valid"])

    def test_line_200_closes_201_fails_and_unclosed_is_not_protected(self):
        for n in (200, 201, None):
            close = "" if n is None else "---\n"
            head = "---\nformat: cheatsheet-v2\n" + "field: z\n" * ((n or 201)-3) + close
            text = head + "# 文档\n"
            with self.subTest(end=n):
                d = self.doc(text, begin=False)
                self.assertEqual(core.joined(core.split(text)), text)
                if n != 200:
                    self.assertIn("FORMAT", [e["code"] for e in parse(text)["diagnostics"]])
                self.assertEqual((core.is_sheet(text), d.strict([], text)), (n == 200, n == 200))

    def test_bad_header_with_format_itself_beyond_line_200(self):
        text = "---\n" + "extra: 1\n"*200 + "format: cheatsheet-v2\n---\n# 题\n"
        self.assertFalse(core.is_sheet(text))
        self.assertIn("FORMAT", [e["code"] for e in parse(text)["diagnostics"]])

    def test_no_examples_in_body_or_fenced_code(self):
        for before in ("# 标题\n", "~~~\n", "---\ntitle: T\n...\n", "---\ntitle: T\n---\n",
                       "---\n```\n", "---\n...\n# 正文\n", "---\n...\n---\n"):
            with self.subTest(prefix=before):
                text = before + "format: cheatsheet-v2\n---\n"
                d = self.doc(text, begin=False)
                self.assertFalse(core.is_sheet(text))
                self.assertFalse(d.strict([], text))

    def test_saved_choice_and_existing_baseline_outlive_default(self):
        for strict in (True, False):
            for fmt in ("course-notes", "cheatsheet-v1", "cheatsheet-v2"):
                with self.subTest(override=strict, fmt=fmt):
                    text = header(fmt, 5000) + "# 文档\n"
                    d = self.doc(text)
                    d.event("mode", "user", strict=strict)
                    d.event("mode", "tool", strict=not strict)
                    self.assertIs(ops.view(core.Doc(d.path))["strict"], strict)
                    self.assertIs(d.strict(d.events()[0], "# 标题\n"), strict)
        d = self.doc("# 标题\n", begin=False)
        d.accept_text("原文")
        self.assertTrue(d.strict([], ""))
        d.acc_path.unlink()
        self.assertTrue(d.strict([], ""))
        self.assertFalse(d.strict([dict(t="mode", by="user", strict=False)], ""))

    def test_notes_do_not_gain_the_numbered_add_command(self):
        for fmt in ("course-notes", "course-note-v1", "course-notes-v2"):
            with self.subTest(fmt=fmt):
                d = self.doc(header(fmt, 2100) + "# 文档\n## A · 样例\n\n文段\n")
                self.refuse(d, 400, ["cheat sheet"], ops.add, d, "codex", "item", "A", "样例", "内容")

    def test_protection_check_cannot_silently_disappear(self):
        text = header("cheatsheet-v2", 9000)+fixture("minimal").split("---\n", 2)[2]
        with patch.object(core, "is_sheet", return_value=False):
            issues = [e for e in parse(text)["diagnostics"] if e["code"] == "PROTECTION"]
            self.assertEqual([(x["line"], x["severity"]) for x in issues], [(3, "error")])

    def test_invented_documents_read_without_writes(self):
        for f in sorted((ROOT/"tests"/"fixtures"/"round2").glob("*.md")):
            with self.subTest(name=f.name):
                data = f.read_bytes()
                text = data.decode()
                self.assertEqual(core.joined(core.split(text)).encode(), data)
                d = self.doc(text, begin=False)
                before = snapshot(d)
                normal = d.read()
                self.assertEqual(core.joined(core.split(normal)), normal)
                ops.view(d)
                self.assertEqual(snapshot(d), before)
                self.assertFalse(d.home.exists())


class EdgeCases(Isolated):
    def test_title_only_rename_keeps_short_context_body(self):
        for uid, marker in (("APP-a3", "### APP-a3"), ("A1-m2", "##### A1-m2")):
            for by in ("save", "decide"):
                with self.subTest(uid=uid, by=by):
                    quote = "abcdefghijk"
                    base = fixture("minimal") + ("\n## 附录\n" if uid.startswith("APP") else "")
                    d = self.doc(base + "\n" + marker + " H\n" + quote + "\n")
                    p = part(d, uid)
                    start = p["raw"].index(quote)
                    ops.comment(d, "user", p["key"], "原选区", start, start+len(quote), p["hash"])
                    if by == "save":
                        ops.save(d, p["key"], p["hash"], p["raw"].replace(" H", " 另一个名字"))
                    else:
                        approve(d, ops.suggest(d, "codex", p["key"], " H", " 另一个名字", "改名"))
                    for undo in (False, True):
                        if undo:
                            ops.undo(d)
                        current = part(d, uid)
                        pos = ops.view(core.Doc(d.path))["comments"][0]["pos"]
                        self.assertEqual((pos["unit"], pos["st"]), (current["key"], "ok"))
                        self.assertEqual(current["raw"][pos["s"]:pos["e"]], quote)

    def test_replacing_the_only_context_does_not_create_new_proof(self):
        quote = "abcdefghijk"
        d = self.doc("# 记录\n旧一组："+quote+"\n")
        p = core.split(d.read())[0]
        start = p["raw"].index(quote)
        ops.comment(d, "user", p["key"], "不要跳", start, start+len(quote), p["hash"])
        log = d.log.read_bytes()
        ops.save(d, p["key"], p["hash"], "# 记录\n其它材料【"+quote+"\n")
        self.assertEqual(ops.view(d)["comments"][0]["pos"]["st"], "unsure")
        self.assertEqual(d.log.read_bytes(), log)

    def test_empty_edit_of_numbered_object_cannot_bypass_delete(self):
        for uid in ("A1-m1", "APP-a1", "Q-e1"):
            with self.subTest(uid=uid):
                d = self.doc()
                p = part(d, uid)
                self.refuse(d, 422, [uid], ops.save, d, p["key"], p["hash"], "  \n")

    def test_pending_header_cannot_erase_the_original_numbering_rules(self):
        for before, after in (("v1", "v2"), ("v2", "v1")):
            with self.subTest(before=before):
                d = self.doc(FULL.replace("cheatsheet-v2", "cheatsheet-"+before))
                d.path.write_text(FULL.replace("cheatsheet-v2", "cheatsheet-"+after), encoding="utf-8")
                p = next(p for p in ops.view(d)["parts"] if p["raw"].startswith(ENTRY))
                self.refuse(d, 422, ["APP-a1"], ops.save, d, p["key"], p["hash"],
                            p["raw"].replace("APP-a1", "APP-a9"))

    def test_review_can_decline_a_bad_rename_and_keep_valid_siblings(self):
        d = self.doc()
        p = part(d, "A1-m1")
        s = ops.suggest(d, "codex", p["key"], "A1-m1", "A1-m9", "改号")
        preview = ops.view(d)["suggestions"][0]["preview"]
        self.refuse(d, 422, ["A1-m1"], approve, d, s)
        ops.decide(d, s["id"], False, seen=preview)
        self.assertEqual(d.read(), FULL)
        self.assertEqual(ops.view(d)["returned"], 1)

    def test_internal_links_only_do_not_block_otherwise_valid_deletion(self):
        text = fixture("minimal").replace("有向位移\n", "有向位移\n\n[见解法](#A1-m1)\n")
        self.assertTrue(parse(text)["valid"])
        d = self.doc(text)
        ops.delete(d, "A1-01")
        self.assertNotIn("A1-01", d.read())
        ops.undo(d)
        self.assertEqual(d.read(), text)

    def test_no_header_default_does_not_override_real_choices(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                text = header("cheatsheet-v2", 9000)+"# 示例\n"
                d = self.doc(text, begin=False)
                d.event("mode", "user", strict=not enabled)
                d.event("mode", "user", strict=enabled)
                log = d.log.read_bytes()
                self.assertIs(d.strict(d.events()[0], d.read()), enabled)
                self.assertEqual(d.log.read_bytes(), log)
