"""同一份自编复习稿，从命令行建稿检查一直走到三个旧版回读和只读服务复看。"""
import base64
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import threading
from contextlib import contextmanager
from unittest.mock import patch

import mdnote_core as core
import mdnote_ops as ops
import mdnote_server as server
from tests import oldreader
from tests.test_core_safety import FULL, ROOT, Isolated

POINT = "A1-01"
QUESTION = "A1-01e1"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


@contextmanager
def temporary_server(readonly):
    with patch.dict(os.environ, MDNOTE_READ_ONLY="1" if readonly else "0",
                    MDNOTE_PICK_FAKE="", MDNOTE_OPEN_DRYRUN="1"), \
            server.Server(("127.0.0.1", 0), server.Handler) as httpd, \
            patch.object(server, "PORT", httpd.server_port), patch.object(server, "TOKEN", "sample"):
        os.environ["MDNOTE_PORT"] = str(httpd.server_port)
        worker = threading.Thread(target=httpd.serve_forever, args=(.02,), daemon=True)
        worker.start()
        try:
            yield
        finally:
            httpd.shutdown()
            worker.join(5)


def obj(view, uid):
    s = view["structure"]
    return s["by_key"][s["by_id"][uid]]


class Workflow(Isolated):
    def disk(self):
        return {p.relative_to(self.root): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
                for p in self.root.rglob("*")}

    def cli(self, command, *args, data="", status=0):
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "mdnote.py"), command, str(self.d.path), *args],
                              input=data if isinstance(data, str) else json.dumps(data),
                              text=True, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, status, (command, proc.stderr, proc.stdout))
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stderr if status else proc.stdout

    def request(self, route, payload=None, status=200):
        conn = http.client.HTTPConnection("127.0.0.1", server.PORT, timeout=10)
        try:
            headers = {"Origin": f"http://127.0.0.1:{server.PORT}", "X-Mdnote-Token": server.TOKEN}
            if isinstance(payload, dict):
                headers["Content-Type"] = "application/json"
                payload = json.dumps(dict(f=self.d.id) | payload)
            conn.request("GET" if payload is None else "POST", "/api/" + route, payload, headers)
            r = conn.getresponse()
            result = json.loads(r.read())
            self.assertEqual(r.status, status, (route, result.get("error")))
            return result
        finally:
            conn.close()

    def view(self):
        return self.request("doc?f=" + self.d.id)["doc"]

    def prepare(self):
        before = self.disk()
        for args in ((), ("--round-two",)):
            self.assertIn("没有发现格式问题", self.cli("check", *args))
        for cmd, args in (("add", ("A1", "--title", "补充", "--to", "知识点")),
                          ("example", ("A1", "--title", "补充")),
                          ("label", (POINT, "必抄", "--why", "练习"))):
            error = self.cli(cmd, "--by", "codex", *args, data="补充一条", status=1)
            self.assertIn("不用旧式标签" if cmd == "label" else "Markdown 草稿", error)
            self.assertEqual(before, self.disk(), cmd)
        core.remember(self.d)
        self.assertFalse(self.request("ping")["read_only"])
        v = self.request("begin", {})["doc"]
        self.assertTrue(v["structure"]["valid"])
        self.assertEqual(v["structure"]["schema"], "v2")
        self.assertFalse(v["sheet"])
        self.assertIsNone(v["counts"])
        self.assertEqual(obj(v, "Q-e1")["primary_point"], POINT)
        self.assertEqual(obj(v, QUESTION)["method_refs"], ["A1-m1"])
        self.assertEqual(obj(v, "APP-a1")["kind"], "entry")
        self.assertEqual(len(v["structure"]["ref_by"]["A1-m1"]), 4)
        self.assertTrue(obj(v, "Q-e2")["mask_candidate"])
        self.assertIsNone(obj(v, "Q-e2")["answer_key"])
        self.original = self.request("comment", dict(unit=QUESTION, text="原题批注", ask=True))["id"]
        self.cli("reply", "--by", "codex", self.original, data="保留原题回复")
        self.picture = self.request("image?f=" + self.d.id, PNG)["path"]
        self.assertEqual((self.root / self.picture).read_bytes(), PNG)
        self.note = self.request("comment", dict(unit=POINT, text=f"私有批注 ![图]({self.picture})"))["id"]
        self.assertEqual(self.d.path.read_bytes(), self.original_bytes)
        print("M7  两类检查通过，三个旧命令均拒绝且零写入。已加入回复和图片批注。")

    def handoff(self, initial):
        out = self.root / "plan.md"
        meta = json.loads(self.cli("retest-export", "-o", str(out), "--json"))
        self.assertEqual(meta["counts"]["open"], 2)
        raw = out.read_bytes()
        self.assertEqual(json.loads(self.cli("retest-export", "-o", str(out), "--json")), meta)
        self.assertEqual(out.read_bytes(), raw)
        text = raw.decode("utf-8")
        self.assertTrue(text.startswith("<!-- mdnote:retest-handoff:v1 -->"))
        table, blob = text.split("```json mdnote-retest-v1\n")
        self.assertEqual(json.loads(blob.split("\n```")[0]),
                         {k: v for k, v in initial.items() if k != "verify_heads"})
        for row in initial["demands"]:
            self.assertIn(row["unit"], table)
        for hidden in (str(self.root), self.d.path.name, self.note, self.picture, "images/", "原题批注",
                       "私有原因", "私有批注", "保留原题回复", self.original):
            self.assertNotIn(hidden, text)
        self.assertEqual(json.loads(self.cli("retest-list", "--all", "--json")), initial)

    def practice(self):
        rid = json.loads(self.cli("r2-start"))["id"]
        ids = []
        attempts = [(POINT, "closed_book", "correct"), (POINT, "closed_book", "wrong"),
                    ("A1-02", "closed_book", "assisted"), (POINT, "open_sheet", "correct")]
        for n, (unit, mode, result) in enumerate(attempts, 1):
            parts = ["a", "b"] if result == "wrong" else ["a"]
            cause = dict(cause_id="sign", unit=unit, parts=parts, comment_id=self.note, reason="私有原因")
            data = dict(round_id=rid, attempt_id=f"a{n}", source=dict(id=f"ex{n}", version="1"),
                        mode=mode, at=f"2001-01-01T10:0{n}:00Z", causes=[cause] if result == "wrong" else [],
                        units=[dict(unit=unit, parts=parts, result=result)])
            ids.append(json.loads(self.cli("r2-attempt", "--by", "codex", data=data))["id"])
        stats = json.loads(self.cli("r2-stats", "--json"))
        self.assertEqual(stats["included_ids"], sorted(ids))
        self.assertEqual((stats["size"], stats["score"], stats["affected"]), (3, 1, 2))
        for unit, mode, expected in ((POINT, "closed_book", (2, 1, 0, 50)),
                                     ("A1-02", "closed_book", (0, 0, 1, None)),
                                     (POINT, "open_sheet", (1, 0, 0, 0))):
            row = stats["units"][unit][mode]
            self.assertEqual((row["total"], row["wrong"], row["assisted"], row["percent"]), expected)
        initial = json.loads(self.cli("retest-list", "--all", "--json"))
        self.assertEqual(sorted((r["unit"], r["triggers"], r["status"]) for r in initial["demands"]),
                         [(POINT, ["wrong"], "open"), ("A1-02", ["assisted"], "open")])
        self.handoff(initial)
        include = [arg for eid in ids for arg in ("--include", eid)]
        close = json.loads(self.cli("r2-close", "--confirm", *include))["id"]
        self.sealed_log = self.d.log.read_bytes()
        self.sealed = json.loads(self.cli("r2-stats", "--json"))
        self.assertEqual(self.sealed, dict(stats, closed=True))
        self.assertEqual(self.d.events()[0][-1]["id"], close)
        verified = {}
        for n, row in enumerate(initial["demands"]):
            target, = row["uncovered_targets"]
            did = row["demand_id"]
            data = dict(verify_id=f"v{n}", demand_id=did, unit=row["unit"], source=target["source"],
                        parts=target["parts"], mode="closed_book", result="correct", basis="same_source",
                        at=f"2001-01-02T10:0{n}:00Z")
            verified[did] = json.loads(self.cli("retest-verify", "--by", "codex", data=data))["id"]
            self.assertEqual(json.loads(self.cli("r2-stats", "--json")), self.sealed)
        self.retest = json.loads(self.cli("retest-list", "--all", "--json"))
        self.assertEqual({r["demand_id"]: r["resolved_by"] for r in self.retest["demands"]
                          if r["status"] == "resolved" and not r["uncovered_targets"]}, verified)
        self.assertFalse(json.loads(self.cli("retest-list", "--json"))["demands"])
        self.check_state(self.d, self.view())
        print("M8  四次作答，两个小问共错一次。复测单重复导出一致，两项独立重做解除，封存未变。")

    def check_state(self, d, v):
        self.assertEqual(d.path.read_bytes(), self.original_bytes)
        self.assertEqual(d.accepted(), d.read())
        self.assertTrue(d.log.read_bytes().startswith(self.sealed_log))
        self.assertEqual(v["practice"], self.sealed)
        self.assertEqual(ops.retest.report(ops.load(d), local=True), self.retest)
        self.assertFalse(v["problems"])

    def test_round_trip(self):
        self.d = self.doc("\ufeff" + FULL.replace("起点为", "🧭 起点为").replace("\n", "\r\n"), begin=False)
        self.original_bytes = self.d.path.read_bytes()
        with temporary_server(False):
            self.prepare()
            self.practice()
            self.maintenance()
            self.collection()
            self.final = self.view()
        self.old_versions()
        self.read_only()

    def maintenance(self):
        def apply(action, uid, **fields):
            v = self.view()
            key = v["structure"]["by_id"][uid]
            p = next(p for p in v["parts"] if p["key"] == key)
            arg = "unit" if action == "replace_question" else "question"
            body = dict(action=action, stamp=v["stamp"], operation_id=core.new_id("u"), base=p["hash"])
            reply = self.request("v2/maintain", body | {arg: key} | fields)
            self.assertTrue(reply["doc"]["structure"]["valid"])
            self.assertEqual(self.d.read(), self.d.accepted())
            return reply["id"], reply["doc"]

        mid, v = apply("extract_method", QUESTION, title="倒推", body="终点减去位移 $x-d$。")
        self.assertEqual(mid, "A1-m2")
        self.assertIn(mid, obj(v, QUESTION)["method_refs"])
        method_bytes = self.d.path.read_bytes()
        _, v = apply("reuse_methods", "Q-e1", method_ids=["A1-m1", mid])
        self.assertEqual(obj(v, "Q-e1")["method_refs"], ["A1-m1", mid])
        self.assertEqual(len(v["structure"]["ref_by"][mid]), 2)
        shared_bytes = self.d.path.read_bytes()
        self.assertNotEqual(method_bytes, shared_bytes)
        # 新旧题的答案故意完全相同，题干与解答两处批注都不能跟着撤销跑回旧题。
        new, v = apply("replace_question", QUESTION, title="Reverse", stem="Subtract 2 from 3.", answer="$3-2=1$.")
        self.assertEqual(new, "A1-01e3")
        self.assertNotIn(QUESTION, v["structure"]["by_id"])
        self.assertNotEqual(shared_bytes, self.d.path.read_bytes())
        later = {}
        for key in (new, obj(v, new)["answer_key"]):
            cid = self.request("comment", dict(unit=key, text="只属于新题"))["id"]
            later[cid] = key
        for expected in (shared_bytes, method_bytes, self.original_bytes):
            log = self.d.log.read_bytes()
            v = self.request("undo", dict(id=self.view()["undo_id"]))["doc"]
            self.assertEqual(self.d.path.read_bytes(), expected)
            self.assertEqual(self.d.accepted(), self.d.read())
            self.assertTrue(self.d.log.read_bytes().startswith(log))
            comments = {c["id"]: c for c in v["comments"]}
            self.assertEqual(comments[self.original]["pos"]["unit"], QUESTION)
            self.assertEqual(len(comments[self.original]["replies"]), 1)
            for cid, key in later.items():
                self.assertIsNone(comments[cid]["pos"]["unit"])
                self.assertEqual(comments[cid]["unit"], key + "  （已移除）")
        self.check_state(self.d, v)
        print("M10  提炼、复用、替换后逐步撤销，原题回复保留，两处新批注隔离，BOM 和 CRLF 还原。")

    def collection(self):
        def choose(target, choice):
            v = self.view()
            data = dict(stamp=v["stamp"], rev=v["rev"], target=target, choice=choice)
            before = self.d.log.read_bytes()
            after = self.request("v2/collect", data)["doc"]
            self.assertTrue(self.d.log.read_bytes().startswith(before))
            self.check_state(self.d, after)
            self.assertFalse(after["collect"]["stale"])
            return after["collect"]

        v = self.view()
        key = v["structure"]["by_id"]["A1-m1"]
        raw = next(p["raw"] for p in v["parts"] if p["key"] == POINT)
        quote = "$s+d$"
        i = raw.index(quote)
        point = dict(kind="point", id=POINT)
        formula = dict(kind="span", owner=POINT, quote=quote, start=i, end=i + len(quote))
        method = dict(kind="method", id="A1-m1")
        picture = dict(kind="comment", id=self.note)
        for turn in range(2):
            choose(point, "skip")
            choose(formula, "must")
            choose(method, "maybe")
            c = choose(picture, "must")
            span, = c["spans"]
            self.assertEqual((span["quote"], span["start"], span["effective"]), (quote, i, "must"))
            self.assertEqual(c["cards"][POINT]["effective"], "skip")
            self.assertEqual(c["comments"][self.note]["effective"], "must")
            self.assertEqual(c["cards"][key]["effective"], "maybe")
            self.assertIn(POINT, c["matches"]["must"])
            self.assertTrue({key, QUESTION, "Q-e1", "B1-01e1"}.issubset(c["matches"]["maybe"]))
            self.assertEqual([x["maybe"] for x in c["blocks"].values()], [1, 1])
            if not turn:
                self.assertEqual(choose(picture, None)["comments"][self.note]["effective"], "skip")
                self.assertFalse(choose(dict(kind="span", id=span["id"]), None)["spans"])
                self.assertEqual(choose(method, None)["cards"][key]["effective"], "none")
                c = choose(point, None)
                self.assertEqual(c["cards"][POINT]["effective"], "none")
                self.assertEqual(c["comments"][self.note]["effective"], "none")
        print("M11  整卡、公式、共享方法、图片批注设置并取消后重设，跨块筛选与封存数据一致。")

    def compare(self, v):
        for k in ("parts", "pages", "structure", "comments", "practice", "collect", "pending", "problems"):
            self.assertEqual(v[k], self.final[k], k)

    def old_versions(self):
        if os.name != "posix":
            with self.subTest(stage="oldreader"):
                self.skipTest("历史版本依赖 POSIX fcntl，须在 POSIX 端独立验收")
            return
        events, bad = self.d.events()
        self.assertFalse(bad)
        kinds = {e["t"] for e in events}
        self.assertTrue({"comment", "reply", "r2_start", "r2_attempt", "r2_close", "rt_verify",
                         "anchor", "collect"}.issubset(kinds), kinds)
        raw = self.d.log.read_bytes()
        read = ("import sys,json; sys.path.insert(0,sys.argv[1]); import mdnote_core as c; "
                "events,bad=c.Doc(sys.argv[2]).events(); assert not bad,bad; "
                "print(json.dumps(sorted(e['id'] for e in events)))")
        print("复合记录", len(events), sorted(kinds), "SHA-256", hashlib.sha256(raw).hexdigest())
        for tag in ("v1.2", "v1.3", "v1.4"):
            with self.subTest(tag=tag):
                code = oldreader.old_code(tag)
                self.assertIsNotNone(code, tag)
                folder = self.root / tag
                folder.mkdir()
                md, data = folder / self.d.path.name, folder / "data"
                shutil.copyfile(self.d.path, md)
                shutil.copyfile(self.d.log, folder / self.d.log.name)
                shutil.copytree(self.root / "images", folder / "images")
                with patch.dict(os.environ, MDNOTE_DATA=str(data)):
                    d = core.Doc(md)
                    shutil.copytree(self.d.home, d.home)
                    ids = subprocess.check_output([sys.executable, "-IB", "-c", read, str(code), str(md)],
                                                  cwd=code, timeout=30)
                    self.assertEqual(json.loads(ids), sorted(e["id"] for e in events))
                    self.assertFalse(oldreader.view(code, data, md)["problems"])
                    self.assertEqual(d.log.read_bytes(), raw)
                    rc, out = oldreader.run(code, data, "show", str(md), POINT)
                    self.assertEqual(rc, 0, out)
                    self.assertIn("$s+d$", out)
                    self.assertEqual(d.log.read_bytes(), raw)
                    self.assertEqual(md.read_bytes(), self.original_bytes)
                    v = ops.view(d)
                    self.compare(v)
                    self.check_state(d, v)
                    self.assertEqual(d.log.read_bytes(), raw)
                    self.assertEqual((folder / self.picture).read_bytes(), PNG)
                    print(tag, "原版 events、view、show 通过，坏行 0，正文与日志字节不变。新版重放一致。")

    def read_only(self):
        before = self.disk()
        with temporary_server(True):
            self.assertTrue(self.request("ping")["read_only"])
            for view in (self.view(), self.request("begin", {})["doc"]):
                self.compare(view)
                self.check_state(self.d, view)
            paths = (set(server.ACTIONS) - {"/api/begin"}) | {
                "/api/open", "/api/forget", "/api/tikz", "/api/export/reveal", "/api/poke",
                "/api/export", "/api/drafts", "/api/reveal", "/api/image"}
            for path in sorted(paths):
                route = path.removeprefix("/api/")
                body = {}
                if route == "image":
                    route += "?f=" + self.d.id
                    body = PNG
                elif route == "comment":
                    body = dict(unit=POINT, text="只读模式拒绝批注")
                elif route in ("open", "reveal", "export/reveal"):
                    body = b"!"  # 即使开关失效也不能调起系统界面。
                response = self.request(route, body, 501)
                self.assertIn("当前处于只读模式，已禁止修改", response["error"], path)
            self.compare(self.view())
        self.assertEqual(before, self.disk())
        print("P1  只读服务 GET 与 begin 一致，%d 条受限 POST 均返回 501，目录、文件与修改时间不变。" % len(paths))
        # 换一个只有登记信息的临时资料夹，模拟第一次只读打开同一文档。
        with patch.dict(os.environ, MDNOTE_DATA=str(self.root / "fresh")), temporary_server(True):
            d = core.Doc(self.d.path)
            core.remember(d)
            before = self.disk()
            self.assertEqual(self.request("begin", {})["doc"], self.view())
            self.assertFalse(d.acc_path.exists())
            self.assertFalse((d.home / core.MIRROR).exists())
            self.assertEqual(before, self.disk())
            print("P1  新资料夹首次只读查看也未创建认可版或镜像。")
