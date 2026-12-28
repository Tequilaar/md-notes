"""二轮统计只用自编作答与临时文件。"""
import copy
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mdnote_core as core
import mdnote_ops as ops
from mdnote_practice import record, stats
from tests.core_fixture import Base, SHEET
from tests import oldreader


def answer(k, wrong=1, mode="closed_book", unit="L-01"):
    causes = [dict(unit=unit, cause_id=str(i),parts=["a","b","c"]) for i in range(wrong)]
    return dict(attempt_id=k, source={"id":k, "version":"1"}, mode=mode,
                units=[dict(unit=unit,result="wrong" if wrong else "correct",parts=["a"])], causes=causes)


class Practice(Base):
    def setUp(self):
        super().setUp()
        self.assertIsNone(ops.view(self.d)["practice"])
        self.round = record(self.d,"start",{})

    def cli(self, op, *args, data=None):
        cmd = [sys.executable, "-B", str(Path(__file__).resolve().parents[1]/"mdnote.py"), op, *args, str(self.p)]
        r = subprocess.run(cmd,input=json.dumps(data),capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode,0,r.stderr)
        return json.loads(r.stdout)

    def output(self):
        st = ops.load(self.d)
        result = stats(st)
        self.assertEqual(ops.view(self.d)["practice"],result)
        rows = [*result["units"].values(), *result["detached"]]
        self.assertEqual(sum(r["score"] for r in rows),result["score"])
        self.assertEqual(sum(len(x["causes"]) for r in rows for x in r["records"]),result["score"])
        for r in rows:
            self.assertEqual(r["score"],r["closed_book"]["points"]+r["open_sheet"]["points"])
        return result

    def test_equal_rate_opposite_tails(self):
        for i in range(30):
            data = answer("a%02d"%i, i<6)
            second = answer("a%02d"%i,i>=24,unit="L-02")
            data["units"] += second["units"]
            data["causes"] += second["causes"]
            record(self.d,"attempt",data)
        result = self.output()
        a,b = (result["units"][k]["closed_book"] for k in ("L-01","L-02"))
        self.assertEqual((a["percent"],b["percent"],a["wrong"],b["total"]),(20,20,6,30))
        self.assertEqual(a["recent"],["correct"]*5)
        self.assertEqual(b["recent"],["wrong"]*5)
        self.assertEqual(result["score"],12)
        self.assertEqual(result,self.cli("r2-stats","--json"))
        self.assertEqual(self.d.read(),SHEET)
        self.assertEqual(self.v()["comments"],[])

    def test_correction_seal_and_late_record(self):
        for i in "12":
            record(self.d,"attempt",answer(i))
        self.assertEqual(self.output()["units"]["L-01"]["closed_book"]["percent"],100)
        third = self.cli("r2-attempt","--by","codex",data=answer("3",2))["id"]
        before = self.output()
        self.assertEqual((before["score"],before["affected"]),(4,9))
        fixed = {**answer("3",0),"replaces":third}
        after = self.cli("r2-correct","--by","codex",data=fixed)["id"]
        self.assertEqual(record(self.d,"correct",fixed),after)
        c = self.output()
        self.assertEqual((c["units"]["L-01"]["closed_book"]["percent"], c["score"]),(66.7,2))
        with self.assertRaises(core.NoteError):
            record(self.d,"close",before)
        self.cli("r2-close","--confirm",*[x for i in c["included_ids"] for x in ("--include",i)])
        frozen = self.output()
        with self.assertRaises(core.NoteError):
            record(self.d,"attempt",answer("late"))
        old = next(e for e in self.d.events()[0] if e["t"]=="r2_attempt")
        self.d.append({**old,"id":"late","fact":{**old["fact"],"attempt_id":"late"}})
        replay = ops.load(self.d)
        replay["events"].reverse()
        self.assertTrue(stats(replay)["issues"])
        self.assertTrue(frozen["closed"])
        self.assertEqual(stats(replay)["units"],frozen["units"])
        self.assertEqual(self.output()["units"],frozen["units"])
        self.assertEqual(len(frozen["included_ids"]),4)

    def test_renamed_moved_and_ambiguous_units(self):
        fact = answer("rename")
        aid = record(self.d,"attempt",fact)
        p = self.part("L-01")
        ops.save(self.d,"L-01",p["hash"],p["raw"].replace("公式表","定义表"))
        self.assertEqual(self.output()["score"],1)
        self.assertEqual(aid,record(self.d,"attempt",fact))
        self.assertFalse(self.output()["issues"])
        before = self.d.read()
        self.p.write_text(before + "\n### L-08 未认可\n")
        self.assertNotIn("L-08",self.output()["units"])
        with self.assertRaises(core.NoteError):
            record(self.d,"attempt",answer("extra",unit="L-08"))
        self.p.write_text(before + "\n### L-01 另一条\n")
        self.assertTrue(self.output()["issues"])
        self.assertEqual(self.output()["detached"][0]["score"],1)
        self.assertNotIn("L-01",self.output()["units"])
        with self.assertRaises(core.NoteError):
            record(self.d,"close",self.output())

    def test_three_units_and_conditions(self):
        fact = answer("multi",2)
        fact["units"] += [dict(unit="L-02",result="assisted"),dict(unit="L-03",result="correct")]
        record(self.d,"attempt",fact)
        r = self.output()
        self.assertEqual((r["score"], r["affected"], r["size"]), (2,3,3))
        self.assertEqual([x["closed_book"]["percent"] for x in r["units"].values()],[100,None,0])
        self.assertEqual(r["counts"]["closed_book"]["assisted"],1)
        record(self.d,"attempt",answer("independent",0))
        record(self.d,"attempt",answer("allowed",0,"open_sheet"))
        d = self.output()["units"]["L-01"]
        self.assertEqual((d["score"], d["closed_book"]["percent"], d["open_sheet"]["percent"]), (2,50,0))
        record(self.d,"attempt",answer("only",0,"open_sheet","L-02"))
        e = self.output()["units"]["L-02"]
        self.assertEqual((e["score"],e["closed_book"]["percent"],e["open_sheet"]["percent"]),(0,None,0))

    def test_cross_process_duplicate(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            same = list(pool.map(lambda _:self.cli("r2-attempt","--by","codex",data=answer("one")),range(5)))
        self.assertTrue(all(x==same[0] for x in same))
        self.assertEqual(len(self.output()["included_ids"]),1)
        for other in (answer("one",2),{**answer("two"),"source":"one"}):
            with self.assertRaises(core.NoteError) as err:
                record(self.d,"attempt",other)
            self.assertEqual(err.exception.status,409)
        record(self.d,"attempt",other,redo=True)
        self.assertEqual(self.output()["score"],2)

    def test_invalid_or_unverified(self):
        for fact in ({**answer("f"),"causes":[]},answer("f",unit="missing"),
                     {**answer("f"),"mode":"other"},{**answer("f"),"at":"later"},
                     {**answer("f"),"round_id":"old"}):
            with self.assertRaises(core.NoteError):
                record(self.d,"attempt",fact)
        attempt = answer("p",0)
        attempt["units"][0]["result"]="pending"
        record(self.d,"attempt",attempt)
        with self.assertRaises(core.NoteError):
            record(self.d,"close",self.output())
        self.assertEqual(self.output()["score"],0)

    def test_correction_conflict(self):
        target = record(self.d,"attempt",answer("q"))
        change = {**answer("q",0),"replaces":target}
        record(self.d,"correct",change)
        with self.assertRaises(core.NoteError):
            record(self.d,"correct",{**answer("q",3),"replaces":target})
        copy_event = next(e for e in self.d.events()[0] if e["t"]=="r2_correct")
        self.d.append({**copy_event,"id":"branch"})
        self.assertTrue(self.output()["issues"])
        with self.assertRaises(core.NoteError):
            record(self.d,"close",self.output())

    def test_pending_and_source_repair(self):
        record(self.d,"attempt",answer("q"))
        fact = answer("second",0,mode="open_sheet")
        fact["units"][0]["result"] = "pending"
        uid = record(self.d,"attempt",fact)
        with self.assertRaises(core.NoteError):
            record(self.d,"close",self.output())
        fixed = {**answer("second",0,mode="open_sheet"),"source":"q","replaces":uid}
        with self.assertRaises(core.NoteError):
            record(self.d,"correct",fixed)
        cid = self.cli("r2-correct","--by","codex","--redo",data=fixed)["id"]
        self.assertEqual(record(self.d,"correct",fixed),cid)
        result = self.output()
        self.assertEqual(result["units"]["L-01"]["open_sheet"]["total"],1)
        self.assertEqual(result["units"]["L-01"]["open_sheet"]["pending"],0)
        record(self.d,"close",result)
        self.assertTrue(self.output()["closed"])

    def test_corrected_parts_check_same_source(self):
        def sample(key, part, wrong=True):
            fact = answer(key,int(wrong))
            fact["source"] = "共同题目"
            for item in fact["units"] + fact["causes"]:
                item["parts"] = [part]
            return fact
        record(self.d,"attempt",sample("one","a"))
        uid = record(self.d,"attempt",sample("two","b"))
        change = {**sample("two","a"),"replaces":uid}
        with self.assertRaises(core.NoteError):
            record(self.d,"correct",change)
        redone = record(self.d,"correct",change,redo=True)
        record(self.d,"correct",{**sample("two","a",False),"replaces":redone})
        self.assertEqual(self.output()["score"],1)

    def test_invalid_comment_reference(self):
        for ref in ("a/b","c-fake00",42,""):
            with self.subTest(ref=ref):
                event = answer("a")
                event["causes"][0]["comment_id"] = ref
                with self.assertRaises(core.NoteError):
                    record(self.d,"attempt",event)
        self.assertEqual(self.output()["score"],0)

    def test_previous_readers_and_deleted_comment(self):
        cid = ops.comment(self.d,"user","L-01","提醒")["id"]
        fact = answer("one")
        fact["causes"][0]["comment_id"] = cid
        record(self.d,"attempt",fact)
        old = self.output()
        ops.simple(self.d,"user","del",cid)
        initial = self.d.log.read_bytes()
        for tag in ("v1.3","v1.2"):
            code = oldreader.old_code(tag)
            if code is None:
                self.skipTest("缺少旧版 "+tag)
            oldreader.view(code,core.data_dir(),self.p)
            rc,out=oldreader.run(code,core.data_dir(),"check",str(self.p))
            self.assertEqual(rc,0,out)
            self.assertEqual(self.d.log.read_bytes(), initial)
        self.assertEqual(old,self.output())
