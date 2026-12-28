"""文件搬家、改名以后：本机以前的记录不能悄悄丢开，也不能接错、弄混、删掉。只用临时文件夹里自编的内容。"""
import http.client, json, os, socket, subprocess, sys, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mdnote_core as core, mdnote_ops as ops
from mdnote_core import Doc
from tests import oldreader
from tests.actions import approve_all
from tests.core_fixture import SHEET, Base

OTHER = "---\nformat: cheatsheet-v1\n---\n\n# 另一份\n\n## M · 别的\n\n### M-01 完全不同\n标签：必抄\n\n这里的内容和那一份一点也不一样。\n"


def tree(root: Path) -> dict:
    """文件夹里的每个文件：相对路径 → 内容。"""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class Moved(Base):
    def setUp(self):
        super().setUp()
        self.p, self.dir = self.d.path, self.d.path.parent           # 磁盘上真正的写法（临时文件夹的路径里有一层链接）
        self.root = self.dir.parent
        self.data = core.data_dir()
        self.old_home = self.d.home
        core.remember(self.d)                                        # 平时从页面或 mdnote open 打开，都会记下这个文件

    def use(self):
        """像平时那样用一阵：批注、改正文（留下旧版本）、AI 提建议、没保存的草稿。"""
        self.cid = self.comment("L-02", "每个量词都要变", "为什么？")
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束。", "结束了。"))
        self.sid = ops.suggest(self.d, "claude", "L-02", "先把 ¬ 写在最外面", "先把否定号写在最外面", "更好懂")["id"]
        ops.save_drafts(self.d, {"L-01": {"t": time.time() * 1000, "v": "写了一半"}})
        self.v()
        self.assertTrue(list((self.old_home / "versions").glob("*.md")))

    def move(self, to: Path, log: bool = True) -> Path:
        """在工具外面把文件（和旁边的批注文件）搬走、改名。"""
        to.parent.mkdir(parents=True, exist_ok=True)
        os.rename(self.p, to)
        if log and self.d.log.exists():
            os.rename(self.d.log, to.with_name(to.stem + core.LOG_SUFFIX))
        return to

    def kept(self, before: dict):
        """以前的每个文件，内容都还在（可以换了地方）。"""
        now = list(tree(self.data).values())
        for name, data in before.items():
            if not name.endswith(("files.json", "drafts.json")):         # 这两个会改写：一个换了编号，一个并进了新写的草稿
                self.assertIn(data, now, name + " 的内容不见了")

    # ---- (b) 认出来，先问，不悄悄从头开始

    def test_a_moved_file_is_not_silently_taken_as_new(self):
        self.use()
        before, acc = tree(self.data), self.d.accepted()
        os.rename(self.dir, self.dir.with_name("下学期"))        # 上面一层文件夹改了名：文件和批注文件原样跟着走
        new = self.dir.with_name("下学期") / self.p.name
        new.write_text(new.read_text(encoding="utf-8").replace("每个量词都要变。", "每个量词都要变！"), encoding="utf-8")      # 搬完又在别处改了一句
        d = Doc(new)
        self.assertNotEqual(d.id, self.d.id)
        st = ops.load(d)
        self.assertEqual(st["loose"], [{"id": self.d.id, "path": str(self.p)}])
        v = ops.view(d)
        self.assertEqual([n["kind"] for n in v["notes"]], ["moved"])
        self.assertEqual(len(v["comments"]), 1)
        self.assertFalse(d.home.exists(), "还没决定，本机什么都不该记")
        self.assertEqual(tree(self.data), before, "旧记录不该被动过")
        for f, a in ((ops.save, ("L-03", self.part("L-03", v)["hash"], "### L-03 另一条\n\n改了\n")), (ops.decide, (self.sid, True)), (ops.set_mode, (True,)),
                     (ops.set_mode, (False,)), (ops.delete, ("L-03",)), (ops.set_label, ("L-03", "必抄"))):
            self.assertEqual(self.raises("本机还没有这份文件以前的记录", f, d, *a).extra.get("code"), "loose")
        self.assertEqual(new.read_text(encoding="utf-8").count("每个量词都要变！"), 1)
        ops.add(d, "claude", "item", "L", "新条目", "内容。")       # AI 想加条目：先记着，没决定之前不写进正文
        self.assertNotIn("新条目", ops.view(d)["parts"][-1]["raw"] + new.read_text(encoding="utf-8"))
        ops.comment(d, "user", "L-03", "还能批注")                  # 批注写在文件旁边，照常能用
        self.assertEqual(len(ops.view(d)["comments"]), 2)
        self.assertFalse((d.home / "accepted.md").exists() or (d.home / ops.MIRROR).exists())
        self.assertEqual(tree(self.data), before)

        # 接上以后：认可的版本还是原来那份，所以搬家以后在别处改的那一句照样要问，而不是已经被悄悄收下
        ops.relink(d, self.d.id)
        self.assertEqual(d.accepted(), acc)
        self.kept(before)
        self.assertNotIn("新条目", new.read_text(encoding="utf-8"))
        approve_all(d)
        v = ops.view(d)
        self.assertEqual([(p["kind"], p["key"]) for p in v["pending"]], [("changed", "L-02")])
        self.assertIn("每个量词都要变。", self.part("L-02", v)["raw"])
        self.assertEqual(v["notes"], [])
        self.assertIn("新条目", new.read_text(encoding="utf-8"))    # 现在 AI 的条目才写进去

    def test_first_use_is_not_disturbed(self):
        """没有旧记录可接的时候，和以前一样直接开始。"""
        p = self.dir / "新的.md"
        p.write_text(OTHER, encoding="utf-8")
        d = Doc(p)
        ops.suggest(d, "claude", "M-01", "一点也不一样", "完全不一样", "顺口")     # 只有 AI 用命令行写过：是第一次用
        ops.begin(d)
        st = ops.load(d)
        self.assertIsNone(st["loose"])
        self.assertEqual(d.accepted(), OTHER)
        q = self.dir / "普通.md"                                    # 没开「先同意再改」的普通 MD
        q.write_text("# 标题\n\n一段话。\n", encoding="utf-8")
        self.assertIsNone(ops.load(Doc(q))["loose"])
        ops.comment(Doc(q), "user", "标题", "一条批注")
        self.assertEqual((ops.load(Doc(q))["loose"], ops.view(Doc(q))["notes"]), (None, []))

    def test_page_history_without_local_records_asks_first(self):
        """旁边的批注文件里有页面写下的记录，本机却没有这份文件的记录（换了电脑、记录文件夹没了，或者旧路径认不出来）。"""
        self.use()
        new = self.move(self.dir / "换了名字.md")
        os.rename(self.data / "files.json", self.data / "files.json.bak")      # 让它认不出旧路径
        d = Doc(new)
        v = ops.view(d)
        self.assertEqual((ops.load(d)["loose"], v["notes"]), ([], [{"kind": "moved", "from": []}]))
        self.assertFalse(d.home.exists())
        self.raises("本机还没有这份文件以前的记录", ops.save, d, "L-03", self.part("L-03", v)["hash"], "### L-03 另一条\n\nx\n")
        self.raises("接不上", ops.relink, d, self.d.id)             # 页面只能接它自己认出来的那一份
        ops.start_here(d)                                           # 「就从现在这一版开始」
        v = ops.view(d)
        self.assertEqual((v["notes"], v["pending"], d.accepted()), ([], [], new.read_text(encoding="utf-8")))
        self.assertEqual(len(v["comments"]), 1)
        ops.save(d, "L-03", self.part("L-03", v)["hash"], "### L-03 另一条\n\n又能改了\n")
        self.raises("已经处理过了", ops.start_here, d)
        self.assertTrue((self.old_home / "accepted.md").exists(), "旧记录留在原处，没有删")

    # ---- (a) mdnote moved

    def test_moved_carries_the_records_over(self):
        self.use()
        before, acc = tree(self.data), self.d.accepted()
        old_files = {n: b for n, b in tree(self.old_home).items()}
        new = self.move(self.root / "别处" / "新 名字.md")
        d = Doc(new)
        ops.save_drafts(d, {"L-02": {"t": time.time() * 1000, "v": "还没决定时写的"}})      # 没决定之前在新位置写的草稿
        r = ops.moved(str(self.p), str(new))
        self.assertEqual((r["from"], r["to"], r["accepted"], r["notes"]), (str(self.p), str(new), True, []))
        self.assertGreaterEqual(r["versions"], 1)
        self.assertFalse(self.old_home.exists())
        now = tree(d.home)
        for n, b in old_files.items():
            if n != "drafts.json":
                self.assertEqual(now[n], b, n)
        self.assertEqual({k: x["v"] for k, x in json.loads(now["drafts.json"]).items()}, {"L-01": "写了一半", "L-02": "还没决定时写的"})
        self.assertEqual(json.loads(now["moved.jsonl"])["from"], str(self.p))
        files = core.known()
        self.assertEqual((self.d.id in files, files[d.id]["path"]), (False, str(new)))
        self.kept(before)
        st = ops.load(d)
        self.assertIsNone(st["loose"])
        v = ops.view(d)
        self.assertEqual((d.accepted(), v["pending"], v["notes"], len(v["suggestions"])), (acc, [], [], 1))
        c = v["comments"][0]
        self.assertEqual(self.part("L-02", v)["raw"][c["pos"]["s"]:c["pos"]["e"]], "每个量词都要变")
        ops.decide(d, self.sid, True)                               # 照常往下用
        self.assertIn("先把否定号写在最外面", new.read_text(encoding="utf-8"))
        self.assertGreater(len(list((d.home / "versions").glob("*.md"))), r["versions"])
        self.raises("旧路径在本机没有记录", ops.moved, str(self.p), str(new))      # 再接一次：没有可接的了

    def test_moved_refuses_rather_than_guess(self):
        self.use()
        new = self.root / "别处" / "新名字.md"
        self.raises("新路径上找不到这个文件", ops.moved, str(self.p), str(new))
        self.raises("旧路径上的文件还在", ops.moved, str(self.p), str(self.dir / "副本.md") if (self.dir / "副本.md").write_text(SHEET, encoding="utf-8") else "")
        self.raises("两个路径是同一个文件", ops.moved, str(self.p), str(self.p))
        self.raises("都要写到 .md 文件", ops.moved, str(self.dir), str(self.dir))
        self.move(new)
        before = tree(self.data)
        e = self.raises("旧路径在本机没有记录", ops.moved, str(self.dir / "记错了.md"), str(new))
        self.assertIn(str(self.p), str(e), "要说出本机记着、现在找不到的是哪个文件")
        other = new.with_name("另一份.md")                           # 路径写错：新路径上是另一份笔记
        other.write_text(OTHER, encoding="utf-8")
        self.raises("对不上", ops.moved, str(self.p), str(other))
        self.assertEqual(tree(self.data), before, "拒绝的时候什么都不该变")
        self.assertTrue(self.old_home.is_dir())

    def test_new_place_with_its_own_records_is_never_overwritten(self):
        self.use()
        new = self.move(self.root / "别处" / "新名字.md", log=False)
        d = Doc(new)                                                 # 没有批注文件跟过来，也认不出来（比如当时就点了从头开始）：新位置有了自己的记录
        ops.start_here(d) if ops.load(d)["loose"] is not None else None
        p = self.part("L-03", ops.view(d))
        ops.save(d, "L-03", p["hash"], p["raw"].replace("结束了。", "新位置上改的。"))
        mine, before = tree(d.home), tree(self.data)
        self.assertIn("accepted.md", mine)
        e = self.raises("新位置已经有自己的记录", ops.moved, str(self.p), str(new))
        self.assertIn("--aside", str(e))
        self.assertEqual(tree(self.data), before)
        r = ops.moved(str(self.p), str(new), aside=True)             # 明说要用旧的：新位置原有的改名留在旁边
        side = [x for x in (self.data / "docs").iterdir() if x.name.startswith(d.id + ".aside-")]
        self.assertEqual(len(side), 1)
        self.assertEqual(tree(side[0]), mine)
        self.assertIn(str(side[0]), "".join(r["notes"]))
        self.kept(before)
        v = ops.view(d)
        self.assertEqual([(q["kind"], q["key"]) for q in v["pending"]], [("changed", "L-03")], "新位置上改过的那一句，对旧记录来说是没认可过的改动，要问")

    def test_sidecar_left_behind_or_still_under_the_old_name(self):
        self.use()
        new = self.move(self.dir / "改了名.md", log=False)            # 只改了 MD 的名字，批注文件还叫旧名字
        d = Doc(new)
        self.assertEqual(ops.load(d)["loose"], [{"id": self.d.id, "path": str(self.p)}], "没有批注文件，靠正文也认得出来")
        r = ops.moved(str(self.p), str(new))
        self.assertIn("还叫旧名字", "".join(r["notes"]))
        self.assertIn(d.log.name, "".join(r["notes"]))
        v = ops.view(d)
        self.assertEqual([n["kind"] for n in v["notes"]], ["lost"], "本机留着的那一份批注还在，可以补回来")
        self.assertTrue(self.d.log.exists(), "旧名字的批注文件没有被动")

    def rewrite(self, f: Path):
        """搬完以后在别处把大半的内容都改了（八段里改了六段）。"""
        t = f.read_text(encoding="utf-8")
        for a, b in (("先把 ¬ 写在最外面", "先把否定号放外面"), ("写成 FOL。", "写成一阶逻辑。"), ("> 先翻量词", "> 第一步翻量词"), ("否定 ∀", "否定全称"),
                     ("# Test Cheat Sheet", "# Test Cheat Sheet 2"), ("## L · Logic", "## L · Logik")):
            self.assertIn(a, t)
            t = t.replace(a, b)
        f.write_text(t, encoding="utf-8")

    def page_only(self):
        """只在页面里改过一句、一条批注都没写的文件：靠批注编号认不出来，只能比内容。"""
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束。", "结束了。"))
        self.assertFalse(self.d.log.exists())
        return tree(self.data), self.d.accepted()

    def test_moved_then_changed_a_lot_is_asked_not_taken_as_new(self):
        """搬到别的文件夹（文件名没变），又在别处改掉了大半：内容对不上，可也不能不问一声就把改过的算成认可的版本。"""
        before, acc = self.page_only()
        new = self.move(self.root / "别处" / self.p.name)
        self.rewrite(new)
        d = Doc(new)
        cand = {"id": self.d.id, "path": str(self.p), "unsure": True}
        self.assertEqual(ops.load(d)["loose"], [cand])
        self.assertEqual(ops.view(d)["notes"], [{"kind": "moved", "from": [cand]}])
        self.assertFalse(d.home.exists(), "拿不准的时候也先不记：改过的内容不能悄悄变成认可的版本")
        self.raises("本机还没有这份文件以前的记录", ops.save, d, "L-03", self.part("L-03", ops.view(d))["hash"], "### L-03 另一条\n\nx\n")
        self.raises("接不上", ops.relink, d, self.d.id)             # 拿不准的，页面不替用户接
        e = self.raises("对不上", ops.moved, str(self.p), str(new))
        for word in ("Test Cheat Sheet 2", "「Test Cheat Sheet」", "--changed", "只有 2 段"):
            self.assertIn(word, str(e))
        self.raises("对不上", ops.moved, str(self.p), str(new), True)      # --aside 管的是另一件事
        self.assertEqual(tree(self.data), before, "拒绝的时候什么都不该变")
        rc, out = self.cli("todo", str(new))
        self.assertEqual(rc, 0, out)
        self.assertIn("mdnote moved --changed", out)
        self.assertIn(str(self.p), out)
        r = ops.moved(str(self.p), str(new), changed=True)           # 用户明说了是同一份
        self.assertIn("内容对不上，照你说的接上了", "".join(r["notes"]))
        self.assertEqual((d.accepted(), r["accepted"], r["thin"]), (acc, True, False))
        self.kept(before)
        v = ops.view(d)
        self.assertEqual(v["notes"], [])
        self.assertTrue(v["danger"] or len(v["pending"]) >= 5, "接上以后，搬家以后改掉的那些，页面要拿出来问")
        self.assertIn("先把 ¬ 写在最外面", self.part("L-02", v)["raw"], "页面显示的还是以前认可的那一版")

    def test_renamed_and_changed_a_lot_can_still_be_linked_by_hand(self):
        """认不出来的那一种（文件名也改了，内容又改掉了大半，一条批注都没有）：页面当它是新文件。记录还在旧路径名下，命令接得回来，一样不丢。"""
        before, acc = self.page_only()
        new = self.move(self.dir / "换了名字.md")
        self.rewrite(new)
        d = Doc(new)
        ops.begin(d)
        self.assertEqual((ops.load(d)["loose"], ops.view(d)["notes"]), (None, []))
        mine = d.accepted()
        self.assertEqual(mine, new.read_text(encoding="utf-8"))
        self.assertEqual({n: b for n, b in tree(self.data).items() if n.startswith(f"docs/{self.d.id}/")}, {n: b for n, b in before.items() if n.startswith(f"docs/{self.d.id}/")}, "旧记录原样留在旧路径名下")
        self.raises("对不上", ops.moved, str(self.p), str(new), True)
        e = self.raises("新位置已经有自己的记录", ops.moved, str(self.p), str(new), changed=True)
        self.assertIn("--aside", str(e))
        r = ops.moved(str(self.p), str(new), aside=True, changed=True)
        self.assertEqual(d.accepted(), acc)
        side = [x for x in (self.data / "docs").iterdir() if x.name.startswith(d.id + ".aside-")]
        self.assertEqual((len(side), (side[0] / "accepted.md").read_text(encoding="utf-8")), (1, mine))
        self.kept(before)
        v = ops.view(d)
        self.assertTrue(v["danger"] or len(v["pending"]) >= 5)

    def test_unsaved_words_on_both_sides_are_both_kept(self):
        """旧记录里有没保存的字；接上以前，在新位置的同一个地方又写了别的，或者打开又放弃了。接上以后一个字都不能少。"""
        self.use()
        t0 = time.time() * 1000 - 60000
        early = {"text": "### L-01 公式表\n\n搬家以前没保存的一大段字", "raw": "### L-01 公式表", "base": "abc"}
        ops.save_drafts(self.d, {"p:L-01": {"t": t0, "v": early}, "r:" + self.cid: {"t": t0, "v": {"text": "以前写了一半的回复"}}, "p:L-03": {"t": t0, "v": {"text": "只有旧记录里有"}}})
        new = self.move(self.root / "别处" / "新名字.md")
        d, t1 = Doc(new), time.time() * 1000
        late = {"text": "### L-01 公式表\n\n新位置上随手写的", "raw": "### L-01 公式表", "base": "abc"}
        ops.save_drafts(d, {"p:L-01": {"t": t1, "v": late}, "r:" + self.cid: {"t": t1, "v": None},      # 回复那里：打开，又点了放弃
                            "p:L-02": {"t": t1, "v": {"text": "只有新位置上有"}}})
        ops.relink(d, self.d.id)
        got = ops.view(d)["drafts"]
        self.assertEqual(got["p:L-01"]["v"], late, "后写的留在原处")
        old = [k for k in got if k.startswith(ops.OLD_DRAFT)]
        self.assertEqual((len(old), old[0].endswith(":p:L-01"), got[old[0]]["v"]), (1, True, early), "先写的换个名字留着")
        self.assertEqual(got["r:" + self.cid]["v"], {"text": "以前写了一半的回复"}, "在新位置上放弃的，不是旧记录里的这一份")
        self.assertGreater(got["r:" + self.cid]["t"], t1, "时间要比那次放弃晚，页面才会再显示它")
        self.assertEqual((got["p:L-03"]["v"], got["p:L-02"]["v"]), ({"text": "只有旧记录里有"}, {"text": "只有新位置上有"}))
        self.assertGreaterEqual(got[old[0]]["t"], t1)
        ops.save_drafts(d, {"p:L-01": {"t": time.time() * 1000, "v": None}})      # 之后页面照常用：放弃原处的那一份，换了名字的那份不受影响
        self.assertEqual(ops.view(d)["drafts"][old[0]]["v"], early)
        code = oldreader.old_code()                                  # 退回 1.2 以后：换了名字的那份它不认识，可也不会弄丢
        if code:
            prog = ("import sys, json; sys.path.insert(0, sys.argv[1]); import mdnote_ops as ops; from mdnote_core import Doc; d = Doc(sys.argv[2]); "
                    "ops.save_drafts(d, {'p:L-02': {'t': 9e15, 'v': {'text': '1.2 写的'}}}); print(json.dumps(ops.view(d)['drafts']))")
            r = subprocess.run([sys.executable, "-c", prog, str(code), str(new)], capture_output=True, text=True, timeout=60,
                               env={**os.environ, "MDNOTE_DATA": str(self.data), "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(r.returncode, 0, r.stderr)
            seen = json.loads(r.stdout)
            self.assertEqual((seen[old[0]]["v"], seen["p:L-02"]["v"]), (early, {"text": "1.2 写的"}))

    def test_moved_says_when_both_sides_had_unsaved_words(self):
        self.use()
        ops.save_drafts(self.d, {"p:L-01": {"t": 1000, "v": {"text": "搬家以前没保存的"}}})
        new = self.move(self.root / "别处" / "新名字.md")
        ops.save_drafts(Doc(new), {"p:L-01": {"t": 2000, "v": {"text": "新位置上写的"}}})
        rc, out = self.cli("moved", str(self.p), str(new))
        self.assertEqual(rc, 0, out)
        self.assertIn("两份都留着", out)
        both = json.dumps(core.read_json(Doc(new).home / "drafts.json", {}), ensure_ascii=False)
        self.assertIn("搬家以前没保存的", both)
        self.assertIn("新位置上写的", both)

    def test_removed_from_the_list_before_paths_were_kept(self):
        """README 写明的一种认不出来：没有批注，1.2 的时候就从「最近打开」里移出去了（那时不记旧路径）。不问；旧记录用 --aside 接得回来，什么都不丢。"""
        p = self.part("L-03")
        ops.save(self.d, "L-03", p["hash"], p["raw"].replace("结束。", "结束了。"))
        n = len(list((self.old_home / "versions").glob("*.md")))
        files = core.read_json(self.data / "files.json", {})
        files.pop(self.d.id)                                         # 1.2 的「移出去」：只从 files.json 里去掉，别的什么都不记
        core.write_json(self.data / "files.json", files)
        before = tree(self.data)
        new = self.move(self.root / "别处" / "改了名.md")
        d = Doc(new)
        ops.begin(d)
        self.assertIsNone(ops.load(d)["loose"])
        self.assertIn("新位置已经有自己的记录", str(self.raises("--aside", ops.moved, str(self.p), str(new))))
        r = ops.moved(str(self.p), str(new), aside=True)
        self.assertEqual((r["versions"], r["accepted"]), (n, True))
        self.kept(before)

    def test_a_stop_on_the_way(self):
        """A 搬到 B，在 B 没决定、只写了几个字，又搬到 C。先接 B 再接 A：两步都要走得通，B 上写的字并进来。"""
        self.use()
        acc = self.d.accepted()
        b = self.move(self.root / "B" / "b.md")
        db = Doc(b)
        core.remember(db)
        self.assertEqual(ops.load(db)["loose"], [{"id": self.d.id, "path": str(self.p)}])
        ops.save_drafts(db, {"p:L-02": {"t": time.time() * 1000, "v": {"text": "在 B 写的草稿"}}})
        self.assertEqual(sorted(x.name for x in db.home.iterdir()), ["drafts.json"])
        c = self.root / "C" / "c.md"
        c.parent.mkdir()
        os.rename(b, c)
        os.rename(db.log, c.with_name("c" + core.LOG_SUFFIX))
        dc = Doc(c)
        rc, out = self.cli("moved", str(b), str(c))
        self.assertEqual(rc, 0, out)
        self.assertIn("只有没保存的草稿", out, "要说清楚：接过来的只是草稿，没有认可的版本")
        self.assertNotIn("接上了", out)
        self.assertIn(str(self.p), out, "本机还留着真正的旧记录，要说出来")
        self.assertEqual(ops.load(dc)["loose"], [{"id": self.d.id, "path": str(self.p)}], "页面照样问")
        ops.relink(dc, self.d.id)                                   # 页面上的按钮现在走得通（以前会被 moved.jsonl 挡住）
        self.assertEqual((dc.accepted(), ops.load(dc)["loose"]), (acc, None))
        got = ops.view(dc)["drafts"]
        self.assertEqual((got["p:L-02"]["v"], got["L-01"]["v"]), ({"text": "在 B 写的草稿"}, "写了一半"))
        self.assertEqual(len(ops.view(dc)["comments"]), 1)

    @unittest.skipUnless(os.path.exists(str(ROOT / "MDNOTE.PY")), "这个磁盘区分大小写")
    def test_only_the_case_changed(self):
        self.use()
        acc = self.d.accepted()
        new = self.p.with_name("test_cheatsheet.md")
        os.rename(self.p, new)
        d = Doc(self.p)                                              # 照旧的写法打开，拿到的是磁盘上现在的写法
        self.assertEqual((d.path, d.id != self.d.id), (new, True))
        self.assertEqual(ops.load(d)["loose"], [{"id": self.d.id, "path": str(self.p)}])
        ops.moved(str(self.p), str(new))
        self.assertEqual((d.accepted(), ops.load(d)["loose"], len(ops.view(d)["comments"])), (acc, None, 1))

    def test_removed_from_the_recent_list_is_still_recognised(self):
        self.use()
        ops.forget(self.d.id)                                       # 用户先把「找不到了」的那一行从最近打开里移出去
        self.assertNotIn(self.d.id, core.known())
        ops.forget(self.d.id)
        ops.forget(None)
        new = self.move(self.root / "别处" / "新名字.md")
        d = Doc(new)
        self.assertEqual(ops.load(d)["loose"], [{"id": self.d.id, "path": str(self.p)}])
        typed = str(self.p).replace("Test_CheatSheet", "test_cheatsheet")      # 旧路径的大小写记得不准，也找得到
        self.assertTrue(ops.moved(typed, str(new))["accepted"])
        self.assertEqual((ops.load(d)["loose"], len(ops.view(d)["comments"])), (None, 1))

    def test_through_the_server(self):
        self.use()
        new = self.move(self.root / "别处" / "新名字.md")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {**os.environ, "MDNOTE_DATA": str(self.data), "MDNOTE_OPEN_DRYRUN": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        srv = subprocess.Popen([sys.executable, str(ROOT / "mdnote.py"), "serve", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (srv.terminate(), srv.wait(10)))

        def call(path, body=None):
            for _ in range(60):
                try:
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    h = {"X-Mdnote-Token": (self.data / "token").read_text().strip(), "Content-Type": "application/json"} if body is not None else {}
                    c.request("POST" if body is not None else "GET", path, json.dumps(body).encode() if body is not None else None, h)
                    r = c.getresponse()
                    out = r.status, json.loads(r.read())
                    c.close()
                    return out
                except OSError:
                    c.close()
                    time.sleep(0.1)
            self.fail("服务没有起来")
        self.assertEqual(call("/api/ping")[1]["version"], core.VERSION)
        i = call("/api/open", {"path": str(new)})[1]["id"]
        doc = call(f"/api/doc?f={i}")[1]["doc"]
        self.assertEqual(doc["notes"], [{"kind": "moved", "from": [{"id": self.d.id, "path": str(self.p)}]}])
        rev = call(f"/api/rev?f={i}")[1]
        self.assertEqual((rev["version"], rev["release"]), (core.VERSION, ""), "页面靠这两项知道工具换没换过")
        st, r = call("/api/label", {"f": i, "unit": "L-03", "value": "必抄"})
        self.assertEqual((st, r["ok"], r["code"]), (409, False, "loose"))
        st, r = call("/api/moved", {"f": i, "from": "0" * 12})
        self.assertEqual((st, r["code"]), (409, "done"))
        st, r = call("/api/moved", {"f": i, "from": self.d.id})
        self.assertEqual((st, r["ok"], r["doc"]["notes"]), (200, True, []), "接上以后，回来的就是新的页面数据")
        self.assertNotEqual(call(f"/api/rev?f={i}")[1]["rev"], rev["rev"], "接上以后页面要知道该重新读了")
        self.assertEqual(call(f"/api/doc?f={i}")[1]["doc"]["notes"], [])
        self.assertEqual(call("/api/label", {"f": i, "unit": "L-03", "value": "必抄"})[0], 200)
        self.assertEqual(call("/api/fresh", {"f": i})[0], 409)
        self.assertEqual(call("/api/forget", {"f": i}), (200, {"ok": True}))
        self.assertEqual(json.loads((self.data / ops.GONE).read_text(encoding="utf-8"))["path"], str(new))
        self.assertEqual(oct((self.data / ops.GONE).stat().st_mode & 0o777), "0o600")

    # ---- 命令行，和旧版本

    def cli(self, *a, wrap=(), inp=""):
        env = {**os.environ, "MDNOTE_DATA": str(self.data), "MDNOTE_BY": "", "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([*wrap, sys.executable, str(ROOT / "mdnote.py"), *a], input=inp, capture_output=True, text=True, env=env, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def test_in_a_sandbox(self):
        """AI 的沙盒里写不了（有的连读也读不了）本机的记录：说清楚，什么都不动，也不乱提醒。"""
        self.use()
        new = self.move(self.root / "别处" / "新名字.md")
        before = tree(self.data)
        box = lambda rules: ("/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)" + rules)
        ro = box(f'(deny file-write*)(allow file-write* (subpath "{new.parent}") (literal "/dev/null"))')
        rc, out = self.cli("moved", str(self.p), str(new), wrap=ro)
        self.assertEqual(rc, 1, out)
        self.assertIn("没有接上", out)
        self.assertIn("沙盒", out)
        self.assertNotIn("Traceback", out)
        rc, out = self.cli("todo", str(new), wrap=ro)                # 读得到：照样提醒
        self.assertEqual(rc, 0, out)
        self.assertIn("mdnote moved", out)
        real = os.path.realpath(self.data)
        blind = box(f'(deny file-read* (subpath "{real}"))(deny file-write* (subpath "{real}"))')
        for a in (("todo", str(new)), ("show", str(new), "L-02"), ("check", str(new))):
            rc, out = self.cli(*a, wrap=blind)                       # 读不到：不知道有没有记录，就不说「本机没有记录」
            self.assertEqual(rc, 0, (a, out))
            self.assertNotIn("mdnote moved", out)
            self.assertNotIn("Traceback", out)
        self.assertEqual(tree(self.data), before)
        rc, out = self.cli("suggest", "--by", "codex", str(new), "L-03", "--why", "x", wrap=blind, inp="<<<<<<< 原文\n结束了。\n=======\n完了。\n>>>>>>> 改成\n")
        self.assertEqual(rc, 0, out)                                 # AI 的命令照常能用：建议写在文件旁边
        self.assertEqual(tree(self.data), before)

    def test_command_line(self):
        self.use()
        new = self.move(self.root / "别处" / "新名字.md")
        rc, out = self.cli("todo", str(new))
        self.assertEqual(rc, 0, out)
        self.assertIn("mdnote moved", out)
        self.assertIn(str(self.p), out)
        self.assertFalse(Doc(new).home.exists(), "只是看一眼，不该留下记录")
        rc, out = self.cli("moved", str(self.dir / "记错了.md"), str(new))
        self.assertEqual(rc, 1, out)
        self.assertIn("旧路径在本机没有记录", out)
        rc, out = self.cli("moved", str(self.p), str(new))
        self.assertEqual(rc, 0, out)
        self.assertIn("接上了", out)
        self.assertIn("什么都没有删", out)
        rc, out = self.cli("todo", str(new))
        self.assertEqual(rc, 0, out)
        self.assertNotIn("mdnote moved", out)
        self.assertIn("为什么？", out)
        code = oldreader.old_code()                                  # 接过来的记录，1.2 版照样读得了
        if code:
            rc, out = oldreader.run(code, self.data, "todo", str(new))
            self.assertEqual(rc, 0, out)
            self.assertIn("为什么？", out)
            rc, out = oldreader.run(code, self.data, "status", "--json")
            self.assertEqual(rc, 0, out)
            self.assertEqual([x["id"] for x in json.loads(out)["items"]], [Doc(new).id])


if __name__ == "__main__":
    unittest.main()
