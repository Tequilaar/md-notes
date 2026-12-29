"""收录真值表。只用自编稿和临时服务。"""
import ast
import http.client
import json
import sys
import threading
from pathlib import Path
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_practice as practice
import mdnote_server as server
from tests import oldreader
from tests.test_core_safety import FULL, ROOT, Isolated, snapshot
from tests.test_practice import answer
from tests.test_structure_v2 import fixture

API = "/api/v2/collect"
POINT, QUESTION, METHOD = "A1-01", "A1-01e1", "A1-m1"
ANSWER = "answer/" + QUESTION


def item(kind, uid):
    return dict(kind=kind, id=uid)


def request(d, target, choice):
    v = ops.view(d)
    return dict(f=d.id, stamp=v["stamp"], rev=v["rev"], target=target, choice=choice)


def select(d, owner=POINT, quote="$s+d$"):
    v = ops.view(d)
    key = next(k for k, x in v["structure"]["by_key"].items() if x["id"] == owner)
    start = next(p["raw"] for p in v["parts"] if p["key"] == key).index(quote)
    return dict(kind="span", owner=owner, start=start, end=start+len(quote), quote=quote)


def state(d):
    return ops.view(d)["collect"]


def choose(d, target, choice="must"):
    before = d.path.read_bytes(), d.accepted(), len(ops.UNDO.get(d.id, []))
    log = d.log.read_bytes() if d.log.exists() else b""
    server.ACTIONS[API](d, request(d, target, choice))
    assert before == (d.path.read_bytes(), d.accepted(), len(ops.UNDO.get(d.id, [])))
    assert d.log.read_bytes().startswith(log)
    return state(d)


class Collect(Isolated):
    def setUp(self):
        super().setUp()
        self.assertIn(API, server.ACTIONS)

    def rejected(self, d, b):
        before = snapshot(d)
        with self.assertRaises(core.NoteError):
            server.ACTIONS[API](d, b)
        self.assertEqual(snapshot(d), before)

    def test_formats_never_convert(self):
        for text, sheet in [(fixture("legacy"), True), (fixture("legacy").replace("-v1", ""), True),
                            (fixture("plain"), False), ("# 笔记\n\n## 一节\n", False)]:
            d = self.doc(text)
            v = ops.view(d)
            self.assertIs(v["sheet"], sheet)
            self.assertIsNone(v.get("collect"))
            self.rejected(d, request(d, item("point", POINT), "must"))
        d = self.doc(FULL.replace("有向位移\n", "有向位移\n标签：待定\n"))
        self.assertFalse(ops.view(d)["sheet"])
        self.assertIsNone(ops.view(d)["counts"])
        self.assertEqual(choose(d, item("point", POINT))["cards"][POINT]["effective"], "must")

    def test_child_overrides_and_clears(self):
        d = self.doc()
        cid = ops.comment(d, "user", QUESTION, "本题批注")["id"]
        c = choose(d, item("point", POINT))
        key = next(k for k, x in c["cards"].items() if x["id"] == ANSWER)
        self.assertEqual(c["cards"][QUESTION]["effective"], "must")
        self.assertEqual(c["cards"][key]["effective"], "must")
        self.assertEqual(c["comments"][cid]["effective"], "must")
        choose(d, item("answer", ANSWER), "skip")
        c = choose(d, item("comment", cid), "skip")
        for unit in (key, QUESTION, POINT):
            self.assertIn(unit, c["matches"]["skip"])
        self.assertNotIn(key, c["matches"]["must"])
        self.assertEqual(c["cards"][QUESTION]["effective"], "must")
        for t in (item("answer", ANSWER), item("comment", cid)):
            c = choose(d, t, None)
        self.assertEqual(c["comments"][cid]["effective"], "must")
        self.assertEqual(c["cards"][key]["effective"], "must")
        self.assertIsNone(c["cards"][key]["choice"])
        self.assertIsNone(d.events()[0][-1]["choice"])
        self.assertEqual(choose(d, item("point", POINT), None)["cards"][key]["effective"], "none")

    def test_independent_shared_method_and_reference_containers(self):
        d = self.doc()
        choose(d, item("point", POINT), "maybe")
        choose(d, item("stem", QUESTION), "skip")
        c = choose(d, item("method", METHOD))
        key = ops.view(d)["structure"]["by_id"][METHOD]
        self.assertEqual(c["cards"][key]["effective"], "must")
        self.assertEqual(c["totals"]["must"], 1)
        for k in (POINT, QUESTION, "A1-02e1", "B1-01e1", "Q-e1", key):
            self.assertIn(k, c["matches"]["must"])
        self.assertEqual(c["cards"][QUESTION]["effective"], "skip")
        self.assertEqual([x["must"] for x in c["blocks"].values()], [1, 1])
        self.assertEqual(choose(d, item("method", METHOD), None)["cards"][key]["effective"], "none")
        choose(d, item("method", METHOD))
        ops.save(d, key, next(p["hash"] for p in core.split(d.read()) if p["key"] == key),
                 next(p["raw"] for p in core.split(d.read()) if p["key"] == key).replace("统一正方向", "选定方向"))
        self.assertEqual(state(d)["cards"][ops.view(d)["structure"]["by_id"][METHOD]]["effective"], "must")

    def test_span_and_picture_keep_parent(self):
        d = self.doc("\ufeff"+FULL.replace("起点为", "🧭起点为").replace("\n", "\r\n"))
        cid = ops.comment(d, "user", POINT, "![图](images/IMG-note.png)")["id"]
        c = choose(d, item("comment", cid))
        self.assertEqual(c["cards"][POINT]["effective"], "none")
        self.assertEqual(c["comments"][cid]["effective"], "must")
        self.assertIn(POINT, c["matches"]["must"])
        choose(d, item("point", POINT), "skip")
        c = choose(d, select(d))
        self.assertEqual(c["cards"][POINT]["effective"], "skip")
        self.assertEqual(c["spans"][0]["quote"], "$s+d$")
        self.assertEqual(c["totals"]["must"], 2)
        c = choose(d, select(d), "maybe")
        self.assertEqual(len(c["spans"]), 1)
        self.assertEqual(c["spans"][0]["effective"], "maybe")
        c = choose(d, item("span", c["spans"][0]["id"]), None)
        self.assertFalse(c["spans"])
        self.assertEqual(choose(d, item("comment", cid), None)["comments"][cid]["effective"], "skip")

    def test_span_relocate_stale_cancel_and_ambiguity(self):
        for change in ("换成别的", "重复"):
            d = self.doc()
            def edit(fn):
                p = next(p for p in core.split(d.read()) if p["key"] == POINT)
                ops.save(d, POINT, p["hash"], fn(p["raw"]))
            choose(d, select(d))
            edit(lambda raw: raw.replace("> - 位移", "引言。\n\n> - 位移"))
            c = state(d)
            self.assertEqual(len(c["spans"]), 1)
            self.assertEqual(c["spans"][0]["start"], select(d)["start"])
            edit(lambda raw: raw.replace("$s+d$", change) if change != "重复" else
                 raw.split("\n")[0]+"\n\n新增引言。\n"+raw.partition("\n")[2]*2)
            c = state(d)
            self.assertEqual(c["spans"], [])
            row, = c["stale"]
            self.assertTrue(row["stale"])
            self.assertEqual((row["quote"], row["choice"]), ("$s+d$", "must"))
            self.assertFalse(choose(d, item("span", row["id"]), None)["stale"])

    def test_reject_stale_snapshot_malformed_and_foreign(self):
        d = self.doc()
        b = request(d, item("point", POINT), "must")
        for fields in (dict(stamp="old"), dict(rev="old"), dict(choice="none"), dict(choice={}),
                       dict(by="codex"), dict(target=item("point", METHOD)), dict(target=[]),
                       dict(target=item("comment", "missing")), dict(target=select(d) | {"quote":"错"}),
                       dict(target=select(d) | {"end":99999}), dict(target=select(d) | {"start":True}),
                       dict(target=select(d) | {"owner":QUESTION}), dict(target=item("stem", "Q-e9"))):
            self.rejected(d, b | fields)
        self.rejected(d, {k:v for k,v in b.items() if k != "choice"})
        choose(d, item("point", POINT), "maybe")
        self.rejected(d, b)
        old = state(d)
        with patch.object(core.Doc, "append", side_effect=PermissionError()):
            self.rejected(d, request(d, item("point", POINT), "skip"))
        self.assertEqual(state(d), old)
        d.path.write_text(FULL.replace("一次移动", "任意移动"))
        self.rejected(d, request(d, item("point", POINT), "skip"))

    def test_seal_scores_and_demands_independent(self):
        d = self.doc()
        practice.record(d, "start", {})
        practice.record(d, "attempt", answer("one", unit=POINT))
        for closed in (False, True):
            if closed:
                practice.record(d, "close", {"included_ids":ops.view(d)["practice"]["included_ids"]})
            before = ops.view(d)["practice"], ops.retest.report(ops.load(d))
            self.assertTrue(before[1]["demands"])
            choose(d, item("stem", "Q-e1"), "maybe" if closed else "must")
            choose(d, item("point", POINT), "skip" if closed else "maybe")
            self.assertEqual(before, (ops.view(d)["practice"], ops.retest.report(ops.load(d))))
            self.assertEqual(len(before[0]["topics"]), 2)
            self.assertEqual(before[0]["closed"], closed)
            self.assertEqual(before[0]["score"], 1)

    def test_unavailable_parent_cannot_take_a_hidden_choice(self):
        d = self.doc(FULL.replace("#### A1-02 往返", "#### A1-01 往返"))
        self.assertNotIn(QUESTION, state(d)["cards"])
        self.rejected(d, request(d, item("stem", QUESTION), "must"))
        self.rejected(d, request(d, select(d, QUESTION, "Start at"), "maybe"))

    def test_selection_rejects_metadata_and_forged_anchor(self):
        d = self.doc()
        for t in (select(d, ANSWER, "方法：A1-m1"), select(d, "Q-e2", "主知识点"),
                  select(d) | {"anchor":{}}, select(d) | {"owner":[]}, item("span", "unknown")):
            self.rejected(d, request(d, t, "must"))

    def test_old_versions_read_and_keep_events(self):
        for tag in ("v1.2", "v1.3", "v1.4"):
            with self.subTest(tag=tag):
                code = oldreader.old_code(tag)
                self.assertIsNotNone(code, tag)
                d = self.doc()
                choose(d, item("point", POINT))
                choose(d, select(d))
                choose(d, item("point", POINT), None)
                log = d.log.read_bytes()
                src = ("import sys;sys.path.insert(0,sys.argv[1]);import mdnote_core as c;"
                       "events,bad=c.Doc(sys.argv[2]).events();assert not bad,bad;"
                       "assert len([e for e in events if e['t']=='collect'])==3")
                import subprocess
                subprocess.run([sys.executable, "-IB", "-c", src, str(code), str(d.path)], check=True)
                self.assertFalse(oldreader.view(code, core.data_dir(), d.path)["problems"])
                self.assertEqual(log, d.log.read_bytes())
                self.assertEqual(len(state(d)["spans"]), 1)
                print(tag, "3 collect events preserved, no invalid lines")

    def test_collect_is_independent(self):
        for name in ("mdnote_collect", "mdnote_practice", "mdnote_retest"):
            tree = ast.parse((ROOT/(name+".py")).read_bytes())
            for node in ast.walk(tree):
                imports = ([a.name for a in node.names] if isinstance(node, ast.Import)
                           else [node.module] if isinstance(node, ast.ImportFrom) else [])
                forbidden = {"mdnote_collect"} if name != "mdnote_collect" else {"mdnote_practice", "mdnote_retest"}
                self.assertFalse(forbidden.intersection(imports), name)

    def test_http_auth_and_success(self):
        d = self.doc()
        core.remember(d)
        with server.Server(("127.0.0.1", 0), server.Handler) as httpd, \
                patch.object(server, "PORT", httpd.server_port), patch.object(server, "TOKEN", "sample"):
            runner = threading.Thread(target=httpd.serve_forever, args=(.02,), daemon=True)
            runner.start()
            try:
                b = request(d, item("point", POINT), "must")
                def post(overrides):
                    conn = http.client.HTTPConnection("127.0.0.1", server.PORT, timeout=5)
                    headers = {"Origin":f"http://127.0.0.1:{server.PORT}", "X-Mdnote-Token":"sample"} | overrides
                    conn.request("POST", API, json.dumps(b), headers)
                    r = conn.getresponse()
                    data = json.loads(r.read())
                    conn.close()
                    return r.status, data
                before = snapshot(d)
                for header in ({"Host":"foreign.invalid"}, {"Origin":"null"}, {"X-Mdnote-Token":"wrong"}):
                    self.assertEqual(post(header)[0], 403)
                self.assertEqual(before, snapshot(d))
                status, data = post({})
                self.assertEqual(status, 200)
                self.assertEqual(data["doc"]["collect"]["cards"][POINT]["effective"], "must")
                self.assertEqual(post({})[0], 409)
            finally:
                httpd.shutdown()
                runner.join(3)
