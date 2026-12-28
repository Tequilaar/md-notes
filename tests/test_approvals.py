"""新增、旧队列、读取隔离及导出并发。只用自编样例。"""
import json
import os
import unittest
from unittest.mock import patch
from pathlib import Path

import mdnote_core as core
import mdnote_ops as ops
import mdnote_export as ex
from mdnote_core import NoteError
from tests.actions import approve_all
from tests.core_fixture import Base, SHEET
from tests import oldreader


class Adds(Base):
    def test_item_and_example(self):
        ops.add(self.d, "claude", "item", "L", "新条目", "正文 $x$")
        ops.add(self.d, "codex", "item", "L", "又一条", "正文")
        ops.add(self.d, "codex", "example", "L-02", "例二", "题目\n--- 解答 ---\n答案")
        self.assertEqual(self.text(), SHEET)
        self.assertEqual(len(self.v()["proposals"]), 3)
        approve_all(self.d)
        v = self.v()
        keys = [p["key"] for p in v["parts"]]
        self.assertEqual(keys[-5:], ["L-02e2", "L-02e2/解答", "L-03", "L-04", "L-05"])
        self.assertEqual(self.part("L-04", v)["label"], "待定")
        self.assertEqual(v["pending"], [])
        self.assertEqual(len(v["merged"]), 3)
        self.v()
        self.assertEqual(self.text().count("新条目"), 1)

    def test_numbers_never_reused(self):
        ops.add(self.d, "claude", "item", "L", "四", "x")
        approve_all(self.d)
        self.v()
        ops.delete(self.d, "L-04")
        ops.add(self.d, "claude", "item", "L", "五", "y")
        approve_all(self.d)
        self.assertIn("L-05", [p["key"] for p in self.v()["parts"]])

    def test_refusals(self):
        self.raises("模块", ops.add, self.d, "claude", "item", "Z", "x", "y")
        self.raises("级标题", ops.add, self.d, "claude", "item", "L", "x", "## 坏\n")
        self.raises("配对", ops.add, self.d, "claude", "item", "L", "x", "```\n没关")
        self.raises("控制字符", ops.add, self.d, "claude", "item", "L", "x", "$\forall$")



class Explicit(Base):
    def proposal(self):
        ops.add(self.d, "codex", "item", "L", "单独一条", "只出现一次")
        p = ops.view(self.d)["proposals"][0]
        return dict(to=p["id"], ok=True, **p["preview"])

    def test_reads_and_unrelated_actions(self):
        request = self.proposal()
        snapshot = lambda: {p: p.read_bytes() for p in Path(self.t.name).rglob("*") if p.is_file()}
        before = snapshot()
        self.assertIn("只出现一次", request["after"])
        for _ in range(2):
            ops.view(self.d)
            ops.rev(self.d)
            ops.load(self.d)
        self.assertEqual(snapshot(), before)
        x = ops.comment(self.d, "user", "L-01", "未决定")["id"]
        ops.reply(self.d, "claude", x, "回复")
        ops.look(self.d, "user", "L-01")
        ops.maintain(self.d)
        self.assertEqual((self.d.read(), self.d.accepted()), (SHEET, SHEET))
        ops.decide_add(self.d, request)
        self.assertEqual(self.d.read().count("只出现一次"), 1)
        with self.assertRaises(NoteError):
            ops.decide_add(self.d, request)

    def test_reject_blocked_new_proposal(self):
        old = self.proposal()
        changed = SHEET.replace("## L ·", "## Z ·")
        self.p.write_text(changed)
        before = self.d.accepted()
        item = ops.view(self.d)["proposals"][0]
        self.assertIn("blocked", item["preview"])
        reject = dict(to=item["id"], ok=False, **item["preview"])
        for request in [dict(old, ok=False), dict(to=item["id"], ok=False), dict(reject, ok=True)]:
            with self.assertRaises(NoteError):
                ops.decide_add(self.d, request)
        ops.decide_add(self.d, reject)
        self.assertFalse(ops.view(self.d)["proposals"])
        self.assertEqual((self.d.read(), self.d.accepted()), (changed, before))
        with self.assertRaises(NoteError):
            ops.decide_add(self.d, reject)

    def test_reject_unlocatable_suggestion(self):
        s = ops.suggest(self.d, "codex", "L-02", "先翻量词", "先整理", "核对")
        self.p.write_text(SHEET.replace("先翻量词","外部改动"))
        item = ops.view(self.d)["suggestions"][0]
        self.assertTrue(item["preview"]["blocked"])
        with self.assertRaises(NoteError):
            ops.decide(self.d,s["id"],True,seen=item["preview"])
        with self.assertRaises(NoteError):
            ops.decide(self.d,s["id"],False,seen={})
        ops.decide(self.d,s["id"],False,seen=item["preview"])
        self.assertEqual(ops.view(self.d)["suggestions"],[])
        self.assertEqual(self.d.read(),SHEET.replace("先翻量词","外部改动"))

    def test_wrong_stamp_and_undo(self):
        request = self.proposal()
        for field in ("seen_base", "seen_diff_hash"):
            with self.assertRaises(NoteError):
                ops.decide_add(self.d, {**request, field:""})
        self.p.write_text(SHEET + "\n### L-06 新增\n\n外部文字\n")
        with self.assertRaises(NoteError):
            ops.decide_add(self.d, request)
        self.assertEqual(self.d.accepted(), SHEET)
        old = self.d.read()
        # 部分未认可时，不能借用户新增收下别人的改动。
        try:
            ops.add(self.d, "user", "item", "L", "另一条", "本人")
        except NoteError as err:
            self.assertIn("外部改动", str(err))
        else:
            self.assertNotIn("外部文字", self.d.accepted())
            ops.undo(self.d)
        self.assertEqual((self.d.read(), self.d.accepted()), (old, SHEET))

    def test_rename_parent_blocks_child_and_preserves_original(self):
        before = "## 甲\n### 例\n旧\n"
        self.p.write_text(before)
        self.d.accept_text(before)
        self.d.event("mode","user",strict=True)
        changed = before.replace("甲","乙")
        self.p.write_text(changed)
        child = next(p for p in ops.view(self.d)["parts"] if p["key"]=="乙/例")
        with self.assertRaises(NoteError):
            ops.save(self.d,"乙/例",child["hash"],"### 例\n新")
        with self.assertRaises(NoteError):
            ops.delete(self.d,"乙/例")
        self.assertEqual(self.d.read(),changed)
        self.assertEqual(self.d.accepted(),before)

    def test_reordered_parent_of_new_numbered_item(self):
        before = "## L\n## N\n"
        self.p.write_text(before)
        self.d.accept_text(before)
        self.d.event("mode","user",strict=True)
        actual = "## N\n## L\n### L-01 新条目\n"
        self.p.write_text(actual)
        v = ops.view(self.d)
        ops.accept_external(self.d,dict(stamp=v["stamp"],keys=["L-01"]))
        self.assertEqual(self.d.accepted(),"## L\n### L-01 新条目\n## N\n")
        self.assertEqual(self.d.read(),actual)
        self.assertFalse(ops.view(self.d)["external"])

    def test_external_batch_and_changed_section(self):
        self.p.write_text(SHEET.replace("结束。", "已改。") + "\n### L-08 甲\n\n甲\n\n### L-09 乙\n\n乙\n")
        before = self.p.read_bytes()
        v = ops.open_document(self.d)
        self.assertEqual([x["unit"] for x in v["external"]], ["L-08", "L-09"])
        self.assertEqual(self.d.accepted(), SHEET)
        ops.accept_external(self.d, dict(stamp=v["stamp"], keys=["L-08","L-09"]))
        self.assertEqual(before, self.p.read_bytes())
        self.assertNotIn("已改。", self.d.accepted())
        self.assertFalse(ops.view(self.d)["external"])
        self.assertTrue(ops.view(self.d)["pending"])

    def test_missing_and_unreadable_baseline(self):
        self.d.acc_path.unlink()
        self.p.write_text(SHEET + "\n### L-09 外部\n")
        v = ops.open_document(self.d)
        self.assertTrue(any(x["kind"] == "moved" for x in v["notes"]))
        self.assertIsNone(self.d.accepted())
        self.d.acc_path.write_bytes(b"\xff")
        with self.assertRaises(NoteError):
            ops.begin(self.d)
        self.assertEqual(self.d.acc_path.read_bytes(), b"\xff")

    def test_own_add_replayed_after_lost_response(self):
        def commit(title):
            return ops.add(self.d,"user","item","L",title,"内容",operation_id="demo-01")
        first = commit("只加一次")
        self.assertEqual(commit("只加一次")["id"], first["id"])
        with self.assertRaises(NoteError):
            commit("换了标题")
        self.assertEqual(self.d.read().count("只加一次"), 1)

    def test_interrupted_after_save(self):
        request = self.proposal()
        actual = self.d.event
        def fail(t, *args, **kw):
            if t == "merged":
                raise OSError("模拟中断")
            return actual(t,*args,**kw)
        with patch.object(self.d,"event",fail), self.assertRaises(OSError):
            ops.decide_add(self.d,request)
        self.assertIn("blocked",ops.view(self.d)["proposals"][0]["preview"])
        ops.begin(self.d)
        self.assertFalse(ops.view(self.d)["proposals"])
        self.assertEqual(self.d.read().count("只出现一次"), 1)

    def test_interrupted_before_save(self):
        request = self.proposal()
        with patch.object(self.d,"write",side_effect=OSError), self.assertRaises(OSError):
            ops.decide_add(self.d,request)
        self.assertEqual(self.d.read(),SHEET)
        approve_all(self.d)
        self.assertEqual(self.d.read().count("只出现一次"),1)

    def test_snapshot_retries_and_restoration_race(self):
        original = ops._snapshot
        def interleave(doc):
            v = original(doc)
            self.p.write_text(SHEET + "\n### L-09 新增\n")
            return v
        with patch.object(ops, "_snapshot", side_effect=interleave), self.assertRaises(NoteError):
            ops.view(self.d)
        self.p.write_text("")
        viewed = ops.view(self.d)
        self.p.write_text("写到一半")
        with self.assertRaises(NoteError):
            ops.restore_all(self.d,viewed)
        self.assertEqual(self.d.read(), "写到一半")

    def test_legacy_replay_both_versions(self):
        self.d.event("add","claude",at="2099-01-01T10:00:00.110Z",unit="L",title="旧例",text="第一版待批",kind="item")
        self.proposal()
        ops.begin(self.d)
        ops.begin(self.d)
        ev, bad = self.d.events()
        self.assertFalse(bad)
        self.assertEqual(sum(bool(x.get("migrated")) for x in ev),1)
        self.assertEqual(len(ops.view(self.d)["proposals"]),2)
        for tag in ("v1.2","v1.3","v1.3","v1.2"):
            old = oldreader.old_code(tag)
            if not old:
                self.skipTest("缺少旧版 "+tag)
            data = core.data_dir()
            rc, out = oldreader.run(old, data, "--help" if tag == "v1.2" else "--version")
            self.assertEqual(rc,0,out)
            if tag == "v1.3":
                self.assertIn("1.3",out)
            result = oldreader.view(old, data, self.p)
            self.assertEqual(self.d.read(), SHEET)
            self.assertEqual([p["key"] for p in result["parts"]], [p["key"] for p in ops.view(self.d)["parts"]])
        self.assertEqual(len(ops.view(self.d)["proposals"]),2)

    def test_legacy_example_and_mixed_endings(self):
        a = self.d.event("add","claude",kind="example", unit="L-02",title="已存在",text="一题\n--- 解答 ---\n答案")
        self.p.write_text(SHEET + "\n#### L-02e2 已存在\n\n一题\n\n##### 解答\n\n答案\n")
        self.assertIn("blocked",ops.open_document(self.d)["proposals"][0]["preview"])
        done = self.d.event("merged","tool",to=a["id"],unit="L-02e2")
        reject = self.d.event("refused","tool",to=a["id"])
        for x in ([a,done,reject],[reject,done,a],[done,a,reject]):
            self.assertEqual(ops.threads(x,[])["adds"][0]["state"],"merged")
        self.assertFalse(ops.view(self.d)["proposals"])

    def test_twin_file_before_exchange(self):
        self.p.with_suffix(".markdown").write_text("另一份")
        with self.assertRaises(NoteError):
            ops.save(self.d,"L-01",self.part("L-01")["hash"],"### L-01 已改")
        self.assertEqual(self.d.read(),SHEET)
        self.assertFalse(self.d.log.exists())

    def test_invalid_mode_cannot_turn_protection_off(self):
        for val in [None, "false", 0]:
            self.d.event("mode","user",strict=val)
        self.d.event("mode","user")
        st = ops.load(self.d)
        self.assertTrue(st["strict"])
        self.assertEqual(len(st["problems"]),4)

    def test_mirror_loss_and_mode(self):
        ops.set_mode(self.d,False)
        earlier = self.d.log.read_bytes()
        ops.set_mode(self.d,True)
        ops.maintain(self.d)
        self.d.log.write_bytes(earlier)
        v = ops.open_document(self.d)
        self.assertTrue(v["strict"])
        self.assertTrue(any(n["kind"]=="lost" for n in v["notes"]))
        with self.assertRaises(NoteError):
            ops.delete(self.d, "L-01")

    def test_deleted_parent_keeps_images_and_reply(self):
        root = ops.comment(self.d,"user","L-01","原文 ![图](images/a.png)")["id"]
        ops.reply(self.d,"codex",root,"保留")
        ops.simple(self.d,"user","del",root)
        c = ops.view(self.d)["comments"][0]
        self.assertNotIn("原文",c["text"])
        self.assertIn("images/a.png",c["text"])
        self.assertTrue(c["deleted_root"])
        self.assertEqual(c["replies"][0]["text"],"保留")
        ops.unremove(self.d,root)
        self.assertIn("原文",ops.view(self.d)["comments"][0]["text"])

    def test_named_export_replaced_during_render(self):
        output = self.dir / "demo.html"
        output.write_text(ex.GEN+'test">')
        def change(*args):
            later = self.dir / "other.html"
            later.write_bytes(b"later")
            os.replace(later,output)
            return dict(html="<html>demo</html>",notes=[])
        with patch.object(ex,"build",change), self.assertRaises(NoteError):
            ex.export(self.d,{},str(output))
        self.assertEqual(output.read_bytes(),b"later")
