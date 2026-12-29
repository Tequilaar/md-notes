"""新版维护仅使用临时自编稿。每次通过服务登记的同一个入口，分别核对正文、事件和认可版。"""
import json
import shutil
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_server as server
from tests import oldreader
from tests.test_core_safety import Isolated, part, snapshot
from tests.test_structure_v2 import fixture, parse


FULL = fixture("complete")
Q = "A1-01e1"
OTHER = "A1-01e2"
PATH = "/api/v2/maintain"
IMAGE = "![原图](images/IMG-note.png)"
STEM = "Start at 3 and move two places left. Where do you stop?"
TABLE = "| step | result |\n| --- | --- |\n| first | $3-2=1$ |"
RICH = FULL.replace(STEM, "🛠 " + STEM + "\n\n" + TABLE + "\n\n###### 我的做法\n\n" + IMAGE)
EXTRA = FULL.replace("#### A1-02 往返", "##### A1-m2 再验算\n\n改从终点倒推。\n\n#### A1-02 往返")


def disk(d):
    return snapshot(d), {p.relative_to(d.home): p.read_bytes() for p in d.home.rglob("*") if p.is_file()}


def act(d, b):
    return server.ACTIONS[PATH](d, b)


def request(d, action, uid=Q, **fields):
    p = part(d, uid)
    name = {"merge_questions": "keep", "reuse_methods": "question", "extract_method": "question"}.get(action, "unit")
    return dict(action=action, stamp=ops.view(d)["stamp"], base=p["hash"], operation_id=core.new_id("u"),
                **{name: p["key"]}) | fields


def edit(d, uid="A1-01", phrase="向右为正", new="向右记为正"):
    p = part(d, uid)
    i = p["raw"].index(phrase)
    return request(d, "range_edit", uid, start=i, end=i+len(phrase), expected=phrase, replacement=new)


def extract(d, uid=Q, **kwargs):
    return request(d, "extract_method", uid, title="倒推", body="终点减去位移 $x-d$。", **kwargs)


def replace(d, uid=Q, **kwargs):
    return request(d, "replace_question", uid, title="New walk", stem=STEM,
                   answer="$3-2=1$.", **kwargs)


def merge(d, **kwargs):
    return request(d, "merge_questions", Q, drop=OTHER, drop_base=part(d, OTHER)["hash"],
                   title="Two walks", stem=STEM+"\n\nA move of $-4$ ends at 6. Find the starting position.",
                   answer="$3-2=1$.", **kwargs)


def annotated(d, uid, quote):
    p = part(d, uid)
    i = p["raw"].index(quote)
    c = ops.comment(d, "user", p["key"], IMAGE, i, i+len(quote), p["hash"])
    ops.reply(d, "codex", c["id"], "已核对原图")
    return c["id"]


class Maintain(Isolated):
    def setUp(self):
        super().setUp()
        self.assertTrue(PATH in server.ACTIONS, "尚未接入新版维护入口")

    def denied(self, d, b, status=409):
        before = disk(d)
        with self.assertRaises(core.NoteError) as err:
            act(d, b)
        self.assertEqual(err.exception.status, status, str(err.exception))
        self.assertEqual(disk(d), before)
        return err.exception.extra

    def commit(self, d, b):
        n = len(ops.UNDO.get(d.id, []))
        r = act(d, b)
        self.assertEqual(len(ops.UNDO[d.id]), n+1)
        self.assertTrue(parse(d.read())["valid"])
        self.assertEqual(d.read(), d.accepted())
        saved = disk(d)
        self.assertEqual(act(core.Doc(d.path), dict(reversed(list(b.items())))), r)
        self.assertEqual(disk(d), saved)
        self.denied(d, b | {"base": "different"})
        return r["id"]

    def rollback(self, d, before):
        ops.undo(d)
        self.assertEqual(d.path.read_bytes(), before)
        self.assertEqual(d.read(), d.accepted())

    def test_range_utf8_table_image_reply_and_bytes(self):
        d = self.doc("\ufeff"+RICH.replace("\n", "\r\n"))
        before = d.path.read_bytes()
        annotated(d, Q, "$3-2=1$")
        self.commit(d, edit(d, Q, "Start", "Begin from here"))
        self.assertIn(IMAGE, d.read())
        self.assertIn(TABLE, d.read())
        c = ops.view(d)["comments"][0]
        self.assertEqual(c["replies"][0]["text"], "已核对原图")
        self.assertEqual(c["pos"]["unit"], Q)
        self.assertEqual(part(d, Q)["raw"][c["pos"]["s"]:c["pos"]["e"]], "$3-2=1$")
        self.rollback(d, before)

    def test_stale_range_and_inputs_do_not_write(self):
        d = self.doc()
        b = edit(d)
        for key in ("base", "stamp", "expected", "operation_id"):
            self.denied(d, b | {key: ""})
        self.denied(d, b | {"start": False}, 422)
        self.denied(d, b | {"end": 100000}, 422)
        self.denied(d, edit(d, Q, Q, "A1-01e4"), 422)
        for bad in ("\n\n##### A1-01e4 Added\n\nText", "\n#### A1-04 Test\n\nBody", "[链接](#APP-a9)", "\n```\n"):
            self.denied(d, b | {"replacement": bad}, 422)
        self.commit(d, edit(d, "B1-01", "有", "共有"))
        self.denied(d, b)

    def test_changed_accepted_and_external_new_text_block(self):
        for text in (FULL.replace(STEM, "External"), FULL + "\n### APP-a3 新附录\n\n临时说明。\n",
                     FULL.replace("### A1 · 求终点", "### A1 · 外部改名")):
            d = self.doc()
            d.path.write_text(text)
            self.denied(d, edit(d))
        d = self.doc()
        d.accept_text(FULL.replace("直线", "外来稿"))
        self.denied(d, edit(d))

    def test_stale_during_write(self):
        d = self.doc()
        original = d.write
        def race(build):
            d.path.write_text(FULL + "\n")
            return original(build)
        with patch.object(d, "write", race), self.assertRaises(core.NoteError) as e:
            act(d, edit(d))
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(d.read(), FULL + "\n")
        self.assertEqual(d.accepted(), FULL)
        self.assertFalse(ops.UNDO.get(d.id))

    def test_legacy_and_invalid_stay_read_only(self):
        for name in ("legacy", "plain", "conflicting", "damaged"):
            d = self.doc(fixture(name))
            b = dict(operation_id="x", action="delete_object", unit=Q, base="x", stamp=ops.view(d)["stamp"])
            self.denied(d, b)

    def test_middle_formula_never_reanchors_on_last(self):
        d = self.doc(fixture("repeated"))
        quote = "$g(t)=t+123$"
        annotated(d, "A1-01", quote)
        c = ops.view(d)["comments"][0]
        raw = part(d, "A1-01")["raw"]
        self.commit(d, edit(d, "A1-01", raw[raw.index("> - 乙"):raw.index("> - 丙")], ""))
        after = ops.view(d)["comments"][0]
        self.assertIn(after["pos"]["st"], ("unsure", "deleted"))
        self.assertEqual(after["anchor"], c["anchor"])
        ops.undo(d)
        self.assertEqual(ops.view(d)["comments"][0]["pos"], c["pos"])

    def test_extract_in_four_positions(self):
        for uid in (Q, OTHER, "Q-e1", "Q-e2"):
            with self.subTest(uid=uid):
                d = self.doc()
                before = d.path.read_bytes()
                core.write_json(d.home / "used.json", ["A1-m2","A1-m4"])
                src = parse(d.read())["by_id"][uid]
                new_id = self.commit(d, extract(d, uid))
                self.assertEqual(new_id, "A1-m3")
                book = parse(d.read())["by_id"]
                self.assertEqual(book[new_id]["parent_id"], src["primary_point"])
                self.assertEqual(book[uid]["method_refs"], src["method_refs"]+[new_id])
                for field in ("related_points", "primary_point", "source_meta", "answer_key"):
                    self.assertEqual(book[uid][field], src[field])
                self.rollback(d, before)
                self.assertEqual(self.commit(d, extract(d, uid)), "A1-m5")

    def test_extract_and_simplify_or_cancel(self):
        d = self.doc()
        b = extract(d, "Q-e1", point="B1-01", simplify_answer=True, new_answer="Answer: $6$.")
        self.denied(d, b)
        self.denied(d, b | {"answer_base":"old"})
        self.denied(d, b | {"answer_base":part(d,"answer/Q-e1")["hash"],"point_base":"old"})
        uid = self.commit(d, b | {"answer_base":part(d, "answer/Q-e1")["hash"]})
        self.assertEqual(uid, "B1-m1")
        self.assertIn("Answer: $6$.\n\n- 主知识点：A1-01\n- 关联：B1-01\n- 方法：A1-m1, B1-m1\n- 题源：demo-7@1", d.read())
        self.rollback(d, FULL.encode())

    def test_reuse_reorder_deduplicate_and_clear(self):
        for q in (Q, OTHER, "Q-e1", "Q-e2"):
            d = self.doc(EXTRA)
            for ids, expected in [(["A1-m2", "A1-m1", "A1-m2"], ["A1-m2", "A1-m1"]), ([], [])]:
                self.commit(d, request(d, "reuse_methods", q, method_ids=ids))
                self.assertEqual(parse(d.read())["by_id"][q]["method_refs"], expected)
            self.assertNotIn("- 方法：\n", d.read())
            ops.undo(d)
            self.rollback(d, EXTRA.encode())

    def test_refuse_wrong_types_cycles_and_hidden_headings(self):
        d = self.doc(EXTRA)
        for ids in (["APP-a1"], ["A1-m9"], "A1-m2", [None]):
            self.denied(d, request(d, "reuse_methods", method_ids=ids), 422)
        self.denied(d, extract(d) | {"title":"xx\n##### A1-m5 More"}, 422)
        self.denied(d, extract(d) | {"body":"方法体\n\n##### A1-01e6 Extra\n\ntext"}, 422)
        self.denied(d, extract(d) | {"body":"方法体\n\n- 方法：A1-m3"}, 422)
        self.denied(d, replace(d) | {"stem":STEM+"\n\n###### 我的做法\n\n假内容"}, 422)
        self.denied(d, edit(d,"A1-m1","带符号","带符号") | {"replacement":"[坏](#A1-m9)"}, 422)
        self.denied(d, edit(d,"A1-m1","折返的位置。","折返的位置。\n\n- 方法：A1-m1"),422)
        self.commit(d, edit(d,"A1-m1","折返的位置。","折返的位置。\n\n- 方法：A1-m2"))
        self.denied(d, edit(d,"A1-m2","倒推。","倒推。\n\n- 方法：A1-m1"),422)

    def test_replace_isolated_including_same_quote_and_attempt(self):
        d = self.doc(RICH)
        before = d.path.read_bytes()
        for uid, word in ((Q, "move two places left"), ("answer/"+Q, "$3-2=1$"), ("attempt/"+Q, IMAGE)):
            annotated(d, uid, word)
        ops.comment(d, "user", Q, "保留旧题")
        originals = ops.view(d)["comments"]
        log = d.log.read_bytes()
        self.assertEqual(self.commit(d, replace(d)), "A1-01e3")
        self.assertNotIn("###### 我的做法", d.read())
        self.assertTrue(d.log.read_bytes().startswith(log))
        after = ops.view(core.Doc(d.path))["comments"]
        self.assertEqual(len(after), 4)
        for c in after:
            self.assertIsNone(c["pos"]["unit"])
            self.assertTrue(c["unit"].startswith(Q))
        self.assertEqual(len(after[0]["replies"]), 1)
        self.rollback(d, before)
        self.assertEqual(ops.view(d)["comments"], originals)
        self.assertEqual(self.commit(d, replace(d)), "A1-01e4")

    def test_undo_replacement_never_moves_later_notes_to_old_question(self):
        for text in (FULL, RICH):
            with self.subTest(handwriting=IMAGE in text):
                d = self.doc(text)
                before = d.path.read_bytes()
                annotated(d, Q, "move two places left")
                if IMAGE in text:
                    annotated(d, "attempt/"+Q, IMAGE)
                prior = ops.view(d)["comments"]
                new = self.commit(d, replace(d))
                whole = ops.comment(d, "user", new, "只属于新题")["id"]
                quote = annotated(d, new, "move two places left")
                p = part(d, new)
                i = p["raw"].index("Start")
                mark = ops.comment(d, "user", new, "", i, i+5, mark=True)["id"]
                # 两题解答可以逐字相同，段键依然属于不同的题。
                answer = part(d, "answer/"+new)["key"]
                detail = annotated(d, "answer/"+new, "$3-2=1$")
                log = d.log.read_bytes()
                self.rollback(d, before)
                self.assertTrue(d.log.read_bytes().startswith(log))
                by_id = {c["id"]: c for c in ops.view(core.Doc(d.path))["comments"]}
                self.assertEqual([by_id[c["id"]] for c in prior], prior)
                self.assertTrue(by_id[mark]["mark"])
                self.assertEqual(len(by_id[quote]["replies"]), 1)
                for cid in (whole, quote, mark, detail):
                    with self.subTest(cid=cid):
                        self.assertIsNone(by_id[cid]["pos"]["unit"])
                        self.assertEqual(by_id[cid]["unit"], (answer if cid == detail else new)+"  （已移除）")

    def test_undo_merge_keeps_new_notes_on_surviving_question(self):
        d = self.doc(RICH)
        old = annotated(d, OTHER, "Find the starting position")
        self.commit(d, merge(d))
        keep = ops.comment(d, "user", Q, "在保留题下新增")["id"]
        self.rollback(d, RICH.encode())
        units = {c["id"]:c["pos"]["unit"] for c in ops.view(d)["comments"]}
        self.assertEqual(units, {old:OTHER, keep:Q})

    def test_synthesis_replace_and_retarget(self):
        text = FULL.replace("符号见","[题](#Q-e1)，符号见")
        d = self.doc(text)
        b = replace(d, "Q-e1", related_points=["A1-02"], method_ids=[], source="new@2")
        self.assertEqual(self.denied(d,b)["refs"][0]["id"], "A1-01")
        self.assertEqual(self.commit(d, b | {"ref_mode":"retarget"}), "Q-e3")
        self.assertIn("[题](#Q-e3)", d.read())
        self.assertIn("- 主知识点：A1-01\n- 关联：A1-02\n- 题源：new@2", d.read())
        self.rollback(d, text.encode())

    def test_merge_keeps_own_discards_other_and_undo(self):
        text = RICH.replace("符号见", "[题](#A1-01e2)，符号见")
        d = self.doc(text)
        keep = annotated(d, Q, "move two places left")
        drop = annotated(d, OTHER, "Find the starting position")
        prior = ops.view(d)["comments"]
        b = merge(d)
        self.denied(d,b)
        self.denied(d,b | {"drop_base":"wrong", "ref_mode":"retarget"})
        self.assertEqual(self.commit(d,b | {"ref_mode":"retarget"}), Q)
        self.assertIn("[题](#A1-01e1)", d.read())
        self.assertIn(IMAGE,d.read())
        com = {c["id"]:c for c in ops.view(d)["comments"]}
        self.assertEqual(com[keep]["pos"]["unit"],Q)
        self.assertIsNone(com[drop]["pos"]["unit"])
        self.rollback(d,text.encode())
        self.assertEqual(ops.view(d)["comments"],prior)

    def test_merge_kinds_and_synthesis(self):
        d = self.doc()
        for target in ("A1-02e1", Q, "Q-e2"):
            self.denied(d,merge(d) | {"drop":target,"drop_base":part(d,target)["hash"]},422)
        self.commit(d, request(d, "merge_questions","Q-e1",drop="Q-e2",drop_base=part(d,"Q-e2")["hash"],
                               title="Together", stem=STEM, answer=""))
        self.assertNotIn("### Q-e2",d.read())
        self.assertIn("### Q-e1 Together",d.read())
        self.rollback(d,FULL.encode())

    def test_ref_counts_retarget_and_undo(self):
        text = EXTRA.replace("符号见", "[题解](#A1-m1) `[示范](#A1-m1)` [编号](#A1%2Dm1) 符号见")
        d = self.doc(text)
        b = request(d, "delete_object","A1-m1")
        refs = self.denied(d,b)["refs"]
        self.assertEqual(len(refs),6)
        self.assertTrue(all(set(r)>={"id","kind","title"} for r in refs))
        self.denied(d,b | {"ref_mode":"unlink"})
        self.commit(d,b | {"ref_mode":"retarget","retarget_id":"A1-m2"})
        self.assertIn("[题解](#A1-m2) `[示范](#A1-m1)` [编号](#A1-m2)", d.read())
        self.assertEqual(len(parse(d.read())["ref_by"]["A1-m2"]),6)
        self.rollback(d,text.encode())

    def test_unlink_and_reserve_removed_method(self):
        d = self.doc()
        self.commit(d, request(d, "delete_object","A1-m1",ref_mode="unlink"))
        self.assertNotIn("- 方法：", d.read())
        self.assertEqual(self.commit(d,extract(d)),"A1-m2")
        ops.undo(d)
        self.rollback(d,FULL.encode())

    def test_delete_blocked_and_invalid_retarget(self):
        d = self.doc()
        for uid in ("A1-01","B1-01","APP-a1"):
            for mode in ("block","unlink","retarget"):
                info = self.denied(d,request(d,"delete_object",uid,ref_mode=mode,retarget_id="A1-m1"))
                self.assertTrue(info["refs"])
        for target in ("A1-m1", "A1-m9","A1-01"):
            self.denied(d, request(d,"delete_object","A1-m1",ref_mode="retarget",retarget_id=target),422)
        self.commit(d,request(d,"delete_object","APP-a2"))
        self.rollback(d,FULL.encode())

    def test_method_retarget_dedup_and_loop(self):
        text = EXTRA.replace("倒推。", "倒推。\n\n- 方法：A1-m1")
        d = self.doc(text)
        self.denied(d, request(d,"delete_object","A1-m1",ref_mode="retarget",retarget_id="A1-m2"),422)
        d = self.doc(EXTRA.replace("方法：A1-m1","方法：A1-m2, A1-m1"))
        self.commit(d,request(d,"delete_object","A1-m1",ref_mode="retarget",retarget_id="A1-m2"))
        self.assertEqual(parse(d.read())["by_id"][Q]["method_refs"],["A1-m2"])

    def test_idempotent_concurrent_request_then_old_after_undo(self):
        d = self.doc()
        b = extract(d)
        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(lambda _:act(d, b),range(4)))
        self.assertEqual(len(ops.UNDO[d.id]),1)
        self.assertEqual([x["id"] for x in result],["A1-m2"]*4)
        self.rollback(d,FULL.encode())
        before = disk(d)
        self.assertEqual(act(d, b), result[0])
        self.assertEqual(before,disk(d))

    def test_concurrent_different_requests_one_winner(self):
        d = self.doc()
        def once(b):
            try:
                act(d,b)
                return 200
            except core.NoteError as e:
                return e.status
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(once,[extract(d),edit(d)]))
        self.assertEqual(sorted(results),[200,409])
        self.assertEqual(len(ops.UNDO[d.id]),1)

    def test_unreadable_history_blocks_number_allocation(self):
        for name in ("ops.json","used.json"):
            d = self.doc()
            (d.home/name).write_text("{")
            self.denied(d, extract(d))

    def test_only_latest_hundred_receipts(self):
        d = self.doc(fixture("repeated"))
        for i in range(101):
            act(d, edit(d,"A1-01","甲组", "甲组"+str(i)))
        rows = json.loads((d.home/"ops.json").read_text())
        self.assertEqual(len(rows),100)
        self.assertNotIn("甲组", str(rows))

    def test_old_readers_after_write_and_undo(self):
        d = self.doc()
        annotated(d,Q,"move two places left")
        self.commit(d,replace(d))
        for phase in ("write","undo"):
            if phase=="undo":
                ops.undo(d)
            for tag in ("v1.2","v1.3","v1.4"):
                with self.subTest(tag=tag,phase=phase):
                    code = oldreader.old_code(tag)
                    self.assertIsNotNone(code)
                    home = self.root/tag/phase
                    home.mkdir(parents=True)
                    md, log = [Path(shutil.copy2(f,home)) for f in (d.path,d.log)]
                    for command in ("check","show","todo"):
                        rc, text = oldreader.run(code,home/"data",command,str(md),MDNOTE_PORT="49386")
                        self.assertEqual(rc,0,(tag,command,text))
                        self.assertEqual(md.read_bytes(),d.path.read_bytes())
                        self.assertEqual(log.read_bytes(),d.log.read_bytes())


    def test_hard_link_and_relation_share_one_answer(self):
        text = EXTRA.replace("$3-2=1$.", "$3-2=1$. [原方法](#A1-m1)")
        d = self.doc(text)
        self.commit(d, request(d, "delete_object", "A1-m1", ref_mode="retarget", retarget_id="A1-m2"))
        self.assertIn("[原方法](#A1-m2)\n\n- 方法：A1-m2", d.read())
        self.rollback(d, text.encode())

    def test_no_future_timestamp_swallows_retirement(self):
        d = self.doc()
        c = ops.comment(d, "user", Q, "这条留在旧题")
        d.event("anchor", "tool", to=c["id"], unit=Q, anchor=None, at="2999-01-01T00:00:00.000Z")
        self.denied(d, replace(d))

    def test_moved_anchor_detaches_by_displayed_unit(self):
        d = self.doc()
        annotated(d, Q, "move two places left")
        c = ops.view(d)["comments"][0]
        d.event("anchor", "tool", to=c["id"], unit="旧路径", anchor=c["anchor"])
        self.assertEqual(ops.view(d)["comments"][0]["pos"]["unit"], Q)
        self.commit(d, replace(d))
        self.assertIsNone(ops.view(d)["comments"][0]["pos"]["unit"])
        self.rollback(d,FULL.encode())
        self.assertEqual(ops.view(d)["comments"][0]["pos"]["unit"],Q)

    def test_moved_quote_from_surviving_key_never_jumps_to_replacement(self):
        # 旧段仍在，但长句已完整搬到待换题，place 按全文唯一上下文找回了它。
        stem = "Stand at the blue starting line. Walk past the entrance. " + STEM
        d = self.doc(FULL.replace(STEM, stem))
        cid = annotated(d, Q, "move two places left")
        c = ops.view(d)["comments"][0]
        d.event("anchor", "tool", to=cid, unit=OTHER, anchor=c["anchor"])
        before = ops.view(d)["comments"][0]
        self.assertEqual((before["unit"], before["pos"]["unit"]), (OTHER, Q))
        original = d.path.read_bytes()
        self.commit(d, replace(d) | {"stem": stem})
        after = ops.view(d)["comments"][0]
        self.assertIsNone(after["pos"]["unit"])
        self.assertEqual(after["was"], before["anchor"]["quote"])
        self.assertEqual(after["replies"], before["replies"])
        self.rollback(d, original)
        self.assertEqual(ops.view(d)["comments"][0], before)

    def test_hidden_and_look_remain_with_removed_point(self):
        text = FULL.replace("- 主知识点：A1-02", "- 主知识点：A1-01")
        d = self.doc(text)
        cid = annotated(d,"A1-02","原路返回")
        ops.simple(d,"user","del",cid)
        ops.look(d,"user","A1-02")
        old = ops.load(d)
        self.commit(d,request(d,"delete_object","A1-02"))
        self.assertIn("已移除",ops.load(d)["looks"][0]["unit"])
        self.assertEqual(ops.load(d)["comments"][0]["pos"]["st"],"gone")
        self.rollback(d,text.encode())
        self.assertEqual(ops.load(d)["looks"],old["looks"])
        self.assertEqual(ops.load(d)["comments"],old["comments"])

    def test_only_user_and_no_pending_or_bad_log(self):
        d = self.doc()
        self.denied(d, extract(d) | {"by":"codex"}, 403)
        d.log.write_text("{\n")
        self.denied(d, extract(d))

    def test_deleting_bare_question_and_replaying_receipt(self):
        d = self.doc()
        before = d.path.read_bytes()
        self.commit(d,request(d,"delete_object",OTHER))
        self.assertNotIn(OTHER, d.read())
        self.assertEqual(self.commit(d,replace(d)),"A1-01e3")
        ops.undo(d)
        self.rollback(d,before)
