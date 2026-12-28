"""导出的内容、排版引擎、筛选、选项及标记。"""
import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdnote_core as core
import mdnote_export as ex
import mdnote_ops as ops
import mdnote_tikz as tikz
from mdnote_core import NoteError
from tests.export_fixture import (
    Base, HAS_JSC, HAS_NODE, HAS_TEX, Probe, ROOT, Tree, WHEN, body, marked, png,
)


class Samples(Base):
    def test_one_file_that_stands_alone(self):
        for name, title in (("sample.md", "Test Cheat Sheet"), ("sample5.md", "Test Sheet"), ("plain.md", "普通的笔记")):
            with self.subTest(name):
                page = self.page(name)
                p = Probe(page)
                self.assertTrue(page.startswith("<!DOCTYPE html>\n<html lang=\"zh-Hans\">"))
                self.assertEqual((p.tags.count("style"), p.tags.count("script"), p.tags.count("link"), p.tags.count("button")), (1, 0, 0, 0))
                self.assertIn(("meta", "content", ex.CSP), p.attrs)
                self.assertIn("default-src 'none'", ex.CSP)
                self.assertIn(f"<title>{name[:-3]}</title>", page)
                self.assertIn(f'<p class="stamp"><b>{name}</b> · 2026-01-02 03:04 导出 · MD 批注 {core.VERSION} · ', page)
                self.assertIn("不含批注</p>", page)
                self.assertIn(f"<span>{title}</span></h1>", page)
                self.assertEqual(ex.audit(page), [])
                # 样式和字体都在文件里；页面才用的地址、位置一个都没带出来
                self.assertIn("url(data:font/woff2;base64,", page)
                self.assertNotRegex(page, r"url\((?!data:font/woff2;base64,|#t\d+-)")
                self.assertNotRegex(page, r"/img\?|/static/|/tikz/|127\.0\.0\.1|localhost")
                self.assertFalse([a for a in p.attrs if a[1].startswith("data-") or a[1].startswith("on")], "不该有 data- 和事件属性")
                self.assertTrue(set(p.of("src")) <= {s for s in p.of("src") if s.startswith("data:image/")})
                # 目录和文内链接都指得到
                hrefs = [h for h in p.of("href")]
                self.assertTrue(hrefs and all(h[1:] in p.ids for h in hrefs if h.startswith("#")), hrefs)
                self.assertIn('<nav class="toc"><p class="toch">目录</p><a class="t0" href="#sec-', page)
                self.assertIn('class="katex"', page)
                self.assertNotIn("\x00", page)
                t = Tree(page)
                self.assertEqual((t.bad, t.stack), ([], []), "标签要一个对一个")

    def test_styles_come_in_the_same_order_as_on_the_page(self):
        """页面先装公式的样式、再装自己的（自己的把公式的字号改小了一点）。导出的文件里也得是这个先后，公式才和页面上一样大。"""
        index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("katex/katex.min.css"), index.index("app.css"))
        page = self.page("sample.md")
        css = page[page.index("<style>"):page.index("</style>")]
        katex, app, own = css.index(".katex{"), css.index(".katex { font-size: 1.1em;"), css.index("body.x {")
        self.assertTrue(0 < katex < app < own, (katex, app, own))

    def test_sheet_parts(self):
        page = self.page("sample.md")
        self.assertIn('<h3><span>L-01 量词的否定</span></h3><span class="chip l-0">必抄</span>', page)      # 标签是一小块字，不是按钮
        self.assertIn('<td class="lc"><span class="chip l-0 weak">必抄</span></td>', page)                # 这一行没写，跟着条目
        self.assertIn('<td class="lc"><span class="chip l-2">可删</span></td>', page)
        self.assertIn('<div class="exs"><p class="exh">例题 2 道</p><div class="exb"><section class="pt lv4"', page)
        self.assertEqual(len(re.findall(r'<details class="pt lv5 fo" id="sec-\d+"><summary class="hd"><h5><span>解答</span></h5></summary>', page)), 2)
        self.assertNotIn("<details open", page)
        self.assertNotIn("format: cheatsheet", page, "文件开头的信息不放进去")
        self.assertNotIn("标签：", body(page), "「标签：」那一行画成了一小块字")
        deep = self.page("sample5.md")
        self.assertIn('<article id="doc"><div class="deep">', deep)
        self.assertRegex(deep, r'<a href="#sec-\d+"><span>D5</span></a>')                                 # [D5](#D5) 指到题型
        self.assertRegex(deep, r'<a class="t1" href="#sec-\d+"><b>D5</b><span><span>英文句子写成 FOL</span></span></a>')
        self.assertNotRegex(deep, r'<a class="t\d" href="#sec-\d+">(<b>[^<]*</b>)?<span><span>(知识点|量词的否定)', "目录只列模块和题型")
        self.assertIn("解答收着，点标题展开", deep)

    def test_control_characters_in_headings(self):
        """从 PDF 粘来的标题里会夹着看不见的控制字符，U+0001、U+0002 正好是排版时放的记号：架子、收着的解答、标记都要照旧。"""
        p = self.dir / "ctrl.md"
        text = "# S\n\n## L · 甲\n\n### L-01 一\n标签：必抄\n\n正文\n\n#### L-01e1 例\n\n问\n\n##### 解答 A\x02B\n\n藏着的话\n\n## 第\x01二\x02节\n\n要标的字\n"
        p.write_text(text, encoding="utf-8")
        d = core.Doc(p)
        part = next(x for x in ops.load(d)["parts"] if "要标的字" in x["raw"])
        at = part["raw"].index("要标")
        ops.comment(d, "user", part["key"], "", at, at + 2, mark=True)
        page = ex.build(d, {"marks": True}, WHEN)["html"]
        t = Tree(page, "藏着的话")
        self.assertEqual((t.bad, t.stack), ([], []))
        self.assertTrue(any(x.startswith("details") for x in t.where["藏着的话"]), t.where)
        self.assertEqual(marked(page), ["要标"])
        q = Probe(page)
        self.assertLessEqual({h[1:] for h in q.of("href")}, q.ids, "目录里的每一条都点得到")
        self.assertNotIn('">', "".join(q.text))
        p.write_text(text.replace("\x01", "").replace("\x02", ""), encoding="utf-8")
        self.assertEqual(body(ex.build(d, {}, WHEN)["html"]).replace("ctrl", ""), body(re.sub(r"</?mark[^>]*>", "", page)).replace("带着我做的标记，不含批注", "不含批注").replace("ctrl", ""))

    def test_plain_document(self):
        page = self.page("plain.md")
        self.assertRegex(page, r'<a href="#sec-\d+"><span>第二节</span></a>')
        self.assertIn('<a href="https://example.org/a" rel="noopener noreferrer"><span>网站</span></a>', page)
        self.assertNotIn("<details", body(page), "不是小抄：叫「解答」的小节不收")
        self.assertNotIn("解答收着", body(page))
        self.assertNotIn("chip", body(page))
        with self.assertRaises(NoteError):
            self.page("plain.md", only="必抄")

    def test_fonts_only_the_ones_used(self):
        fam = lambda page: set(re.findall(r"@font-face\{[^}]*?font-family:(KaTeX_\w+)", page))
        self.assertEqual(fam(self.page("sample.md")), {"KaTeX_Main", "KaTeX_Math"})
        p = self.dir / "fonts.md"
        p.write_text("# 字体\n\n$\\mathfrak{g}\\quad\\mathbb{R}\\quad\\mathcal{L}\\quad\\sum_{i=1}^{n}\\Big(x\\Big)$\n", encoding="utf-8")
        got = fam(self.page("fonts.md"))
        self.assertTrue({"KaTeX_Main", "KaTeX_Math", "KaTeX_Fraktur", "KaTeX_AMS", "KaTeX_Caligraphic", "KaTeX_Size1", "KaTeX_Size2"} <= got, got)
        self.assertNotIn("KaTeX_Typewriter", got)
        p.write_text("# 没有公式\n\n只有字。\n", encoding="utf-8")
        page = self.page("fonts.md")
        self.assertEqual(fam(page), set())
        self.assertNotIn("mathnormal", page, "没有公式：公式的样式也不带")
        self.assertLess(len(page), 120_000)

    @unittest.skipUnless(HAS_TEX, "这台机器没有 XeLaTeX 或 pdftocairo")
    def test_tikz_is_inline_svg(self):
        page = self.page("sample.md")
        m = re.search(r'<figure class="tikz"><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="[\d.]+pt" height="[\d.]+pt" viewBox="[\d. ]+">(.*?)</svg></figure>', page, re.S)
        self.assertTrue(m, "图应该直接画在文件里")
        self.assertRegex(m[1], r'<use xlink:href="#t1-[\w-]+"')
        self.assertRegex(m[1], r'id="t1-[\w-]+"')
        self.assertNotIn("正在画图", page)
        self.assertNotIn("<img", m[0])

    def test_tikz_that_fails_shows_its_code(self):
        p = self.dir / "fig.md"
        p.write_text("# 图\n\n```tikz\n\\node {甲 <b>}; \\undefinedcommandfortest\n```\n", encoding="utf-8")
        with mock.patch.object(ex, "draw", return_value=("bad", "LaTeX 报错：Undefined control sequence")):
            r = ex.build(self.doc("fig.md"), {}, WHEN)
        self.assertIn('<figure class="tikz"><p class="def">这张图没有画出来（LaTeX 报错：Undefined control sequence），下面是它的代码。</p><pre>\\node {甲 &lt;b&gt;}; \\undefinedcommandfortest\n</pre></figure>', r["html"])
        self.assertEqual(r["notes"], ["有 1 张图没有画出来，文件里放的是它的代码"])
        with mock.patch.object(tikz, "svg", side_effect=OSError(30, "Read-only file system")):      # 沙盒里缓存写不了：也只是这张图没画出来
            self.assertIn("图存不下来：Read-only file system", ex.build(self.doc("fig.md"), {}, WHEN)["html"])

    @unittest.skipUnless(HAS_TEX and os.path.exists("/usr/bin/sandbox-exec"), "没有 XeLaTeX")
    def test_a_figure_cannot_read_temporary_files(self):
        """图里的 LaTeX 读不到用户的临时文件夹和系统日志；它自己的那个临时文件夹里的照样读得到，中文也照样画。"""
        read = lambda p: "\\newread\\f\\openin\\f=%s \\ifeof\\f\\errmessage{NOFILE}\\else\\errmessage{READABLE}\\fi" % p
        with tempfile.NamedTemporaryFile("w", suffix=".txt", dir=os.path.realpath(tempfile.gettempdir())) as f:
            f.write("mdnotesecret\n")
            f.flush()
            self.assertTrue(f.name.startswith(("/private/var/folders/", "/private/tmp/")), f.name)
            with self.assertRaises(NoteError) as e:
                tikz.svg(read(f.name))
        self.assertTrue(str(e.exception).startswith("LaTeX 报错：NOFILE"), e.exception)
        with self.assertRaises(NoteError) as e:
            tikz.svg(read("p.tex"))
        self.assertTrue(str(e.exception).startswith("LaTeX 报错：READABLE"), e.exception)
        self.assertTrue((core.data_dir() / "tikz" / tikz.svg("\\node {中文 \\textsf{黑体} $\\forall x$};")).exists())

    def test_images_are_inside_the_file(self):
        p = self.dir / "img.md"
        p.write_text("# 图片\n\n![甲](ok.png) ![乙](<sub dir/o k.png>) <img src=\"ok.png\"> ![丙](data:image/png;base64,iVBORw0KGgo=) ![没有](none.png)\n", encoding="utf-8")
        (self.dir / "sub dir").mkdir(exist_ok=True)
        (self.dir / "sub dir" / "o k.png").write_bytes(png(3, 1))
        r = ex.build(self.doc("img.md"), {}, WHEN)
        srcs = Probe(r["html"]).of("src")
        b64 = lambda b: "data:image/png;base64," + base64.b64encode(b).decode()
        self.assertEqual(srcs, [b64(png()), b64(png(3, 1)), b64(png()), "data:image/png;base64,iVBORw0KGgo="])
        self.assertIn('<span class="ext">图片没有放进来：none.png（找不到）</span>', r["html"])
        self.assertEqual(r["notes"], ["有 1 张图片没有放进来，文件里写着是哪一张"])

    def test_pictures_from_outside_the_folder_are_reported(self):
        """MD 可能是别人给的：它引用了这个文件夹以外的图片，照样放进去，但是要告诉用户是哪几张。"""
        far = self.root / "outside.png"
        far.write_bytes(png(4, 1))
        (self.dir / "link.png").unlink(missing_ok=True)
        (self.dir / "link.png").symlink_to(far)
        p = self.dir / "far.md"
        p.write_text(f"# 图片\n\n![里面的](ok.png) ![上一层的](../outside.png) ![写全了的]({far}) ![替身](link.png) ![又是上一层的](../outside.png)\n", encoding="utf-8")
        r = ex.build(self.doc("far.md"), {}, WHEN)
        self.assertEqual(len(Probe(r["html"]).of("src")), 5)
        self.assertEqual(r["notes"], [f"有 3 张图片是从这个 MD 所在的文件夹以外拿的，也放进文件里了：../outside.png、{far}、link.png"])
        p.write_text("# 图片\n\n![没有的](../none.png)\n", encoding="utf-8")
        self.assertNotIn("文件夹以外", " ".join(ex.build(self.doc("far.md"), {}, WHEN)["notes"]), "找不到的不算拿了")
        for i in range(7):                                     # 多了只列前五个
            shutil.copy(far, self.root / f"o{i}.png")
        p.write_text("# 图片\n\n" + " ".join(f"![{i}](../o{i}.png)" for i in range(7)) + "\n", encoding="utf-8")
        self.assertEqual(ex.build(self.doc("far.md"), {}, WHEN)["notes"], ["有 7 张图片是从这个 MD 所在的文件夹以外拿的，也放进文件里了：../o0.png、../o1.png、../o2.png、../o3.png、../o4.png 等"])

    def test_a_picture_on_the_web_says_which_one(self):
        p = self.dir / "web.md"
        p.write_text("# 图\n\n![示意图](https://example.org/p.png) ![](https://example.org/q.png?a=1&b=2) ![长](https://example.org/" + "x" * 300 + ".png)\n", encoding="utf-8")
        r = ex.build(self.doc("web.md"), {}, WHEN)
        self.assertIn('<span class="ext">网上的图片，没有加载：示意图（https://example.org/p.png）</span>', r["html"])
        self.assertIn('<span class="ext">网上的图片，没有加载：https://example.org/q.png?a=1&amp;b=2</span>', r["html"])
        self.assertIn("x" * 150 + "…）</span>", r["html"], "太长的网址只写开头")
        self.assertEqual((Probe(r["html"]).of("src"), Probe(r["html"]).of("title")), ([], []), "网址只当字写出来，不留在任何属性里")
        self.assertEqual(r["notes"], ["有 3 张图片没有放进来，文件里写着是哪一张"])
        self.assertEqual(ex.audit(r["html"]), [])

    def test_svg_pictures_keep_arrowheads_and_say_when_something_is_cut(self):
        ns = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"'
        (self.dir / "arrow.svg").write_text(f'<svg {ns}><defs><marker id="m" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6z"/></marker></defs>'
                                            '<switch><line x1="2" y1="10" x2="30" y2="10" stroke="#000" marker-end="url(#m)" style="marker-start:url(#m)"/></switch></svg>', encoding="utf-8")
        (self.dir / "blur.svg").write_text(f'<svg {ns}><defs><filter id="f"><feGaussianBlur stdDeviation="2"/></filter></defs><rect width="40" height="20" filter="url(#f)"/></svg>', encoding="utf-8")
        (self.dir / "moving.svg").write_text(f'<svg {ns}><rect width="4" height="4"><animate attributeName="x" to="30" dur="1s"/></rect></svg>', encoding="utf-8")
        (self.dir / "outer.svg").write_text(f'<svg {ns}><image href="https://example.org/a.png" width="9" height="9"/><rect width="4" height="4"/></svg>', encoding="utf-8")
        p = self.dir / "svg.md"
        p.write_text("# 图\n\n![箭头](arrow.svg) ![模糊](blur.svg) ![会动](moving.svg) ![外面的](outer.svg)\n", encoding="utf-8")
        r = ex.build(self.doc("svg.md"), {}, WHEN)
        svgs = [base64.b64decode(x.split(",")[1]).decode("utf-8") for x in Probe(r["html"]).of("src")]
        self.assertEqual(len(svgs), 4)
        for keep in ('<marker id="m" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">', 'marker-end="url(#m)"', 'style="marker-start:url(#m)"', "<line "):
            self.assertIn(keep, svgs[0])                       # 箭头留着；<switch> 里的东西也留着
        self.assertNotRegex("".join(svgs), r"filter|animate|example\.org|switch")
        self.assertEqual(r["notes"], ["有 3 张 SVG 图片里有不放行的东西（滤镜、动画、内嵌的网页、指到外面的图一类），去掉了，看起来可能和原图不一样：blur.svg、moving.svg、outer.svg"])
        self.assertEqual(ex.audit(r["html"]), [])

    def test_a_picture_over_the_limit_is_left_out(self):
        big = self.dir / "big.png"
        with open(big, "wb") as f:                             # 开头是真的 PNG，后面是空的：占的名义大小过了线，不真的占磁盘
            f.write(png())
            f.truncate(ex.IMG_MAX + 1)
        p = self.dir / "big.md"
        p.write_text("# 图\n\n![大图](big.png) ![小图](ok.png)\n", encoding="utf-8")
        try:
            r = ex.build(self.doc("big.md"), {}, WHEN)
        finally:
            big.unlink()
        self.assertIn('<span class="ext">图片没有放进来：big.png（超过 25 MB）</span>', r["html"])
        self.assertEqual(len(Probe(r["html"]).of("src")), 1)
        self.assertLess(len(r["html"]), 300_000)

    def test_a_picture_name_the_system_refuses(self):
        """名字里有 %00：只是这一张没放进来，别的照常导出。"""
        (self.dir / "nul.md").write_text('# 图\n\n![甲](a%00b.png) <img src="c%00.png"> ![小图](ok.png)\n', encoding="utf-8")
        r = ex.build(self.doc("nul.md"), {}, WHEN)
        self.assertEqual(len(Probe(r["html"]).of("src")), 1)
        self.assertIn('<span class="ext">图片没有放进来：ab.png（名字里有不能用的字）</span>', r["html"])
        self.assertEqual(r["notes"], ["有 2 张图片没有放进来，文件里写着是哪一张"])

    def test_a_picture_in_a_heading(self):
        """标题里的图片目录里也有；没放进来的只报一次。"""
        (self.dir / "head.md").write_text("# 图\n\n## 一 ![小图](ok.png)\n\n字\n\n## 二 ![没有](nope.png)\n\n字\n", encoding="utf-8")
        r = ex.build(self.doc("head.md"), {}, WHEN)
        self.assertEqual(len(Probe(r["html"]).of("src")), 2)
        self.assertEqual(r["notes"], ["有 1 张图片没有放进来，文件里写着是哪一张"])

    def test_total_size_has_a_limit(self):
        """同一张图片写很多次，每次都占地方：加起来太大就整个停下，不写文件。"""
        (self.dir / "many.md").write_text("# 图\n\n" + "![小图](ok.png)\n" * 50, encoding="utf-8")
        one = len(ex.image(self.dir, "ok.png")[0])
        out = self.root / "many.html"
        with mock.patch.object(ex, "TOTAL_MAX", one * 50 - 1):
            with self.assertRaises(NoteError) as e:
                ex.export(self.doc("many.md"), {}, str(out), when=WHEN)
        self.assertIn("所以没有导出", str(e.exception))
        self.assertFalse(out.exists())
        with mock.patch.object(ex, "TOTAL_MAX", one * 50):
            self.assertEqual(len(Probe(self.page("many.md")).of("src")), 50)
        (self.dir / "figs.md").write_text("# 图\n\n" + "```tikz\n\\node {a};\n```\n\n" * 3, encoding="utf-8")
        with mock.patch.object(ex, "draw", return_value=("svg", '<svg><path d="M0 0L1 1"/></svg>')), mock.patch.object(ex, "TOTAL_MAX", 300):
            with self.assertRaises(NoteError):                 # LaTeX 画的图也算
                self.page("figs.md")

    @unittest.skipUnless(os.access("/usr/bin/sips", os.X_OK), "这台机器没有 sips")
    def test_heic_becomes_jpeg(self):
        """手机拍的照片是 HEIC，别的浏览器不认：放进文件之前转成 JPEG。"""
        src, heic = self.root / "photo.png", self.dir / "photo.heic"
        src.write_bytes(png(64, 64))
        r = subprocess.run(["/usr/bin/sips", "-s", "format", "heic", str(src), "--out", str(heic)], capture_output=True, timeout=60)
        if r.returncode or not heic.exists() or ops.sniff(heic.read_bytes()) != ".heic":
            self.skipTest("这台机器的 sips 做不出 HEIC")
        p = self.dir / "heic.md"
        p.write_text("# 图\n\n![照片](photo.heic)\n", encoding="utf-8")
        r = ex.build(self.doc("heic.md"), {}, WHEN)
        srcs = Probe(r["html"]).of("src")
        self.assertEqual((len(srcs), r["notes"]), (1, []))
        self.assertTrue(srcs[0].startswith("data:image/jpeg;base64,/9j/"), srcs[0][:60])

    def test_export_says_when_the_file_was_changed_outside(self):
        """小抄在工具外面被改了、用户还没在页面上决定：页面显示的还是认可的那一版，导出的也是。这一点要说出来，不能让人以为导出的就是 MD 里现在写的。"""
        md = self.dir / "outside.md"
        shutil.copy(ROOT / "tests" / "sample.md", md)
        d = core.Doc(md)
        ops.begin(d)
        self.assertEqual(ex.build(d, {}, WHEN)["notes"], [])
        text = md.read_text(encoding="utf-8")
        self.assertIn("L-02 把 ¬ 往里推", text)
        md.write_text(text.replace("L-02 把 ¬ 往里推", "L-02 在外面改过的标题"), encoding="utf-8")
        changed = md.read_bytes()
        r = ex.build(core.Doc(md), {}, WHEN)
        self.assertEqual(r["notes"], ["有 1 处在工具外被直接改过、还没有在页面上决定留不留。导出的和页面上显示的一样，是你认可的那一版，不是 MD 里现在写的"])
        self.assertIn("L-02 把 ¬ 往里推", r["html"])
        self.assertNotIn("在外面改过的标题", r["html"])
        self.assertEqual(md.read_bytes(), changed, "导出不替用户决定，也不动 MD")
        self.assertEqual(len(ops.load(core.Doc(md))["pending"]), 1, "还等着用户决定")

    def test_export_with_an_addition_still_waiting(self):
        """AI 新加的条目在用户批准之前只是排着队。导出只读：不替用户放进正文，MD 和批注记录一个字节都不变，只说一声。"""
        md = self.dir / "queued.md"
        shutil.copy(ROOT / "tests" / "sample.md", md)
        d = core.Doc(md)
        core.remember(d)
        ops.add(d, "codex", "item", "L", "排队的新条目", "还没放进正文的内容。")
        log, text = d.log.read_bytes(), md.read_bytes()
        r = ex.export(d, {"marks": True}, when=WHEN)
        self.assertEqual((d.log.read_bytes(), md.read_bytes()), (log, text))
        self.assertEqual(sorted(n for n in os.listdir(self.dir) if n.startswith("queued.")), sorted(["queued.md", d.log.name]))
        self.assertNotIn("排队的新条目", Path(r["path"]).read_text(encoding="utf-8"))
        self.assertEqual(r["notes"], ["有 1 条新加的内容还在排队、没有放进正文（用户批准后才放），所以不在导出的文件里"])
        self.assertEqual([a["state"] for a in ops.load(d)["adds"]], ["open"], "还排着，没有被导出动过")


class Engines(Base):
    @unittest.skipUnless(HAS_NODE and HAS_JSC, "要同时有 node 和系统自带的 jsc")
    def test_node_and_jsc_give_the_same_file(self):
        self.assertEqual(ex.engine()[0], "node")
        for name, o in (("sample.md", {}), ("sample5.md", {"only": "必抄"}), ("hostile.md", {"solutions": "show"}), ("plain.md", {})):
            with self.subTest(name), mock.patch.object(ex, "draw", return_value=("bad", "测试里不画")):
                a, b = ex.build(self.doc(name), o, WHEN, "node"), ex.build(self.doc(name), o, WHEN, "jsc")
                self.assertEqual((a["engine"], b["engine"]), ("node", "jsc"))
                self.assertEqual(a["html"], b["html"])

    @unittest.skipUnless(HAS_JSC, "这台机器没有系统自带的 jsc")
    def test_without_node_on_the_path_it_uses_jsc(self):
        """原装的 Mac 没有 node：把 node 从 PATH 里拿掉，照样导得出来。"""
        env = {**os.environ, "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
        self.assertIsNone(shutil.which("node", path=env["PATH"]))
        out = self.root / "jsc.html"
        r = subprocess.run([sys.executable, str(ROOT / "mdnote.py"), "export", str(self.dir / "sample.md"), "-o", str(out), "--json"], env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["engine"], "jsc")
        page = out.read_text(encoding="utf-8")
        self.assertEqual(ex.audit(page), [])
        self.assertIn('class="katex"', page)
        self.assertIn("<span>L-02 把 ¬ 往里推</span>", page)
        if HAS_NODE:                                           # 和有 node 时出来的一样（只差导出的时刻）
            when = dt.datetime.strptime(re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d) 导出", page)[1], "%Y-%m-%d %H:%M")
            self.assertEqual(page, ex.build(self.doc("sample.md"), {}, when, "node")["html"])

    @unittest.skipUnless(HAS_JSC, "这台机器没有系统自带的 jsc")
    def test_a_node_that_does_not_work_falls_back_to_jsc(self):
        """PATH 里有 node，但是它坏了、太旧、或者根本不是 node：不该因此导不出来，改用系统自带的 jsc，出来的文件一样。"""
        want = ex.build(self.doc("plain.md"), {}, WHEN, "jsc")["html"]
        for i, script in enumerate(("#!/bin/sh\necho 'node: bad option' >&2\nexit 9\n", "#!/bin/sh\necho 这不是排版的结果\n", "\x7fELF 不是能运行的程序")):
            folder = self.root / f"坏 node {i}"
            folder.mkdir()
            (folder / "node").write_bytes(script.encode("utf-8"))
            (folder / "node").chmod(0o755)
            with self.subTest(script[:20]), mock.patch.dict(os.environ, {"PATH": f"{folder}:/usr/bin:/bin"}):
                self.assertEqual(ex.engine(), ("node", str(folder / "node")))
                r = ex.build(self.doc("plain.md"), {}, WHEN)
                self.assertEqual((r["engine"], r["html"]), ("jsc", want))
                with self.assertRaises(NoteError):                 # 点名要 node 的（测试用）不换
                    ex.build(self.doc("plain.md"), {}, WHEN, "node")
                with mock.patch.object(ex, "JSC", ("/nonexistent/jsc",)), self.assertRaises(NoteError) as e:      # 没有 jsc 可换：说的是 node 的毛病
                    ex.build(self.doc("plain.md"), {}, WHEN)
                self.assertRegex(str(e.exception), "排版的程序(出错了|起不来)")

    def test_a_real_error_is_not_retried(self):
        """排版的程序跑起来了、说了哪里不对：那是这份文件的事，换一个程序也一样，不重来。"""
        calls = []

        def run(kind, exe, job):
            calls.append(kind)
            raise NoteError("排版出错：测试", 500)
        with mock.patch.object(ex, "_run", side_effect=run), self.assertRaises(NoteError):
            ex.build(self.doc("plain.md"), {}, WHEN)
        self.assertEqual(len(calls), 1)

    def test_no_engine_says_so(self):
        with mock.patch.object(ex.shutil, "which", return_value=None), mock.patch.object(ex, "JSC", ("/nonexistent/jsc",)):
            with self.assertRaises(NoteError) as e:
                ex.engine()
        self.assertIn("jsc", str(e.exception))


class Filter(Base):
    """--only：和页面上按标签看是同一条规则（规则本身在 render.js，tests/render.test.js 里测；页面和导出对不对得上，e2e 第 13 组测）。"""

    def heads(self, page):
        return re.findall(r"<h[1-6]><span>([^<]*)</span>", body(page))

    def test_flat_sheet(self):
        must = self.page("sample.md", only="必抄")
        self.assertEqual(self.heads(must), ["Test Cheat Sheet", "L · Logic", "L-01 量词的否定", "P · Probability", "P-01 贝叶斯"])
        self.assertIn("<span>否定 ∀</span>", must)                 # 这一行没写标签，跟着条目的「必抄」
        self.assertIn("<span>否定 ∃</span>", must)
        self.assertNotIn("否定蕴含", must)                          # 这一行写了「可删」
        self.assertNotIn("例题", body(must))
        self.assertIn("只有标签是「必抄」的条目：2 条（全文 4 条）", must)
        drop = self.page("sample.md", only="可删")
        self.assertEqual(self.heads(drop), ["Test Cheat Sheet", "L · Logic", "L-01 量词的否定", "L-03 画图的例子"])
        self.assertIn("否定蕴含", drop)
        self.assertNotIn("否定 ∀", drop)
        maybe = self.page("sample.md", only="待定")
        self.assertEqual(self.heads(maybe), ["Test Cheat Sheet", "L · Logic", "L-02 把 ¬ 往里推", "L-02e1 不是所有学生都交了作业", "解答", "L-02e2 没有一个机器人完成了全部任务", "解答"])
        self.assertNotRegex(must + drop + maybe, r'<a class="t\d" href="#sec-\d+">(?:(?!</a>).)*Probability(?:(?!</a>).)*</a>.*只有标签是「(可删|待定)」')
        for page in (must, drop, maybe):
            p = Probe(page)
            self.assertTrue(all(h[1:] in p.ids for h in p.of("href") if h.startswith("#")))

    def test_deep_sheet(self):
        must = self.page("sample5.md", only="必抄")
        self.assertEqual(self.heads(must), ["Test Sheet", "D · 逻辑", "D5 · 英文句子写成 FOL", "知识点", "D5-01 量词的否定"])
        self.assertIn("否定 ∀", must)
        self.assertNotIn("否定 ∃", must)
        self.assertRegex(must, r'开头的说明。先看 </span><a href="#sec-\d+"><span>D5</span></a>')
        maybe = self.heads(self.page("sample5.md", only="待定"))
        self.assertIn("A1-01 五种类型", maybe)
        self.assertNotIn("题目", maybe)                              # 题型下面的题目，按标签看时不显示
        self.assertNotIn("D4 · 小论域展开", maybe)                   # 这个题型下面只有题目
        r = ex.build(self.doc("sample5.md"), {"only": "可删"}, WHEN)
        self.assertEqual(r["items"], [1, 5])
        gone = self.dir / "none.md"
        gone.write_text("---\nformat: cheatsheet\n---\n\n# T\n\n## L · 甲\n\n### L-01 一条\n标签：待定\n\n字。\n", encoding="utf-8")
        r = ex.build(self.doc("none.md"), {"only": "必抄"}, WHEN)
        self.assertEqual((r["items"], r["notes"]), ([0, 1], ["没有标签是「必抄」的条目，导出的文件里只有标题"]))
        self.assertNotIn("L-01", body(r["html"]))
        self.assertIn('<a>', self.page("sample5.md", only="待定").replace('<a href', '<a_href'), "指到被筛掉的那一段的链接：只留下字")


class Options(Base):
    def test_solutions_and_examples(self):
        show, hide, none = self.page("sample.md", solutions="show"), self.page("sample.md", solutions="hide"), self.page("sample.md", examples=False)
        self.assertNotIn("<details", body(show))
        self.assertEqual(len(re.findall(r'<section class="pt lv5" id="sec-\d+"><div class="hd"><h5><span>解答</span></h5></div>', show)), 2)
        self.assertIn("解答展开着", show)
        self.assertNotIn("<span>解答</span>", hide)
        self.assertIn("L-02e1", hide)
        self.assertIn("不含解答", hide)
        self.assertNotIn("L-02e1", none)
        self.assertNotIn("例题", body(none).replace("不含例题", ""))
        self.assertIn(" · 不含例题 · ", none)
        deep = self.page("sample5.md", examples=False)
        self.assertNotIn("D5-e1", deep)
        self.assertNotIn("<span>题目</span>", deep, "下面的题目都不要了，「题目」这个标题也不留")
        self.assertIn("D5-02 写成 FOL", deep)

    def test_columns(self):
        one, two = self.page("sample.md"), self.page("sample.md", columns=2)
        self.assertIn('<body class="x">', one)
        self.assertIn('<body class="x c2">', two)
        self.assertIn(" · 打印时分 2 栏 · ", two)
        self.assertNotIn("打印时分", body(one))
        self.assertRegex(two, r"@media print \{[^@]*\.x\.c2 #doc > div \{ column-count: 2;")
        self.assertEqual(self.page("sample.md", columns="3").count('<body class="x c3">'), 1)
        self.assertEqual(self.page("sample.md", columns=4).count('<body class="x c4">'), 1)

    def test_wide_blocks_span_the_columns(self):
        """分栏打印：一栏里放不下的表格和单独成行的公式，标上 wide（样式让它横跨所有的栏）；放得下的不标。一栏多宽、样式里分几栏，是同一处的数字算出来的。"""
        shutil.copy(ROOT / "tests" / "wide.md", self.dir / "wide.md")
        count = lambda page: (len(re.findall(r'<div class="mb wide">', page)), len(re.findall(r'<div class="mb">', page)), len(re.findall(r'<div class="tw wide">', page)), len(re.findall(r'<div class="tw">', page)))
        got = {n: count(self.page("wide.md", columns=n, solutions="show")) for n in (1, 2, 3, 4)}
        self.assertEqual(got[1], (0, 5, 0, 3), "不分栏：一个都不标")
        self.assertEqual(got[2], (2, 3, 2, 1), "两栏：一整块的长公式两处、八列的表格两张")
        self.assertEqual(got[3], (3, 2, 2, 1), "三栏：多一条两栏放得下、三栏放不下的公式")
        self.assertEqual(got[4], (3, 2, 2, 1))
        page = self.page("wide.md", columns=3, solutions="show")
        self.assertRegex(page, r'<div class="mb wide"><div class="tex disp"><span class="katex-display">')      # 标在外面那一层上，里面照旧
        self.assertNotRegex(page, r'<div class="mb wide">(?:(?!</div></div>).)*a\^2', "短公式不标")
        self.assertIn(".x:is(.c2,.c3,.c4) .wide { column-span: all; }", page)
        self.assertIn(".katex-display > .katex { white-space: normal; }", page, "折得开的长公式：在等号、加号后面折行")
        css = ex.print_css()
        self.assertTrue(css.startswith("@page { margin: 14mm 13mm; }\n@media print {"), css[:60])
        for n, (gap, zoom) in ex.COLS.items():
            self.assertIn(f".x.c{n} #doc > div {{ column-count: {n}; column-gap: {gap}mm; zoom: {zoom}; }}", css)
            self.assertAlmostEqual(ex.column_px(n) * zoom * n + gap * (n - 1) * 96 / 25.4, (210 - 26) * 96 / 25.4, places=6)      # n 栏加栏距，正好是 A4 去掉页边
        self.assertEqual(sorted(ex.COLS), [2, 3, 4])
        self.assertIn("\n@page { margin: 14mm 13mm; }\n", (ROOT / "static" / "app.css").read_text(encoding="utf-8"), "页面自己打印时的页边和这里是同一个数")
        nest = "$$\\left[\\,x_1+x_2+x_3+x_4+x_5+x_6+x_7+x_8+x_9+x_{10}\\,\\right]$$"      # 同一条公式：在最外面两栏放得下，缩进三层以后放不下
        (self.dir / "nest.md").write_text(f"# 嵌套\n\n- 一\n\n  - 二\n\n    - 三\n\n      {nest}\n\n外面：\n\n{nest}\n", encoding="utf-8")
        self.assertEqual(re.findall(r'<div class="(mb(?: wide)?)">', self.page("nest.md", columns=2)), ["mb wide", "mb"])
        self.assertNotRegex((ROOT / "static" / "export.css").read_text(encoding="utf-8"), r"column-count\s*:|@page\s*\{", "这些数字只写在 mdnote_export.py 里")

    @unittest.skipUnless(HAS_NODE and HAS_JSC, "要同时有 node 和系统自带的 jsc")
    def test_wide_blocks_are_the_same_with_node_and_jsc(self):
        shutil.copy(ROOT / "tests" / "wide.md", self.dir / "wide.md")
        for n in (2, 4):
            a, b = ex.build(self.doc("wide.md"), {"columns": n}, WHEN, "node"), ex.build(self.doc("wide.md"), {"columns": n}, WHEN, "jsc")
            self.assertEqual(a["html"], b["html"])

    def test_bad_options(self):
        for o in ({"only": "重要"}, {"solutions": "open"}, {"columns": -1}, {"columns": 5}, {"columns": "两"}, {"columns": 0}, {"columns": "0"}, {"columns": 2.5}, {"columns": "2.5"}, {"columns": [2]}):
            with self.subTest(o), self.assertRaises(NoteError):
                ex.options(o)
        self.assertEqual(ex.options({}), {"only": "", "solutions": "fold", "examples": True, "columns": 1, "marks": False})
        self.assertEqual(ex.options({"only": None, "examples": None, "columns": None, "marks": 1})["examples"], True)
        self.assertEqual([ex.options({"columns": c})["columns"] for c in ("", "4", 4.0, 1, "2")], [1, 4, 4, 1, 2])


class Marks(Base):
    def test_marks_land_on_the_right_characters(self):
        p = self.dir / "marks.md"
        shutil.copy(ROOT / "tests" / "sample.md", p)
        d = core.Doc(p)
        raw = next(x for x in ops.load(d)["parts"] if x["key"] == "L-02")["raw"]

        def mark(unit, a, z=None, r=raw):
            s = r.index(a)
            ops.comment(d, "user", unit, "", s, r.index(z, s) + len(z) if z else s + len(a), mark=True)
        mark("L-02", "每个量词都要变")
        mark("L-02", "是不是", "，不能")                             # 跨过一段粗体
        mark("L-02", "\\forall")                                    # 公式里的一个符号
        mark("L-02", "$x_1^2$")                                     # 整条公式
        mark("L-02", "A\\land\\neg B")                              # 单独成行的公式的后半截
        mark("L-02", "L-02 把")                                     # 标题里的字
        plain = ex.build(d, {}, WHEN)["html"]
        self.assertEqual((marked(plain), body(plain).count("hl")), ([], 0))
        page = ex.build(d, {"marks": True}, WHEN)["html"]
        got = marked(page)
        self.assertEqual(got[0], "L-02 把")
        self.assertEqual("".join(got[1:5]), "每个量词都要变是不是贴着谓词，不能")
        self.assertEqual("".join(got[5:]), "A∧¬B∀")
        self.assertEqual(page.count('<span class="tex hl">'), 1)
        self.assertRegex(page, r'<span class="tex hl"><span class="katex">(?:(?!class="tex).)*mathnormal">x</span>')
        self.assertIn("带着我做的标记，不含批注</p>", page)
        self.assertEqual(ex.audit(page), [])
        self.assertNotIn("L-02 把", "".join(marked(ex.build(d, {"marks": True, "only": "必抄"}, WHEN)["html"])), "筛掉的条目里的标记不画")

    def test_positions_after_an_emoji(self):
        """批注记的是第几个字，浏览器数的是 UTF-16：表情后面的位置要换算。"""
        p = self.dir / "emoji.md"
        p.write_text("# 表情\n\n😀😀 前面 中间 后面 $a+b$ 和图 ![甲](ok.png) 完\n", encoding="utf-8")
        d = core.Doc(p)
        raw = ops.load(d)["parts"][0]["raw"]
        for q in ("中间", "b", "![甲](ok.png)", "😀 前"):
            ops.comment(d, "user", "表情", "", raw.index(q), raw.index(q) + len(q), mark=True)
        page = ex.build(d, {"marks": True}, WHEN)["html"]
        self.assertEqual(marked(page), ["😀 前", "中间", "b"])
        self.assertRegex(page, r'<img src="data:image/png;base64,[^"]+" alt="甲" class="hl">')


if __name__ == "__main__":
    unittest.main()
