"""复审回归。全部在临时材料上进行。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_practice as practice
from mdnote_practice import record
from tests.core_fixture import Base, SHEET
from tests.test_practice import answer
from tests import oldreader
import verify_rollback


class Review(Base):
    def prepare_text(self, text):
        self.p.write_text(text)
        self.d.accept_text(text)

    def test_sibling_does_not_block_initial_baseline(self):
        p = self.dir / "X.md"
        p.write_text(SHEET)
        extra = self.dir / "X 2.md"
        extra.write_text("从未打开")
        d = core.Doc(p)
        self.assertTrue(ops.open_document(d)["problems"])
        self.assertEqual(d.accepted(), SHEET)
        ops.add(d, "user", "item", "L", "新增", "内容")
        self.assertIn("新增", d.read())
        self.assertEqual(extra.read_text(), "从未打开")

    def test_torn_unrelated_line_and_duplicate_completion(self):
        s = ops.suggest(self.d, "codex", "L-03", "结束。", "已好。", "说明")
        self.d.event("add","codex",id="legacy",title="旧",text="已写",unit="L",kind="item")
        for _ in range(2):
            self.d.event("merged","tool",to="legacy",unit="L-01")
        with self.d.log.open("ab") as f:
            f.write(b'{"truncated":')
        before = self.d.log.read_bytes()
        v = ops.view(self.d)
        self.assertGreaterEqual(len(v["problems"]), 2)
        ops.decide(self.d, s["id"], True, seen=v["suggestions"][0]["preview"])
        self.assertTrue(self.d.log.read_bytes().startswith(before+b"\n"))
        self.assertIn("已好。", self.d.read())
        record(self.d,"start",{})
        record(self.d,"attempt",answer("q"))

    def test_duplicate_identity_is_not_a_valid_approval(self):
        s = ops.suggest(self.d, "codex", "L-03", "结束。", "已好。", "说明")
        self.d.append({**s,"new":"另一份"})
        v = ops.view(self.d)
        self.assertTrue(v["problems"])
        for proposal in v["suggestions"]:
            with self.assertRaises(core.NoteError):
                ops.decide(self.d, proposal["id"], True, seen=proposal["preview"])
        self.assertEqual(self.d.read(), SHEET)

    def test_copy_only_lines_are_mirrored_on_write(self):
        c = ops.comment(self.d, "user", "L-01", "副本里的批注")
        copy = self.d.log.with_name(self.d.log.stem+" 2.jsonl")
        self.d.log.rename(copy)
        self.assertEqual(ops.view(self.d)["comments"][0]["id"], c["id"])
        ops.comment(self.d, "user", "L-02", "本机")
        ops.maintain(self.d)
        copy.unlink()
        self.assertIn(dict(kind="lost", n=1), ops.view(self.d)["notes"])
        self.assertEqual(self.d.restore_log(), 1)
        self.assertEqual(len(ops.view(self.d)["comments"]), 2)

    def test_plain_parent_rename_is_one_decision(self):
        before = "# 集合\n## 甲\n一\n## 乙\n二\n## 丙\n三\n"
        self.prepare_text(before)
        after = before.replace("集合", "集合论")
        self.p.write_text(after)
        v = ops.view(self.d)
        self.assertFalse(v["danger"])
        self.assertEqual(len(v["pending"]), 1)
        self.assertFalse(v["external"])
        t = v["pending"][0]
        self.assertEqual((t["old"],t["new"]),("# 集合\n","# 集合论\n"))
        ops.pending(self.d,t["key"],False,request=v)
        self.assertEqual(self.d.read(),before)
        self.p.write_text(after)
        ops.pending(self.d,t["key"],True,request=ops.view(self.d))
        self.assertEqual(self.d.accepted(),after)
        self.assertFalse(ops.view(self.d)["pending"])

    def test_sheet_rename_then_restore_in_order(self):
        text = SHEET.replace("L · Logic","L · 更名")
        self.p.write_text(text)
        v = ops.view(self.d)
        for t in v["pending"]:
            ops.pending(self.d,t["key"],True,request=ops.view(self.d))
        v = ops.view(self.d)
        if v["external"]:
            ops.accept_external(self.d,dict(stamp=v["stamp"],keys=[x["unit"] for x in v["external"]]))
        self.assertEqual(self.d.accepted(),text)
        self.p.write_text("")
        ops.restore_all(self.d,ops.view(self.d))
        self.assertEqual(self.d.read(),text)

    def test_review_current_requires_snapshot_and_is_not_mode(self):
        self.p.write_text("# 截断\n")
        v = ops.view(self.d)
        self.assertTrue(v["danger"])
        ops.set_mode(self.d,True,request=v)
        self.assertEqual(self.d.accepted(),SHEET)
        self.p.write_text("# 只剩第一章\n")
        with self.assertRaises(core.NoteError):
            ops.accept_current(self.d, v["whole"])
        proof = ops.view(self.d)["whole"]
        self.assertEqual((proof["before"],proof["after"]),(SHEET,self.d.read()))
        for k in ("seen_base","seen_diff_hash"):
            with self.assertRaises(core.NoteError):
                ops.accept_current(self.d, {**proof,k:None})
        ops.accept_current(self.d, proof)
        self.assertFalse(ops.view(self.d)["danger"])
        self.assertEqual(self.d.accepted(),self.d.read())

    def test_copy_and_lost_are_independent(self):
        ops.comment(self.d,"user","L-01","失踪甲")
        ops.maintain(self.d)
        self.d.log.write_bytes(b"")
        ops.comment(self.d,"user","L-02","副本乙")
        copy = self.d.log.with_name(self.d.log.stem+" 2.jsonl")
        self.d.log.rename(copy)
        ops.comment(self.d,"user","L-03","本机丙")
        ops.maintain(self.d)
        self.assertIn(dict(kind="lost", n=1), ops.view(self.d)["notes"])
        copy.unlink()
        self.assertEqual(self.d.restore_log(),2)
        self.assertEqual({c["text"] for c in ops.view(self.d)["comments"]},{"失踪甲","副本乙","本机丙"})

    def test_conflicted_mode_cannot_hide_changes(self):
        mode = self.d.event("mode","user",strict=True)
        ops.maintain(self.d)
        self.d.log.with_name(self.d.log.stem+" 2.jsonl").write_text(json.dumps({**mode,"strict":False})+"\n")
        self.p.write_text(SHEET.replace("结束。","外部修改"))
        v = ops.view(self.d)
        self.assertTrue(v["strict"])
        self.assertTrue(v["pending"])
        with self.assertRaises(core.NoteError):
            ops.set_mode(self.d,False,request=v)
        with self.assertRaises(core.NoteError):
            ops.save(self.d,"L-01",self.part("L-01",v)["hash"],"### L-01 甲")
        self.assertEqual(self.d.accepted(),SHEET)

    def test_rollback_twin_names_are_ambiguous(self):
        core.remember(self.d)
        self.p.with_suffix(".markdown").write_text("另一份")
        with self.assertRaisesRegex(ValueError,self.p.name):
            verify_rollback.preflight(Path.cwd())

    def test_move_numbered_child_plus_note(self):
        text = "## L · 甲\n### L-01 一\n内容\n## M · 乙\n"
        self.prepare_text(text)
        after = "## L · 甲\n## M · 乙\n### L-01 一\n内容\n#### 注意\n附加\n"
        self.p.write_text(after)
        v = ops.view(self.d)
        self.assertIn("L-01", v["whole"]["after"])
        self.assertIn("L-01/注意",[e["unit"] for e in v["external"]])
        self.assertEqual(self.d.accepted(),text)
        ops.accept_current(self.d,v["whole"])
        self.assertEqual(self.d.accepted(),after)
        self.assertFalse(ops.view(self.d)["external"])

    def test_no_hidden_approval_for_combined_changes(self):
        after = SHEET.replace("L · Logic","L · 新").replace("结束。","有变化。") + "\n### L-04 新增\n"
        self.p.write_text(after)
        v = ops.view(self.d)
        ops.pending(self.d,"L-03",True,request=v)
        self.assertNotIn("L-04",self.d.accepted())
        self.assertNotIn("L · 新",self.d.accepted())
        self.assertIn("有变化。",self.d.accepted())
        self.assertTrue(ops.view(self.d)["external"])

    def test_end_interrupted_or_old_add_without_writing(self):
        a = ops.add(self.d,"codex","item","L","新增","独立新内容")
        pre = ops.view(self.d)["proposals"][0]["preview"]
        with patch.object(self.d,"write",side_effect=core.NoteError("锁定")), self.assertRaises(core.NoteError):
            ops.decide_add(self.d,dict(to=a["id"],ok=True,**pre))
        ops.set_label(self.d,"L-02","必抄")
        self.d.event("add","codex",kind="item",unit="L",title="公式表",text="同名",
                     at="2099-01-01T10:00:00.110Z")
        v = ops.open_document(self.d)
        self.assertEqual(len(v["proposals"]),2)
        text,acc = self.d.read(),self.d.accepted()
        for item in v["proposals"]:
            proof = item["preview"]
            self.assertTrue(proof.get("blocked"))
            self.assertTrue(proof.get("seen_diff_hash"))
            for ok in (True,1,"true"):
                with self.assertRaises(core.NoteError):
                    ops.decide_add(self.d,dict(to=item["id"],ok=ok,**proof))
            ops.decide_add(self.d,dict(to=item["id"],ok=False,**proof))
        self.assertFalse(ops.view(self.d)["proposals"])
        self.assertEqual((self.d.read(),self.d.accepted()),(text,acc))
        for tag in ("v1.2","v1.3"):
            old = oldreader.old_code(tag)
            if not old:
                self.skipTest("缺少旧版 "+tag)
            oldreader.view(old,core.data_dir(),self.p)
            self.assertEqual(self.d.read(),text)

    def test_unprotected_last_write_survives_another_editor(self):
        ops.set_mode(self.d,False)
        p = self.part("L-03")
        ops.save(self.d,"L-03",p["hash"],p["raw"]+"只在最新一次保存里")
        latest = self.p.read_bytes()
        self.p.write_text(SHEET)
        versions = {p.read_bytes() for p in (self.d.home/"versions").rglob("*.md")}
        self.assertTrue({SHEET.encode(),latest} <= versions)

    def test_eight_approvals_one_insert(self):
        item = ops.add(self.d,"codex","item","L","仅一次","检查写入")
        seen = ops.view(self.d)["proposals"][0]["preview"]
        def commit(_):
            try:
                ops.decide_add(self.d,dict(to=item["id"],ok=True,**seen))
                return 1
            except core.NoteError:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(commit,range(8))),1)
        self.assertEqual(self.d.read().count("检查写入"),1)

    def test_stale_external_and_stale_refusal(self):
        self.p.write_text(SHEET+"\n### L-04 甲\n")
        v = ops.view(self.d)
        self.p.write_text(SHEET+"\n### L-04 乙\n")
        with self.assertRaises(core.NoteError):
            ops.accept_external(self.d,dict(stamp=v["stamp"],keys=["L-04"]))
        self.assertEqual(self.d.accepted(),SHEET)

    def test_rollback_allows_blank_end_but_not_move(self):
        core.remember(self.d)
        self.p.write_text(SHEET+"\n")
        verify_rollback.preflight(Path.cwd())
        self.p.write_text(SHEET.replace("结束。","改动"))
        with self.assertRaises(ValueError):
            verify_rollback.preflight(Path.cwd())
        self.p.write_text("## A\n### A-01 条目\n## B\n")
        self.d.accept_text("## A\n## B\n### A-01 条目\n")
        with self.assertRaises(ValueError):
            verify_rollback.preflight(Path.cwd())

    def test_rollback_identifies_missing_file(self):
        core.remember(self.d)
        self.p.unlink()
        with self.assertRaisesRegex(ValueError,self.p.name):
            verify_rollback.preflight(Path.cwd())


class PracticeContinuity(Base):
    def output(self):
        return ops.view(self.d)["practice"]

    def test_detached_score_correct_and_close(self):
        record(self.d,"start",{})
        first = record(self.d,"attempt",answer("a",unit="L-03"))
        record(self.d,"attempt",answer("b",unit="L-03"))
        ops.delete(self.d,"L-03")
        record(self.d,"attempt",answer("c",unit="L-01"))
        s = self.output()
        self.assertEqual(s["score"],3)
        self.assertEqual(s["detached"][0]["score"],2)
        self.assertEqual(s["size"],2)
        record(self.d,"correct",{**answer("a",unit="L-02"),"replaces":first})
        s = self.output()
        self.assertEqual(s["detached"][0]["score"],1)
        self.assertEqual(s["score"],3)
        record(self.d,"close",s)
        self.assertEqual(s["detached"],self.output()["detached"])
        self.p.write_text(SHEET)
        self.assertEqual(self.output()["score"],3)
        self.assertEqual(self.output()["detached"],s["detached"])
        self.assertEqual(self.output()["units"],s["units"])

    def test_old_number_not_reissued_or_misattributed(self):
        record(self.d,"start",{})
        record(self.d,"attempt",answer("one",unit="L-03"))
        self.p.write_text(SHEET.split("### L-03")[0])
        ops.pending(self.d,"L-03",True)
        ops.add(self.d,"user","item","L","新条目","另一个知识点")
        self.assertIn("L-04",self.d.read())
        self.p.write_text(self.d.read()+"\n### L-03 外部同号\n")
        v = ops.view(self.d)
        ops.accept_external(self.d,dict(stamp=v["stamp"],keys=["L-03"]))
        out = self.output()
        self.assertEqual(out["units"]["L-03"]["score"],0)
        self.assertEqual(out["detached"][0]["score"],1)

    def test_plain_keeps_heading_catalog(self):
        self.p.write_text("# 笔记\n## 一\n## 二\n")
        self.d.accept_text(self.d.read())
        record(self.d,"start",{})
        record(self.d,"attempt",answer("a",unit="笔记/一"))
        self.p.write_text(self.d.read()+"### A-1 示例\n")
        self.assertIn("笔记/一",self.output()["units"])
        self.assertIn("笔记/二",self.output()["units"])
        self.p.write_text(self.d.read().replace("## 一","## 第一"))
        self.d.accept_text(self.d.read())
        record(self.d,"attempt",answer("b",unit="笔记/二"))
        self.assertEqual(self.output()["score"],2)

    def test_unapproved_heading_does_not_replace_catalog(self):
        self.p.write_text("# 旧名\n## 子段\n")
        self.d.accept_text(self.d.read())
        record(self.d,"start",{})
        record(self.d,"attempt",answer("a",unit="旧名/子段"))
        self.p.write_text("# 新名\n## 子段\n")
        self.assertIn("旧名/子段",self.output()["units"])
        self.assertFalse(self.output()["detached"])
        with self.assertRaises(core.NoteError):
            record(self.d,"attempt",answer("b",unit="新名/子段"))

    def test_closed_title_collision_not_in_live_topic(self):
        record(self.d,"start",{})
        record(self.d,"attempt",answer("a"))
        record(self.d,"close",self.output())
        self.p.write_text(SHEET.replace("公式表","同号新条目"))
        ops.pending(self.d,"L-01",True)
        s = self.output()
        self.assertEqual(s["score"],1)
        self.assertEqual(s["topics"][0]["score"],0)
        self.assertIn("L-01",s["archived"])

    def test_same_stem_still_readable(self):
        self.p.with_suffix(".markdown").write_text("另一份")
        v = ops.open_document(self.d)
        self.assertTrue(v["problems"])
        with self.assertRaises(core.NoteError):
            ops.comment(self.d,"user","L-03","不能写")

    def test_malformed_fact_does_not_prevent_reading(self):
        rid = record(self.d,"start",{})
        self.d.event("r2_attempt","codex",round_id=rid,fact={})
        snapshot = ops.view(self.d)
        self.assertTrue(snapshot["parts"])
        self.assertTrue(snapshot["problems"])
        self.assertEqual(self.d.read(),SHEET)
        with self.assertRaises(core.NoteError):
            record(self.d,"close",{"included_ids":[]})

    def test_manual_title_change_and_undo_survive_old_readers(self):
        record(self.d,"start",{})
        record(self.d,"attempt",answer("q",unit="L-01"))
        p = self.part("L-01")
        ops.save(self.d,"L-01",p["hash"],p["raw"].replace("公式表","定义表"))
        renamed = self.d.read()
        out = self.output()
        self.assertIn("定义表",out["units"]["L-01"]["title"])
        self.assertEqual(out["units"]["L-01"]["score"],1)
        self.assertIn('"r2_title"', self.d.log.read_text())
        for tag in ("v1.2","v1.3"):
            old = oldreader.old_code(tag)
            if not old:
                self.skipTest("缺少旧版 "+tag)
            oldreader.view(old,core.data_dir(),self.p)
            self.assertEqual(self.d.read(),renamed)
            self.assertEqual(self.output()["score"],1)
        ops.undo(self.d)
        self.assertEqual(self.d.read(),SHEET)
        self.assertEqual(self.output()["units"]["L-01"]["score"],1)

    def test_malformed_fact_does_not_break_save_or_undo(self):
        rid = record(self.d,"start",{})
        self.d.event("r2_attempt","codex",round_id=rid,fact={})
        p = self.part("L-01")
        ops.save(self.d,"L-01",p["hash"],p["raw"].replace("公式表","定义表"))
        self.assertIn("定义表",self.d.read())
        self.assertIsNotNone(ops.view(self.d)["undo_id"])
        ops.undo(self.d)
        self.assertEqual((self.d.read(),self.d.accepted()),(SHEET,SHEET))

    def test_nested_short_heading_does_not_steal_a_page(self):
        doc = ("## A · 基础\n### A1 · 一\n#### 知识点\n##### A1-01 条目\n###### FIR · 缩写\n"
               "#### 题目\n##### A1-e1 例\n###### 解答\n### A2 · 二\n")
        self.p.write_text(doc)
        self.d.accept_text(doc)
        pages = ops.view(self.d)["pages"]
        self.assertEqual([x["code"] for x in pages],["A1","A2"])
        self.assertIn("A1-01/FIR · 缩写",pages[0]["keys"])
        self.assertIn("A1-e1/解答",pages[0]["keys"])
        record(self.d,"start",{})
        record(self.d,"attempt",answer("q",unit="A1-01"))
        self.assertEqual([t["score"] for t in self.output()["topics"]],[1,0])

    def test_lock_held_from_read_through_append(self):
        record(self.d,"start",{})
        path = self.d.home / "practice.lock"
        probe = """import fcntl,sys
with open(sys.argv[1],"a+b") as f:
    try:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
    sys.exit(1)
"""
        def verify(fn):
            def call(*args,**kw):
                result = subprocess.run([sys.executable,"-c",probe,str(path)],check=False)
                self.assertEqual(result.returncode,0)
                return fn(*args,**kw)
            return call
        with patch.object(practice,"load",verify(practice.load)), patch.object(self.d,"event",verify(self.d.event)):
            record(self.d,"attempt",answer("locked"))
