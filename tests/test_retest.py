"""只用临时自编稿。分开核对二轮历史、复测状态、命令行转交和旧读者。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_practice as practice
from mdnote_proposals import digest
from tests import oldreader
from tests.test_core_safety import FULL, ROOT, Isolated, snapshot
from tests.test_structure_v2 import fixture

UNIT = "A1-01"
CLOSED, OPEN = practice.MODES
MARK = "<!-- mdnote:retest-handoff:v1 -->"


def src(key="s", version="1"):
    return {"id": key, "version": version}


def request(key="reg", **kw):
    return dict(dict(action="open", entry_id=key, unit=UNIT, source=src(), parts=["1"],
                     mode=CLOSED, trigger="stuck"), **kw)


def check(demand, key="v", result="correct", **kw):
    return dict(dict(verify_id=key, demand_id=demand, unit=UNIT, source=src(), parts=["1"],
                     mode=CLOSED, result=result, basis="same_source"), **kw)


class Session(Isolated):
    def setUp(self):
        super().setUp()
        self.d = self.doc()
        self.rid = practice.record(self.d, "start", {})

    def make_link(self, alias, target):
        try:
            alias.symlink_to(target, target_is_directory=target.is_dir())
        except OSError as err:
            if os.name == "nt" and (isinstance(err, PermissionError) or getattr(err, "winerror", None) in (5, 1314)):
                self.skipTest("当前 Windows 账户无权创建符号链接")
            raise

    def cli(self, op, *args, data=None, ok=True, doc=None):
        cmd = [sys.executable, "-B", str(ROOT / "mdnote.py"), op, str((doc or self.d).path), *args]
        r = subprocess.run(cmd, input=json.dumps(data), text=True, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0 if ok else 1, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout if ok else r.stderr

    def attempt(self, key="one", outcome="wrong", parts=("1",), mode=CLOSED, source="s",
                unit=UNIT, replaces=None, causes=None, at=None, version="1", redo=False):
        if causes is None:
            causes = [dict(unit=unit, cause_id="sign", parts=list(parts))] if outcome == "wrong" else []
        fact = dict(attempt_id=key, source=src(source, version), mode=mode, at=at, causes=causes,
                    units=[dict(unit=unit, result=outcome, parts=list(parts))])
        if replaces:
            return practice.record(self.d, "correct", dict(fact, replaces=replaces), redo=redo)
        return practice.record(self.d, "attempt", fact, redo=redo)

    def write(self, payload, d=None):
        action = "verify" if "verify_id" in payload else "add"
        return ops.retest.record(d or self.d, action, payload, "codex")

    def denied(self, payload, status=None, d=None):
        d = d or self.d
        before = snapshot(d)
        with self.assertRaises(core.NoteError) as err:
            self.write(payload, d)
        if status:
            self.assertEqual(err.exception.status, status, str(err.exception))
        self.assertEqual(snapshot(d), before)

    def data(self):
        return ops.retest.report(ops.load(self.d))

    def demands(self):
        return sorted(self.data()["demands"], key=lambda d: d["episode"])

    def first(self):
        return self.demands()[0]

    def current(self):
        return self.first()["demand_id"]

    def stats(self):
        return practice.stats(ops.load(self.d))

    def export(self):
        text = self.cli("retest-export")
        self.assertEqual(text.splitlines()[0], MARK)
        self.assertIn("由本人转交规划 AI", text)
        payload = json.loads(text.split("```json mdnote-retest-v1\n")[1].split("\n```")[0])
        return text, payload


class Evidence(Session):
    def test_retraction_not_redo(self):
        e = self.attempt()
        before = self.export()[1]["demands"][0]
        self.assertEqual(before["demand_id"], "dmd-" + digest(self.rid, UNIT, e)[:16])
        self.assertEqual(before["status"], "open")
        correction = self.attempt(outcome="correct", replaces=e)
        after = self.export()[1]["demands"][0]
        self.assertEqual(self.stats()["score"], 0)
        self.assertEqual((after["status"], after["retracted_by"]), ("retracted", correction))
        self.assertIn(e, after["retracted_evidences"])
        self.assertEqual(after["demand_id"], before["demand_id"])
        self.assertNotEqual(before["state_hash"], after["state_hash"])
        self.attempt("again", redo=True)
        old, new = self.demands()
        self.assertIsNone(new["recurs_from"])
        self.assertNotEqual(old["demand_id"], new["demand_id"])

    def test_redo_and_recurrence(self):
        self.attempt()
        again = self.attempt("two", "correct", redo=True)
        one = self.first()
        self.assertEqual((one["status"], one["resolved_by"]), ("resolved", again))
        self.assertEqual(self.stats()["score"], 1)
        self.attempt("three", redo=True)
        old, new = self.demands()
        self.assertEqual(old, one)
        self.assertEqual((new["episode"], new["recurs_from"], new["status"]), (2, one["demand_id"], "open"))
        self.assertEqual(self.stats()["score"], 2)

    def test_logical_cause_and_partial_cover(self):
        e = self.attempt(parts=("a",), causes=[dict(unit=UNIT, cause_id="r", parts=["b", "a"])])
        one = self.first()
        self.assertEqual((one["cause_count"], one["attempt_count"], self.stats()["score"]), (1, 1, 1))
        self.assertEqual(one["targets"][0]["parts"], ["a", "b"])
        e2 = self.attempt("two", source="other")
        merged, = self.demands()
        self.assertEqual((merged["attempt_count"], merged["cause_count"], self.stats()["score"]), (2, 2, 2))
        self.assertEqual(merged["evidence_ids"], [e, e2])
        self.assertNotEqual(one["state_hash"], merged["state_hash"])
        did = merged["demand_id"]
        self.write(check(did, parts=["a"]))
        self.assertEqual(next(x for x in self.first()["targets"] if x["source"] == src())["uncovered_parts"], ["b"])
        self.write(check(did, "v2", parts=["b"]))
        self.assertEqual(self.first()["status"], "open")
        self.assertEqual(self.first()["uncovered_targets"], [dict(source=src("other"), parts=["1"])])
        self.write(check(did, "v3", source=src("other")))
        self.assertEqual(self.first()["status"], "resolved")
        self.assertEqual(self.stats()["score"], 2)

    def test_resume_and_versions(self):
        self.attempt()
        self.attempt("two", "correct", ("2",))
        self.attempt("three", "correct", ("3",))
        report = json.loads(self.cli("retest-list", "--json"))
        self.assertEqual([x["parts"] for x in report["progress"]], [["1"], ["2"], ["3"]])
        self.assertEqual(report["demands"][0]["status"], "open")
        self.write(check(self.current(), source=src(version="2")))
        self.assertEqual(self.first()["status"], "open")
        self.write(check(self.current(), "check1", parts=[]))
        self.assertEqual(self.first()["status"], "open")
        self.write(check(self.current(), "check2"))
        self.assertEqual(self.first()["status"], "resolved")

    def test_assisted_stuck_and_prerequisite(self):
        self.attempt(outcome="assisted", mode=OPEN)
        self.assertEqual(self.stats()["units"][UNIT][OPEN]["total"], 0)
        self.assertEqual(self.first()["required_mode"], OPEN)
        frozen = self.stats()
        self.write(request(needs_prereq=True, retest_method="scaffolded"))
        did = self.current()
        self.assertEqual(self.first()["required_mode"], CLOSED)
        self.write(check(did))
        self.assertEqual(self.first()["status"], "open")
        self.write(dict(action="prereq", entry_id="edit", demand_id=did, needs_prereq=False, retest_method="variant"))
        self.assertEqual(self.first()["retest_method"], "variant")
        self.assertFalse(self.first()["needs_prereq"])
        self.assertEqual(self.first()["status"], "open")
        h = self.first()["state_hash"]
        self.write(check(did, "v2", mode=OPEN))
        self.assertEqual(self.first()["status"], "open")
        self.assertNotEqual(h, self.first()["state_hash"])
        self.write(check(did, "v3", basis="variant", source=src("parallel"), note="同一个方向判断"))
        self.assertEqual(self.first()["status"], "resolved")
        self.assertEqual(self.stats(), frozen)

    def test_prereq_done_and_open_sheet(self):
        self.attempt(mode=OPEN)
        self.write(check(self.current(), mode=OPEN))
        self.assertEqual(self.first()["status"], "resolved")
        self.write(request(trigger="manual", needs_prereq=True))
        self.write(check(self.demands()[1]["demand_id"], "v2", prereq_done=True))
        self.assertEqual(self.demands()[1]["status"], "resolved")

    def test_pending_changes_and_partial_retraction(self):
        a = self.attempt(outcome="pending")
        self.assertEqual(self.demands(), [])
        self.assertEqual(len(self.data()["pending_unverified"]), 1)
        b = self.attempt(replaces=a)
        did = self.current()
        self.assertEqual(self.data()["pending_unverified"], [])
        self.attempt("two", source="second", mode=OPEN)
        c = self.attempt(outcome="pending", replaces=b)
        row = self.first()
        self.assertEqual((row["demand_id"], row["required_mode"], row["status"]), (did, OPEN, "open"))
        self.assertIn(b, row["retracted_evidences"])
        self.assertNotIn(b, row["evidence_ids"])
        self.assertEqual((row["attempt_count"], row["cause_count"]), (1, 1))
        self.assertEqual(row["uncovered_targets"], [dict(source=src("second"), parts=["1"])])
        self.attempt(outcome="correct", replaces=c)
        self.assertFalse(self.data()["pending_unverified"])
        self.assertEqual(self.first()["status"], "open")

    def test_pending_never_resolves_by_itself(self):
        p = self.attempt(outcome="pending")
        self.attempt(outcome="correct", replaces=p)
        self.assertEqual(self.demands(), [])
        self.write(request())
        did = self.current()
        a = self.write(check(did, result="pending"))
        self.assertEqual(self.first()["status"], "open")
        self.assertEqual(self.data()["pending_unverified"][0]["id"], a)
        b = self.write(check(did, replaces=a))
        self.assertEqual(self.first()["resolved_by"], b)
        self.assertEqual(self.data()["pending_unverified"], [])

    def test_multiple_units_and_causes(self):
        units = [dict(unit=UNIT, result="wrong", parts=["1","2","3"]),
                 dict(unit="B1-01", result="assisted", parts=["4"])]
        causes = [dict(unit=UNIT, cause_id=x, parts=[x]) for x in ("1", "3")]
        practice.record(self.d, "attempt", dict(attempt_id="one", mode=CLOSED, source=src(), units=units, causes=causes))
        rows = {r["unit"]: r for r in self.demands()}
        self.assertEqual(rows[UNIT]["cause_count"], 2)
        self.assertEqual(rows[UNIT]["targets"][0]["parts"], ["1", "3"])
        self.assertEqual(rows["B1-01"]["cause_count"], 0)
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.stats()["score"], 2)

    def test_seal_and_verify_replacements(self):
        self.attempt()
        practice.record(self.d, "close", self.stats())
        history, did = self.stats(), self.current()
        a = self.write(check(did))
        self.assertEqual(self.first()["status"], "resolved")
        b = self.write(check(did, result="wrong", replaces=a))
        self.assertEqual(self.first()["status"], "open")
        self.denied(check(did, result="pending", replaces=a), 409)
        c = self.write(check(did, replaces=b))
        original = self.first()
        self.assertEqual(original["resolved_by"], c)
        self.write(check(did, "again", "wrong"))
        old, new = self.demands()
        self.assertEqual(original, old)
        self.assertEqual((new["status"], new["recurs_from"]), ("open", did))
        self.write(request())
        self.write(check(new["demand_id"], "pass"))
        self.write(request("new", trigger="stuck"))
        self.assertEqual(len(self.demands()), 3)
        self.assertEqual(self.demands()[-1]["recurs_from"], new["demand_id"])
        self.assertTrue(self.export()[1]["round_closed"])
        self.assertEqual(self.stats(), history)

    def test_whole_question_and_unrelated_questions(self):
        self.attempt(parts=())
        self.write(check(self.current(), parts=["3"]))
        self.assertEqual(self.first()["status"], "open")
        self.write(check(self.current(), "whole", parts=[]))
        self.assertEqual(self.first()["status"], "resolved")


class Integrity(Session):
    def test_exact_retry_and_conflicting_reuse(self):
        body = request(parts=["b", "a", "a"])
        a = self.write(body)
        self.assertEqual(a, "rt-" + digest(self.rid, "add", "reg")[:28])
        before = snapshot(self.d)
        self.assertEqual(self.write(request(parts=["a", "b"], needs_prereq=False)), a)
        self.assertEqual(snapshot(self.d), before)
        self.denied(request(mode=OPEN), 409)
        did = self.current()
        body = check(did, parts=["b", "a"])
        b = self.write(body)
        self.assertEqual(b, "rv-" + digest(self.rid, "verify", "v", None)[:28])
        before = snapshot(self.d)
        self.assertEqual(self.write(body), b)
        self.assertEqual(snapshot(self.d), before)
        self.denied(dict(body, mode=OPEN), 409)
        c = self.write(dict(body, replaces=b, result="wrong"))
        self.assertEqual(self.write(dict(body, replaces=b, result="wrong")), c)
        self.assertEqual(self.write(body), b)
        self.denied(dict(body, replaces=b, result="assisted"), 409)
        self.denied(dict(body, replaces=c, demand_id="absent"), 409)

    def test_cli_multiprocess_and_read_only(self):
        def race(op, body):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: self.cli(op, "--by", "codex", data=body), range(4)))
            self.assertEqual(len(set(results)), 1)
            return json.loads(results[0])["id"]
        a = race("retest-add", request())
        self.assertIn("A1-01", self.cli("retest-list"))
        did = self.current()
        b = race("retest-verify", check(did))
        ev = [e for e in self.d.events()[0] if e["t"].startswith("rt_")]
        self.assertEqual([x["id"] for x in ev], [a, b])
        self.assertTrue(all(x["round_id"] == self.rid for x in ev))
        before = snapshot(self.d)
        self.assertEqual(json.loads(self.cli("retest-list", "--json"))["demands"], [])
        self.assertIn(did, self.cli("retest-list", "--all"))
        self.assertEqual(self.export()[1]["demands"], json.loads(self.cli("retest-list", "--all", "--json"))["demands"])
        self.assertEqual(before, snapshot(self.d))

    def test_schema_source_and_time(self):
        self.write(request(at="2025-01-03T11:00:00+01:00"))
        did = self.current()
        for bad in [request("b", action="other"), request("b", trigger="wrong"),
                    request("b", mode="open"), request("b", parts="1"), request("b", parts=[1]),
                    request("b", source=dict(id="s")), request("b", source=src("")),
                    request("b", at="2025-01-02T12:00:00"), request("b", needs_prereq=1),
                    request("b", summary="images/a.png"), request("b", extra=True), request(" "),
                    request("b", retest_method="bad"), request("b", round_id="other"),
                    dict(entry_id="c", action="prereq", demand_id=did),
                    dict(entry_id="d", action="prereq", demand_id="absent", needs_prereq=True),
                    check(did, key=""), check(did, basis="variant"), check(did, basis="unknown"),
                    check(did, prereq_done="false"), check(did, result="almost"), check(did, unit="B1-01"),
                    check(did, at="2025-01-03T09:59:59Z"), check(did, replaces="missing"),
                    check(did, note=str(self.d.path)), check("absent")]:
            with self.subTest(bad=bad):
                self.denied(bad)
        self.write(check(did, at="2025-01-03T10:00:00Z"))
        self.assertEqual(self.first()["status"], "resolved")

    def test_blocked_writes(self):
        fresh = self.doc()
        self.denied(request(), 409, fresh)
        self.write(request())
        did = self.current()
        for key in ["A1-m1", "APP-a1", "A1-01e1", "Q-e1", "A1", "A1-99"]:
            self.denied(request("b", unit=key))
            self.denied(check(did, unit=key))
        for kind in ["external", "duplicate", "bad-log", "bad-structure", "bad-event"]:
            with self.subTest(kind=kind):
                if kind == "duplicate":
                    d = self.doc(fixture("damaged"))
                elif kind == "bad-structure":
                    d = self.doc(FULL.replace("主知识点：A1-02", "主知识点:"))
                else:
                    d = self.doc()
                rid = practice.record(d, "start", {})
                if kind == "external":
                    d.path.write_text(FULL.replace("有向位移", "移动量"), encoding="utf-8")
                if kind == "bad-log":
                    with d.log.open("ab") as f:
                        f.write(b'{"half":')
                if kind == "bad-event":
                    d.event("rt_verify", "codex", round_id=rid, fact={})
                self.denied(request(), d=d)
                self.denied(check(did), d=d)

    def test_frozen_and_new_points(self):
        self.attempt()
        practice.record(self.d, "close", self.stats())
        did = self.current()
        changed = FULL.replace("A1-01", "A1-03")
        self.d.path.write_text(changed, encoding="utf-8")
        self.d.accept_text(changed)
        before = self.stats()
        self.assertIn(UNIT, before["archived"])
        self.write(check(did))
        self.write(request(unit="A1-03"))
        self.assertEqual(self.stats(), before)
        self.assertEqual({d["unit"] for d in self.demands()}, {UNIT,"A1-03"})
        self.d.path.write_text(fixture("damaged"), encoding="utf-8")
        self.d.accept_text(fixture("damaged"))
        self.denied(request("x"))
        self.denied(check(did, "xx"))

    def test_export_no_private_fields_or_writer_side_effects(self):
        secret = "我的私人想法"
        self.d.event("comment", "user", unit=UNIT, text=secret+" ![图](images/private.png)")
        self.attempt(key="personal-id", causes=[dict(unit=UNIT, cause_id="x", parts=["1"], reason=secret)])
        self.write(request(summary="本地登记短句"))
        self.write(check(self.current(), result="pending", note="本地核验短句"))
        before = snapshot(self.d)
        text, obj = self.export()
        self.assertEqual(text, self.export()[0])
        meta = json.loads(self.cli("retest-export", "--json"))
        self.assertIsNone(meta["path"])
        self.assertEqual(meta["bytes"], len(text.encode()))
        self.assertEqual(obj["handoff_fingerprint"], meta["handoff_fingerprint"])
        self.assertEqual(obj["schema_version"], 1)
        self.assertEqual(obj["round_id"], self.rid)
        self.assertEqual(len(obj["handoff_fingerprint"]), 64)
        self.assertEqual(len(obj["demands"][0]["state_hash"]), 64)
        self.assertEqual(obj["history_summary"]["score"], 1)
        self.assertEqual(obj["history_summary"]["units"][UNIT][CLOSED]["percent"], 100)
        self.assertIsNone(obj["history_summary"]["units"][UNIT][OPEN]["percent"])
        self.assertIsNone(obj["history_summary"]["units"]["B1-01"][OPEN]["total"])
        for word in [str(self.root), self.d.path.name, secret, "images/", "codex", "personal-id", "本地登记短句",
                     "本地核验短句", '"by"', '"duration"', '"comment_id"', '"reason"']:
            self.assertNotIn(word, text)
        self.assertEqual(before, snapshot(self.d))
        self.write(check(self.current(), "v2"))
        self.assertNotEqual(obj["handoff_fingerprint"], self.export()[1]["handoff_fingerprint"])

    def test_legacy_identifiers_cannot_export_paths(self):
        self.attempt(source=str(self.d.path), parts=("images/private.png",))
        text = self.export()[0]
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(self.d.path.name, text)
        self.assertNotIn("images/", text)

    def test_file_marker_paths_and_overwrite(self):
        self.write(request())
        out = self.root / "transfer.md"
        before = snapshot(self.d)
        meta = json.loads(self.cli("retest-export", "-o", str(out), "--json"))
        self.assertEqual(meta["path"], str(out))
        self.assertEqual(out.read_text(), self.export()[0])
        self.assertEqual(meta["counts"]["open"], 1)
        self.cli("retest-export", "-o", str(out))
        self.assertEqual(snapshot(self.d), before)
        self.write(check(self.current()))
        self.cli("retest-export", "-o", str(out))
        self.assertEqual(out.read_text(), self.export()[0])
        with self.subTest(link="file"):
            alias = self.root / "alias.md"
            self.make_link(alias, out)
            self.cli("retest-export", "-o", str(alias), ok=False)
        out.write_text("本人笔记\n"+MARK+"\n", encoding="utf-8")
        before = snapshot(self.d)
        for p in (out, self.d.log, self.d.path):
            self.cli("retest-export", "-o", str(p), ok=False)
        self.assertEqual(out.read_text(), "本人笔记\n"+MARK+"\n")
        self.assertEqual(before, snapshot(self.d))

    def test_old_readers_are_isolated(self):
        self.attempt()
        self.write(request())
        self.write(check(self.current()))
        for tag in ("v1.2", "v1.3", "v1.4"):
            with self.subTest(tag=tag):
                code = oldreader.old_code(tag)
                if code is None:
                    self.skipTest("缺少旧读者 "+tag)
                d = self.root/tag
                d.mkdir()
                md, log = [Path(shutil.copy2(f, d)) for f in (self.d.path, self.d.log)]
                commands = ["check", "show", "todo"] + (["r2-stats"] if tag=="v1.4" else [])
                for name in commands:
                    rc, text = oldreader.run(code, d/"data", name, str(md), MDNOTE_PORT="49386")
                    self.assertEqual(rc, 0, (tag, name, text))
                    self.assertEqual(md.read_bytes(), self.d.path.read_bytes())
                    self.assertEqual(log.read_bytes(), self.d.log.read_bytes())
                    if name=="r2-stats":
                        self.assertEqual(json.loads(text)["score"], 1)


class Sequences(Session):
    def test_hashes_work_without_project_code(self):
        import hashlib
        self.attempt()
        data = self.export()[1]

        def canonical(value):
            blob = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            return hashlib.sha256(blob).hexdigest()

        value = data.pop("handoff_fingerprint")
        self.assertEqual(value, canonical(data))
        for row in data["demands"]:
            value = row.pop("state_hash")
            self.assertEqual(value, canonical(row))

    def test_unchecked_is_not_zero_errors(self):
        for result in ("pending", "assisted"):
            with self.subTest(result=result):
                self.attempt(result, result, source=result)
                h = self.data()["history_summary"]
                self.assertIsNone(h["score"])
                self.assertIsNone(h["units"][UNIT]["score"])
                self.assertIsNone(h["units"][UNIT][CLOSED]["total"])
        self.attempt("real", "correct", source="new")
        self.assertEqual(self.data()["history_summary"]["score"], 0)

    def test_correct_different_part_is_progress_not_a_verification(self):
        self.attempt(parts=["1"])
        a = self.first()
        self.attempt("next", "correct", parts=["2"])
        self.assertEqual(self.first()["state_hash"], a["state_hash"])
        self.assertEqual(len(self.data()["progress"]), 2)

    def test_correcting_an_earlier_pass_does_not_duplicate_open_demands(self):
        self.attempt()
        first = self.current()
        a = self.write(check(first))
        self.attempt("second", source="other")
        second = self.demands()[1]["demand_id"]
        self.write(check(first, result="wrong", replaces=a))
        rows = self.demands()
        self.assertEqual([x["status"] for x in rows], ["open", "retracted"])
        self.assertEqual(len(rows[0]["targets"]), 2)
        self.assertEqual(rows[1]["demand_id"], second)
        self.write(check(first, "final", basis="variant", note="同时判断两个方向"))
        self.attempt("third", source="third")
        open_rows = [d for d in self.demands() if d["status"] == "open"]
        self.assertEqual(len(open_rows), 1)
        self.assertEqual(open_rows[0]["episode"], 3)
        self.assertEqual(open_rows[0]["recurs_from"], first)

    def test_correcting_after_two_resolved_cycles(self):
        self.attempt()
        first = self.current()
        a = self.write(check(first))
        self.attempt("second", source="other")
        second = self.demands()[1]["demand_id"]
        self.write(check(second, "pass", source=src("other")))
        self.write(check(first, result="wrong", replaces=a))
        self.attempt("again", source="s3")
        open_rows = [d for d in self.demands() if d["status"] == "open"]
        self.assertEqual(len(open_rows), 1)
        self.assertEqual(open_rows[0]["demand_id"], first)
        self.assertEqual(len(open_rows[0]["targets"]), 2)
        self.assertEqual(self.demands()[1]["status"], "resolved")

    def test_stale_verify_cannot_close_a_recurrence(self):
        self.write(request())
        d1 = self.current()
        self.write(check(d1))
        self.write(check(d1, "again", "assisted"))
        d2 = self.demands()[1]["demand_id"]
        self.denied(check(d1, "stale"), 409)
        self.write(check(d2, "confirmed"))
        self.assertEqual([d["status"] for d in self.demands()], ["resolved", "resolved"])

    def test_withdrawing_all_evidence_does_not_relabel_success(self):
        first = self.attempt()
        second = self.attempt("two", source="two")
        self.attempt(outcome="correct", replaces=first)
        last = self.attempt("two", "pending", source="two", replaces=second)
        x = self.first()
        self.assertEqual(x["retracted_by"], last)
        self.assertEqual(x["retraction_reason"], "corrected_to_pending")
        self.assertEqual(x["retracted_evidences"], [first, second])
        self.assertFalse(x["resolved_by"])
        self.assertEqual(len(self.data()["pending_unverified"]), 1)

    def test_stuck_and_partial_coverage_survive_across_freeze(self):
        self.write(request(parts=["1","2"], needs_prereq=True))
        self.assertEqual(self.stats()["score"], 0)
        did = self.current()
        self.write(check(did, prereq_done=True))
        a = self.first()
        self.assertEqual(a["uncovered_targets"], [dict(source=src(), parts=["2"])])
        practice.record(self.d, "close", self.stats())
        self.assertEqual(a, self.first())
        self.write(check(did, "last", parts=["2"]))
        self.assertEqual(self.first()["status"], "resolved")
        self.assertFalse(self.stats()["included_ids"])

    def test_status_isolated_per_unit(self):
        self.write(request())
        self.write(request("b", unit="B1-01"))
        d = {x["unit"]: x for x in self.demands()}
        self.write(check(d[UNIT]["demand_id"]))
        after = {x["unit"]: x for x in self.demands()}
        self.assertEqual(d["B1-01"], after["B1-01"])
        self.assertEqual(after[UNIT]["status"], "resolved")

    def test_correction_of_a_recurring_verify(self):
        self.write(request())
        first = self.current()
        self.write(check(first))
        before = self.first()
        failed = self.write(check(first, "second", "wrong"))
        self.assertEqual(self.demands()[1]["status"], "open")
        self.write(check(first, "second", replaces=failed))
        self.assertEqual(self.first(), before)
        self.assertEqual(self.demands()[1]["status"], "retracted")

    def test_repeated_log_export_same_bytes_after_cli_and_refresh(self):
        self.attempt()
        first = self.export()
        self.cli("retest-list", "--all", "--json")
        ops.view(self.d)
        self.assertEqual(self.export(), first)


class Transfer(Session):
    def test_latest_correction_remains_discoverable_only_locally(self):
        self.write(request())
        d = self.current()
        a = self.write(check(d, "id-local", "pending"))
        b = self.write(check(d, "id-local", "wrong", replaces=a))
        data = json.loads(self.cli("retest-list", "--all", "--json"))
        self.assertEqual(data["verify_heads"]["id-local"], {"id":b, "demand_id":d})
        self.assertNotIn("id-local", self.export()[0])
        self.assertNotIn("verify_heads", self.export()[1])

    def test_latest_retraction_reason(self):
        a = self.attempt()
        b = self.attempt(outcome="pending", replaces=a)
        c = self.attempt(outcome="correct", replaces=b)
        row = self.first()
        self.assertEqual(row["retracted_by"], c)
        self.assertEqual(row["retraction_reason"], "corrected_to_correct")
        self.assertEqual(row["retracted_evidences"], [a])

    def test_writing_bad_clock_or_invalid_event_never_modifies_log(self):
        self.denied(request(at=5))
        self.denied(request(at=False))
        self.denied(request(at=""))
        self.denied(request(source=src("x\nunsafe")))
        self.d.event("rt_add", "codex", id="rt-broken", fact={})
        self.denied(request())

    def test_source_with_bad_filename_and_cjk_suffix_is_not_in_handoff(self):
        self.attempt(source=self.d.path.name+"的第3问")
        self.assertNotIn(self.d.path.name, self.export()[0])

    def test_mixed_whole_and_subquestion_coverage(self):
        self.write(request(parts=[]))
        self.write(request("partial", parts=["a"]))
        first = self.first()
        self.assertTrue(first["targets"][0]["whole_uncovered"])
        self.assertEqual(first["uncovered_targets"], [dict(source=src(), parts=[]), dict(source=src(), parts=["a"])])
        self.write(check(self.current(), parts=["a"]))
        self.assertEqual(self.first()["uncovered_targets"], [dict(source=src(), parts=[])])
        self.assertEqual(self.first()["status"], "open")
        self.write(check(self.current(), "all", parts=[]))
        self.assertEqual(self.first()["status"], "resolved")

    def test_rejected_unverified_duplicate_when_round_is_missing(self):
        f = self.doc()
        self.denied(request(), 409, f)
        self.cli("retest-verify", "--by", "codex", data=check("absent"), doc=f, ok=False)
        self.assertFalse(f.log.exists())


class Corrections(Session):
    def failed_redo(self):
        first = self.attempt("a1", parts=["a"], source="ex1", at="2025-01-03T10:00:00Z")
        second = self.attempt("a2", parts=["a"], source="ex1", at="2025-01-03T11:00:00Z", redo=True)
        self.assertEqual(self.first()["evidence_ids"], [first, second])
        return first, second

    def test_corrected_failed_redo_resolves_original(self):
        first, second = self.failed_redo()
        did = self.current()
        body = dict(attempt_id="a2", replaces=second, mode=CLOSED, source=src("ex1"),
                    units=[dict(unit=UNIT, parts=["a"], result="correct")])
        c2 = json.loads(self.cli("r2-correct", "--by", "codex", "--redo", data=body))["id"]
        stats = json.loads(self.cli("r2-stats"))
        row = stats["units"][UNIT][CLOSED]
        self.assertEqual((stats["score"], row["total"], row["wrong"], row["recent"]),
                         (1, 2, 1, ["wrong", "correct"]))
        d, = self.demands()
        self.assertEqual((d["demand_id"], d["status"], d["resolved_by"]), (did, "resolved", c2))
        self.assertEqual(d["uncovered_targets"], [])
        self.assertEqual(d["evidence_ids"], [first])
        self.assertEqual(d["retracted_evidences"], [second])
        self.assertEqual([x["id"] for x in d["evidence"]], [first, c2])

    def test_corrected_redo_via_pending_then_retract_first(self):
        first, second = self.failed_redo()
        args = dict(parts=["a"], source="ex1", redo=True)
        wait = self.attempt("a2", "pending", replaces=second, **args)
        self.assertEqual(self.first()["status"], "open")
        self.assertEqual([p["id"] for p in self.data()["pending_unverified"]], [wait])
        c2 = self.attempt("a2", "correct", replaces=wait, **args)
        d = self.first()
        self.assertEqual((d["status"], d["resolved_by"]), ("resolved", c2))
        self.assertFalse(self.data()["pending_unverified"])
        c1 = self.attempt("a1", "correct", replaces=first, **args)
        after, = self.demands()
        self.assertEqual((after["status"], after["retracted_by"]), ("retracted", c1))
        self.assertIsNone(after["resolved_by"])
        self.assertEqual(after["retraction_reason"], "corrected_to_correct")
        self.assertEqual(after["evidence"], [])
        self.assertEqual(self.stats()["score"], 0)

    def test_unrelated_corrections_never_become_retests(self):
        first, second = self.failed_redo()
        self.attempt("a1", "correct", ["a"], source="ex1", replaces=first, redo=True)
        for i, fields in enumerate([dict(source="ex2", parts=["a"]), dict(source="ex1", parts=["b"]),
                                    dict(source="ex1", parts=["a"], version="2"),
                                    dict(source="ex1", parts=["a"], at="2025-01-03T09:00:00Z")]):
            with self.subTest(fields=fields):
                key = "other" + str(i)
                wrong = self.attempt(key, redo=True, **fields)
                self.attempt(key, "correct", replaces=wrong, redo=True, **fields)
                d = self.first()
                self.assertEqual(d["uncovered_targets"], [dict(source=src("ex1"), parts=["a"])])
                self.assertEqual([x["id"] for x in d["evidence"]], [second])

    def test_corrected_redo_respects_conditions(self):
        _, second = self.failed_redo()
        c2 = self.attempt("a2", "correct", ["a"], OPEN, "ex1", replaces=second, redo=True)
        d = self.first()
        self.assertEqual((d["status"], d["latest_evidence"]["id"]), ("open", c2))
        self.assertEqual(d["required_mode"], CLOSED)
        c3 = self.attempt("a2", "correct", ["a"], CLOSED, "ex1", replaces=c2, redo=True)
        self.assertEqual(self.first()["resolved_by"], c3)

    def merged_retests(self):
        self.attempt("a1", source="ex1", parts=["a"])
        d1 = self.current()
        v1 = self.write(check(d1, "v1", source=src("ex1"), parts=["a"]))
        self.attempt("a2", source="ex2", parts=["a"])
        d2 = self.demands()[1]["demand_id"]
        v2 = self.write(check(d2, "v2", "wrong", source=src("ex2"), parts=["a"]))
        self.write(check(d1, "v1", "wrong", source=src("ex1"), parts=["a"], replaces=v1))
        active, merged = self.demands()
        self.assertEqual((active["status"], merged["status"], merged["merged_into"]), ("open", "retracted", d1))
        self.assertEqual(active["uncovered_targets"], [dict(source=src(s), parts=["a"]) for s in ("ex1", "ex2")])
        return d1, d2, v2

    def test_verify_corrected_after_merge_covers_its_target(self):
        d1, d2, v2 = self.merged_retests()
        c2 = self.write(check(d2, "v2", source=src("ex2"), parts=["a"], replaces=v2))
        active, merged = self.demands()
        self.assertEqual(active["uncovered_targets"], [dict(source=src("ex1"), parts=["a"])])
        self.assertEqual((active["status"], active["latest_evidence"]["id"]), ("open", c2))
        self.assertEqual((merged["status"], merged["merged_into"]), ("retracted", d1))
        last = self.write(check(d1, "final", source=src("ex1"), parts=["a"]))
        self.assertEqual(self.first()["resolved_by"], last)

    def test_variant_for_merged_demand_cannot_clear_surviving_demand(self):
        _, d2, v2 = self.merged_retests()
        self.write(check(d2, "v2", basis="variant", note="比较方向", replaces=v2))
        self.assertEqual(self.first()["status"], "open")
        self.assertIn(dict(source=src("ex1"), parts=["a"]), self.first()["uncovered_targets"])


class HandoffGuards(Session):
    def test_data_directory_aliases_rejected_before_creation(self):
        self.write(request())
        data = self.data()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            link = root / "records"
            self.make_link(link, core.data_dir())
            home = root / "home"
            self.make_link(home, self.d.home)
            with patch.dict(os.environ, MDNOTE_DATA=str(link)):
                d = core.Doc(self.d.path)
                self.assertEqual(d.home.resolve(), self.d.home.resolve())
                for i, parent in enumerate((d.home, core.data_dir(), home, core.data_dir().resolve(),
                                            d.home.resolve(), core.data_dir() / "docs")):
                    with self.subTest(index=i):
                        out = parent / ("transfer%d.md" % i)
                        before = set(parent.iterdir())
                        with self.assertRaises(core.NoteError) as err:
                            ops.retest.handoff(d, data, out)
                        self.assertEqual(err.exception.status, 409)
                        self.assertIn("请另选独立的转交文件", str(err.exception))
                        self.assertFalse(out.exists())
                        self.assertEqual(set(parent.iterdir()), before)
                for i, parent in enumerate((d.home, core.data_dir(), home)):
                    with self.subTest(cli=i):
                        out = parent / ("via-cli%d.md" % i)
                        error = self.cli("retest-export", "-o", str(out), ok=False)
                        self.assertIn("请另选独立的转交文件", error)
                        self.assertFalse(out.exists())

    def test_tmp_data_and_external_export_through_parent_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, MDNOTE_DATA=str(root / "records")):
                d = self.doc()
                practice.record(d, "start", {})
                self.write(request(), d)
                data = ops.retest.report(ops.load(d))
                outside = root / "records-copy"
                outside.mkdir()
                with self.subTest(link="parent"):
                    alias = root / "public"
                    self.make_link(alias, outside)
                    out = alias / "new.md"
                    self.cli("retest-export", "-o", str(out), doc=d)
                    self.assertEqual(out.read_bytes(), ops.retest.handoff(d, data, None)[0])
                note = core.data_dir() / "marked.md"
                note.write_text(MARK + "\nold\n")
                for path in (d.home / "new.md", note, core.data_dir(), d.home):
                    with self.subTest(name=path.name):
                        with self.assertRaises(core.NoteError) as err:
                            ops.retest.handoff(d, data, path)
                        self.assertEqual(err.exception.status, 409)
                        self.assertIn("请另选独立的转交文件", str(err.exception))
                self.assertFalse((d.home / "new.md").exists())
                self.assertEqual(note.read_text(), MARK + "\nold\n")

    def test_math_title_in_table_and_json(self):
        title = "内积 <x, y> 与 a/b，dy/dx，正态/二项，0<x<1"
        self.d = self.doc(FULL.replace("有向位移", title))
        practice.record(self.d, "start", {})
        self.attempt()
        text, obj = self.export()
        self.assertIn(title, text.split("本文件不含排期")[0])
        self.assertIn(title, obj["demands"][0]["unit_title"])
        self.assertEqual(text, self.export()[0])

    def test_math_variant_reason_stays_local(self):
        self.write(request())
        note = "验证 0<x<1 与 a/b 以及 <x, y> 和 dy/dx"
        verify = self.write(check(self.current(), basis="variant", note=note))
        self.assertEqual(self.first()["resolved_by"], verify)
        self.assertEqual(self.d.events()[0][-1]["fact"]["note"], note)
        self.assertNotIn(note, self.export()[0])

    def test_redact_and_reject_private_expressions(self):
        self.write(request())
        did = self.current()
        for value in ("/folder", "见 /folder", "~/name", "(../name)", "./local", "images/pic",
                      "路径 images/local", "a/folder/name", r"C:\folder\file", "D:/file", "abc@example.org",
                      "a.md", "b.markdown", "c.jsonl", "d.png", "e.jpg", "f.JPEG", "g.PDF的第一题",
                      "<!-- 注释 -->", "<b>标签</b>", "<IMG src=x>", "</i>", "<script", "\x60片段\x60",
                      "x\nx", "x\x01x", "x\x7fx"):
            with self.subTest(value=value):
                self.assertEqual(ops.retest.public(value), "ref-" + digest(value)[:16])
                self.denied(check(did, basis="variant", note=value))
